"""Optionale Wertungen von IMDb und Rotten Tomatoes ueber die OMDb-API (OMDB_API_KEY).

Wird nur fuer angezeigte Titel geholt und 30 Tage zwischengespeichert,
damit das freie Kontingent (1.000 Abfragen am Tag) reicht.
"""
import logging
import os
from datetime import datetime, timedelta, timezone

import httpx

from .db import now_iso

log = logging.getLogger("moviereco.external")


def omdb_key() -> str:
    return os.environ.get("OMDB_API_KEY", "")


def fetch_omdb(imdb_id: str, key: str, client: httpx.Client | None = None) -> dict:
    c = client or httpx.Client(timeout=5)
    r = c.get("https://www.omdbapi.com/", params={"i": imdb_id, "apikey": key})
    r.raise_for_status()
    data = r.json()
    imdb = data.get("imdbRating")
    rt = next((x["Value"] for x in data.get("Ratings", []) if x.get("Source") == "Rotten Tomatoes"), None)
    return {
        "imdb": float(imdb) if imdb and imdb != "N/A" else None,
        "rt": int(rt.rstrip("%")) if rt and rt.endswith("%") else None,
    }


def ratings_for(conn, rows: list[dict], api_factory, client: httpx.Client | None = None) -> dict[str, dict]:
    """-> {title_id: {'imdb': 7.8, 'rt': 91}} fuer die gezeigten Titel. Fehler werden ignoriert."""
    key = omdb_key()
    result: dict[str, dict] = {}
    if not key or not rows:
        return result
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    for row in rows:
        cached = conn.execute("SELECT * FROM ratings WHERE title_id = ? AND fetched_at >= ?",
                              (row["id"], cutoff)).fetchone()
        if cached:
            result[row["id"]] = {"imdb": cached["imdb"], "rt": cached["rt"]}
            continue
        try:
            imdb_id = row.get("imdb_id")
            if not imdb_id:
                from .tmdb import external_imdb_id
                imdb_id = external_imdb_id(api_factory(), row["media_type"], row["tmdb_id"])
                if imdb_id:
                    conn.execute("UPDATE titles SET imdb_id = ? WHERE id = ?", (imdb_id, row["id"]))
            vals = fetch_omdb(imdb_id, key, client) if imdb_id else {"imdb": None, "rt": None}
            conn.execute("INSERT OR REPLACE INTO ratings (title_id, imdb, rt, fetched_at) VALUES (?, ?, ?, ?)",
                         (row["id"], vals["imdb"], vals["rt"], now_iso()))
            conn.commit()
            result[row["id"]] = vals
        except Exception as exc:
            log.warning("Wertung fuer %s nicht geladen: %s", row["id"], exc)
    return result
