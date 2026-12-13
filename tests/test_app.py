import random
from datetime import date, timedelta

import pytest

from app import moods as M
from app.config import Settings, parse_services
from app.db import connect, set_feedback
from app.recommend import Answers, recommend
from app.sync import run_sync
from tests.fake_tmdb import fake_api


@pytest.fixture
def conn():
    c = connect(":memory:")
    s = Settings(tmdb_token="x", db_path=":memory:")
    run_sync(s, api=fake_api(), conn=c)
    return c


def ids(picks):
    return [p.row["id"] for p in picks]


def test_parse_services():
    assert parse_services("Prime=A|B;WOW=C") == {"Prime": ["A", "B"], "WOW": ["C"]}


def test_sync_only_own_services(conn):
    avail = {r["title_id"] for r in conn.execute("SELECT title_id FROM availability")}
    assert "movie:6" not in avail  # Netflix gehoert nicht dazu
    assert {"movie:1", "movie:2", "movie:3", "movie:4", "movie:5", "tv:50"} <= avail
    log = conn.execute("SELECT * FROM sync_log").fetchone()
    assert log["ok"] == 1


def test_sync_removes_titles_that_left(conn):
    from tests import fake_tmdb
    old = fake_tmdb.MOVIES[2]["prov"]
    fake_tmdb.MOVIES[2]["prov"] = 8
    try:
        run_sync(Settings(tmdb_token="x", db_path=":memory:"), api=fake_api(), conn=conn)
    finally:
        fake_tmdb.MOVIES[2]["prov"] = old
    avail = {r["title_id"] for r in conn.execute("SELECT title_id FROM availability")}
    assert "movie:2" not in avail


def test_kinds(conn):
    rng = random.Random(1)
    assert set(ids(recommend(conn, Answers(kind="truecrime"), n=10, rng=rng))) == {"movie:3"}
    assert set(ids(recommend(conn, Answers(kind="dokudrama"), n=10, rng=rng))) == {"movie:4"}
    assert set(ids(recommend(conn, Answers(kind="serie"), n=10, rng=rng))) == {"tv:50"}
    films = set(ids(recommend(conn, Answers(kind="film"), n=10, rng=rng)))
    assert "movie:3" not in films and "tv:50" not in films


def test_mood_and_duration(conn):
    rng = random.Random(1)
    picks = ids(recommend(conn, Answers(mood="lachen"), n=10, rng=rng))
    assert picks == ["movie:2"]
    short = set(ids(recommend(conn, Answers(mood="spannung", duration="kurz"), n=10, rng=rng)))
    assert "movie:5" not in short and "movie:1" in short


def test_feedback_excludes_and_shapes_taste(conn):
    # Neue Komoedie ist neu, darf nicht benachteiligt werden: Daumen hoch fuer Komoedien hebt sie
    before = {p.row["id"]: p.parts["taste"] for p in recommend(conn, Answers(), n=10, rng=random.Random(3))}
    set_feedback(conn, "movie:1", "seen", -1)   # alter Krimi gefaellt nicht
    picks = recommend(conn, Answers(), n=10, rng=random.Random(3))
    assert "movie:1" not in ids(picks)
    after = {p.row["id"]: p.parts["taste"] for p in picks}
    # Langer Thriller hat denselben Regisseur wie der schlecht bewertete Krimi -> sinkt
    assert after["movie:5"] < before["movie:5"]
    # Komoedie hat nichts mit dem Krimi gemein -> bleibt
    assert after["movie:2"] >= before["movie:2"] - 0.05


def test_own_taste_wins_after_cold_start():
    from app.recommend import taste_score
    row = {"genres": [35], "keywords": [], "people": [], "vote_average": 4.0, "vote_count": 5000}
    liked = {"g:35": 0.8}
    assert taste_score(row, liked, 30) > 0.8   # schlechte TMDB-Wertung spielt keine Rolle mehr


def test_no_age_bias():
    from app.recommend import taste_score
    base = {"genres": [35], "keywords": [], "people": [], "vote_average": 7, "vote_count": 500}
    old, new = dict(base, year=1960), dict(base, year=2026)
    assert taste_score(old, {}, 0) == taste_score(new, {}, 0)


def test_expiry_bonus(conn):
    soon = (date.today() + timedelta(days=3)).isoformat()
    conn.execute("UPDATE availability SET expires_at=? WHERE title_id='movie:4'", (soon,))
    picks = recommend(conn, Answers(kind="dokudrama"), n=1, rng=random.Random(1))
    assert picks[0].expires_in == 3 and picks[0].parts["expiry"] == 1.0


def test_web_flow(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setenv("MOVIERECO_DB", str(tmp_path / "t.sqlite3"))
    monkeypatch.setenv("TMDB_READ_TOKEN", "x")
    from app import main
    monkeypatch.setattr(main, "_api", lambda request: fake_api())
    with TestClient(main.app) as client:
        run_sync(Settings(tmdb_token="x", db_path=str(tmp_path / "t.sqlite3")), api=fake_api(),
                 conn=main.app.state.db)
        assert "Vorschläge zeigen" in client.get("/").text
        r = client.get("/vorschlaege", params={"mood": "lachen"})
        assert "Neue Komoedie" in r.text
        client.post("/feedback", data={"title_id": "movie:2", "action": "watching"})
        assert "Hast du „Neue Komoedie“ geschaut?" in client.get("/").text
        client.post("/feedback", data={"title_id": "movie:2", "action": "gut"})
        assert "geschaut?" not in client.get("/").text
        assert "Alter Krimi" in client.get("/erfassen", params={"q": "krimi"}).text
        client.post("/erfassen", data={"media_type": "movie", "tmdb_id": 1, "action": "gut", "q": "krimi"})
        assert "👍 Alter Krimi" in client.get("/erfassen").text
        assert "JustWatch" in client.get("/info").text
