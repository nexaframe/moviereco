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


def test_media_and_kinds(conn):
    assert set(ids(recommend(conn, Answers(kind="truecrime"), n=10, seed=1))) == {"movie:3"}
    assert set(ids(recommend(conn, Answers(kind="dokudrama"), n=10, seed=1))) == {"movie:4"}
    assert set(ids(recommend(conn, Answers(media="tv"), n=10, seed=1))) == {"tv:50"}
    films = set(ids(recommend(conn, Answers(kind="fiktion"), n=10, seed=1)))
    assert "movie:3" not in films and "tv:50" not in films  # Standard: nur Filme, ohne Dokus
    both = set(ids(recommend(conn, Answers(media=None), n=10, seed=1)))
    assert "tv:50" in both and "movie:1" in both


def test_skip_keeps_other_picks(conn):
    first = ids(recommend(conn, Answers(), n=3, seed=42))
    second = ids(recommend(conn, Answers(), n=3, seed=42, exclude={first[1]}))
    assert first[1] not in second and first[0] in second and first[2] in second


def test_rating_queue(conn):
    from app.recommend import next_to_rate
    first = next_to_rate(conn, "movie")
    assert first["id"] == "movie:1"  # meiste TMDB-Stimmen zuerst
    conn.execute("INSERT INTO rate_skip VALUES ('movie:1', 'x')")
    assert next_to_rate(conn, "movie")["id"] == "movie:5"
    assert next_to_rate(conn, "tv")["id"] == "tv:50"


def test_mood_and_duration(conn):
    picks = ids(recommend(conn, Answers(mood="lachen"), n=10, seed=1))
    assert picks == ["movie:2"]
    short = set(ids(recommend(conn, Answers(mood="spannung", duration="kurz"), n=10, seed=1)))
    assert "movie:5" not in short and "movie:1" in short


def test_feedback_excludes_and_shapes_taste(conn):
    # Neue Komoedie ist neu, darf nicht benachteiligt werden: Daumen hoch fuer Komoedien hebt sie
    before = {p.row["id"]: p.parts["taste"] for p in recommend(conn, Answers(), n=10, seed=3)}
    set_feedback(conn, "movie:1", "seen", -1)   # alter Krimi gefaellt nicht
    picks = recommend(conn, Answers(), n=10, seed=3)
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
    picks = recommend(conn, Answers(kind="dokudrama"), n=1, seed=1)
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
        assert "Wie war „Neue Komoedie“?" in client.get("/").text
        client.post("/feedback", data={"title_id": "movie:2", "action": "score", "score": "9"})
        assert "Wie war" not in client.get("/").text
        assert main.app.state.db.execute(
            "SELECT rating FROM feedback WHERE title_id='movie:2'").fetchone()["rating"] == round(3.5 / 4.5, 3)
        assert "Alter Krimi" in client.get("/bewerten", params={"q": "krimi"}).text
        client.post("/bewerten", data={"media_type": "movie", "tmdb_id": 1, "action": "score", "score": "8", "q": "krimi"})
        assert '<span class="score">8</span> Alter Krimi' in client.get("/bewerten").text
        page = client.get("/bewerten").text
        assert "Langer Thriller" in page  # Warteschlange steckt als JSON in der Seite
        queue = client.get("/api/bewerten").json()
        assert queue[0]["id"] == "movie:5" and all(t["id"] != "movie:1" for t in queue)
        r = client.post("/api/bewerten", json={"title_id": "movie:5", "action": "unbekannt"}).json()
        assert r["ok"]
        assert all(t["id"] != "movie:5" for t in client.get("/api/bewerten").json())
        client.post("/api/bewerten", json={"title_id": "movie:5", "action": "undo"})
        assert any(t["id"] == "movie:5" for t in client.get("/api/bewerten").json())
        r = client.post("/api/bewerten", json={"title_id": "movie:5", "action": "score", "score": 10}).json()
        assert r["n_rated"] == 3
        assert client.post("/api/bewerten", json={"title_id": "movie:999", "action": "score", "score": 5}).status_code == 404
        assert "Neu auf deinen Diensten" in client.get("/vorschlaege", params={"neu": "1"}).text
        assert "Krimiserie" in client.get("/vorschlaege", params={"media": "tv"}).text
        assert "Krimiserie" not in client.get("/vorschlaege").text
        assert "JustWatch" in client.get("/info").text


def test_score_mapping():
    from app.main import from_score, to_score
    assert from_score(1) == -1 and from_score(10) == 1
    assert all(to_score(from_score(v)) == v for v in range(1, 11))


def test_trailer_and_migration(conn, tmp_path):
    assert conn.execute("SELECT trailer FROM titles WHERE id='movie:1'").fetchone()["trailer"] == "trailer1"
    assert conn.execute("SELECT trailer FROM titles WHERE id='movie:2'").fetchone()["trailer"] == ""
    # alte Datenbank ohne Spalte wird beim Start ergaenzt
    import sqlite3
    path = tmp_path / "old.sqlite3"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE titles (id TEXT PRIMARY KEY, tmdb_id INTEGER, media_type TEXT, title TEXT, "
                "original_title TEXT, overview TEXT, year INTEGER, runtime INTEGER, seasons INTEGER, "
                "genres TEXT, keywords TEXT, people TEXT, poster_path TEXT, vote_average REAL, "
                "vote_count INTEGER, details_at TEXT)")
    old.commit(); old.close()
    c = connect(str(path))
    assert "trailer" in {r["name"] for r in c.execute("PRAGMA table_info(titles)")}


def test_new_label():
    from datetime import date
    from app.recommend import new_label
    today = date(2026, 12, 13)
    base = "2026-12-01T00:00:00"
    assert new_label({"first_seen": "2026-12-10T05:00", "services": "WOW", "year": 1999}, base, today) == "Neu bei WOW"
    assert new_label({"first_seen": "2026-12-01T05:00", "services": "WOW", "year": 1999}, base, today) is None
    assert new_label({"first_seen": "2026-12-01T05:00", "services": "WOW", "year": 2026}, base, today) == "Neuerscheinung"


def test_omdb_parsing():
    import httpx
    from app.external import fetch_omdb
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={
        "imdbRating": "8.8", "Ratings": [{"Source": "Rotten Tomatoes", "Value": "87%"}]})))
    assert fetch_omdb("tt1375666", "k", client) == {"imdb": 8.8, "rt": 87}
