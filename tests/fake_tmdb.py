"""Beispieldaten statt echter TMDB-Antworten."""
import httpx

PROVIDERS = [
    {"provider_id": 9, "provider_name": "Amazon Prime Video"},
    {"provider_id": 30, "provider_name": "WOW"},
    {"provider_id": 219, "provider_name": "ARD Mediathek"},
    {"provider_id": 537, "provider_name": "ZDF"},
    {"provider_id": 8, "provider_name": "Netflix"},
]

MOVIES = {
    1: {"title": "Alter Krimi", "release_date": "1972-01-01", "runtime": 95, "genres": [80, 53], "kw": ["heist"], "director": 100, "vote": (8.1, 5000), "prov": 9},
    2: {"title": "Neue Komoedie", "release_date": "2026-10-01", "runtime": 92, "genres": [35], "kw": ["friendship"], "director": 101, "vote": (6.4, 300), "prov": 30},
    3: {"title": "Mord im Dorf", "release_date": "2021-01-01", "runtime": 88, "genres": [99, 80], "kw": ["true crime"], "director": 102, "vote": (7.0, 120), "prov": 219},
    4: {"title": "Das wahre Drama", "release_date": "2019-01-01", "runtime": 110, "genres": [18, 36], "kw": ["based on true story"], "director": 103, "vote": (7.4, 900), "prov": 537},
    5: {"title": "Langer Thriller", "release_date": "2015-01-01", "runtime": 160, "genres": [53], "kw": ["spy"], "director": 100, "vote": (7.8, 4000), "prov": 9},
    6: {"title": "Nur bei Netflix", "release_date": "2020-01-01", "runtime": 100, "genres": [35], "kw": [], "director": 104, "vote": (7.0, 100), "prov": 8},
}
SHOWS = {
    50: {"name": "Krimiserie", "first_air_date": "2024-01-01", "ert": [45], "genres": [80, 18], "kw": [], "creator": 200, "vote": (8.0, 800), "prov": 30, "seasons": 2},
}


def _handler(request: httpx.Request) -> httpx.Response:
    path, q = request.url.path.replace("/3", "", 1), request.url.params
    if path.startswith("/watch/providers/"):
        return httpx.Response(200, json={"results": PROVIDERS})
    if path == "/discover/movie":
        ids = {int(i) for i in q["with_watch_providers"].split("|")}
        res = [{"id": k} for k, v in MOVIES.items() if v["prov"] in ids]
        return httpx.Response(200, json={"results": res, "total_pages": 1})
    if path == "/discover/tv":
        ids = {int(i) for i in q["with_watch_providers"].split("|")}
        res = [{"id": k} for k, v in SHOWS.items() if v["prov"] in ids]
        return httpx.Response(200, json={"results": res, "total_pages": 1})
    if path.startswith("/movie/"):
        mid = int(path.split("/")[2])
        m = MOVIES[mid]
        return httpx.Response(200, json={
            "id": mid, "title": m["title"], "original_title": m["title"], "overview": "Inhalt",
            "release_date": m["release_date"], "runtime": m["runtime"],
            "genres": [{"id": g} for g in m["genres"]],
            "keywords": {"keywords": [{"name": k} for k in m["kw"]]},
            "credits": {"crew": [{"id": m["director"], "job": "Director"}], "cast": [{"id": 900 + mid}]},
            "videos": {"results": [
                {"site": "YouTube", "type": "Teaser", "key": "teaser", "iso_639_1": "de", "official": True},
                {"site": "YouTube", "type": "Trailer", "key": f"trailer{mid}", "iso_639_1": "de", "official": True},
            ]} if mid == 1 else {"results": []},
            "poster_path": None, "vote_average": m["vote"][0], "vote_count": m["vote"][1]})
    if path.startswith("/tv/"):
        sid = int(path.split("/")[2])
        s = SHOWS[sid]
        return httpx.Response(200, json={
            "id": sid, "name": s["name"], "original_name": s["name"], "overview": "Inhalt",
            "first_air_date": s["first_air_date"], "episode_run_time": s["ert"],
            "genres": [{"id": g} for g in s["genres"]], "number_of_seasons": s["seasons"],
            "keywords": {"results": [{"name": k} for k in s["kw"]]},
            "created_by": [{"id": s["creator"]}], "credits": {"cast": []},
            "poster_path": None, "vote_average": s["vote"][0], "vote_count": s["vote"][1]})
    if path == "/search/multi":
        return httpx.Response(200, json={"results": [{"id": 1, "media_type": "movie", "title": "Alter Krimi"}]})
    return httpx.Response(404, json={})


def fake_api():
    from app.tmdb import TMDB
    client = httpx.Client(base_url="https://api.themoviedb.org/3", transport=httpx.MockTransport(_handler))
    return TMDB("", client=client, pause=0)
