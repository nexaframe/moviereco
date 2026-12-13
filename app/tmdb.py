"""Schlanker TMDB-Client (v3, Lesezugriffstoken)."""
import time

import httpx

BASE_URL = "https://api.themoviedb.org/3"
MONETIZATION = "flatrate|free|ads"  # Abo, kostenlos, mit Werbung. Kein Leihen/Kaufen.


class TMDB:
    def __init__(self, token: str, language: str = "de-DE", region: str = "DE",
                 client: httpx.Client | None = None, pause: float = 0.03):
        if not token and client is None:
            raise RuntimeError("TMDB_READ_TOKEN fehlt (siehe /etc/moviereco.env)")
        self.language = language
        self.region = region
        self.pause = pause
        self.client = client or httpx.Client(
            base_url=BASE_URL,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=20,
        )

    def get(self, path: str, **params) -> dict:
        params.setdefault("language", self.language)
        for attempt in range(5):
            r = self.client.get(path, params=params)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(float(r.headers.get("Retry-After", 2 ** attempt)))
                continue
            r.raise_for_status()
            if self.pause:
                time.sleep(self.pause)
            return r.json()
        r.raise_for_status()
        return {}

    def providers(self, media_type: str) -> list[dict]:
        return self.get(f"/watch/providers/{media_type}", watch_region=self.region).get("results", [])

    def discover(self, media_type: str, provider_ids: list[int], page: int) -> dict:
        return self.get(
            f"/discover/{media_type}",
            watch_region=self.region,
            with_watch_providers="|".join(str(p) for p in provider_ids),
            with_watch_monetization_types=MONETIZATION,
            sort_by="popularity.desc",
            include_adult="false",
            page=page,
        )

    def details(self, media_type: str, tmdb_id: int) -> dict:
        extra = "keywords,credits,videos,external_ids"
        d = self.get(f"/{media_type}/{tmdb_id}", append_to_response=extra, include_video_language="de,en,null")
        d["_de_missing"] = not d.get("overview")
        if not d.get("overview"):
            # Kein deutscher Kurztext: englischen nehmen, damit jede Kachel sagt, worum es geht
            d["overview"] = self.get(f"/{media_type}/{tmdb_id}", language="en-US").get("overview") or ""
        return d

    def search(self, query: str) -> list[dict]:
        res = self.get("/search/multi", query=query, include_adult="false").get("results", [])
        return [r for r in res if r.get("media_type") in ("movie", "tv")]


def normalize(media_type: str, d: dict) -> dict:
    """TMDB-Detailantwort -> Zeile fuer die Tabelle titles."""
    from .db import now_iso

    if media_type == "movie":
        title, original = d.get("title"), d.get("original_title")
        date = d.get("release_date") or ""
        runtime = d.get("runtime") or None
        kw = (d.get("keywords") or {}).get("keywords", [])
        crew = (d.get("credits") or {}).get("crew", [])
        makers = [c["id"] for c in crew if c.get("job") == "Director"]
        seasons = None
    else:
        title, original = d.get("name"), d.get("original_name")
        date = d.get("first_air_date") or ""
        ert = d.get("episode_run_time") or []
        runtime = ert[0] if ert else None
        kw = (d.get("keywords") or {}).get("results", [])
        makers = [c["id"] for c in d.get("created_by", [])]
        seasons = d.get("number_of_seasons")
    videos = [v for v in (d.get("videos") or {}).get("results", [])
              if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")]
    # Deutsch vor Englisch, Trailer vor Teaser, offizielle zuerst
    videos.sort(key=lambda v: (v.get("iso_639_1") != "de", v.get("type") != "Trailer", not v.get("official")))
    cast = [c["id"] for c in (d.get("credits") or {}).get("cast", [])[:3]]
    return {
        "id": f"{media_type}:{d['id']}",
        "tmdb_id": d["id"],
        "media_type": media_type,
        "title": title or original or "?",
        "original_title": original,
        "overview": d.get("overview") or "",
        "year": int(date[:4]) if date[:4].isdigit() else None,
        "runtime": runtime,
        "seasons": seasons,
        "genres": [g["id"] for g in d.get("genres", [])],
        "keywords": [k["name"].lower() for k in kw],
        "people": makers[:2] + cast,
        "poster_path": d.get("poster_path"),
        "vote_average": d.get("vote_average"),
        "vote_count": d.get("vote_count"),
        "details_at": now_iso(),
        "trailer": videos[0]["key"] if videos else "",
        "de_missing": 1 if d.get("_de_missing") else 0,
        "imdb_id": d.get("imdb_id") or (d.get("external_ids") or {}).get("imdb_id"),
    }


def external_imdb_id(api: "TMDB", media_type: str, tmdb_id: int) -> str | None:
    return api.get(f"/{media_type}/{tmdb_id}/external_ids").get("imdb_id")
