"""SQLite-Schema und Hilfsfunktionen."""
import json
import os
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS titles (
    id TEXT PRIMARY KEY,              -- 'movie:123' oder 'tv:456'
    tmdb_id INTEGER NOT NULL,
    media_type TEXT NOT NULL,         -- 'movie' | 'tv'
    title TEXT NOT NULL,
    original_title TEXT,
    overview TEXT,
    year INTEGER,
    runtime INTEGER,                  -- Minuten (Film) bzw. typische Folgenlaenge (Serie)
    seasons INTEGER,
    genres TEXT NOT NULL DEFAULT '[]',   -- JSON-Liste von TMDB-Genre-IDs
    keywords TEXT NOT NULL DEFAULT '[]', -- JSON-Liste (klein geschrieben)
    people TEXT NOT NULL DEFAULT '[]',   -- JSON-Liste von Personen-IDs (Regie/Erfinder, 3 Hauptrollen)
    poster_path TEXT,
    vote_average REAL,
    vote_count INTEGER,
    details_at TEXT,
    trailer TEXT                      -- YouTube-Key; '' = keiner gefunden; NULL = noch nicht geprueft
);
CREATE TABLE IF NOT EXISTS availability (
    title_id TEXT NOT NULL REFERENCES titles(id),
    service TEXT NOT NULL,            -- 'Prime', 'WOW', 'ARD', 'ZDF'
    expires_at TEXT,                  -- ISO-Datum, falls bekannt (Phase 2)
    last_seen TEXT NOT NULL,
    PRIMARY KEY (title_id, service)
);
CREATE TABLE IF NOT EXISTS feedback (
    title_id TEXT PRIMARY KEY REFERENCES titles(id),
    rating REAL,                      -- -1 (Schrott) bis 1 (Meisterwerk), Schieber 1..10; NULL = ohne Bewertung
    status TEXT NOT NULL,             -- 'seen' | 'nope' | 'watching'
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_skip (
    title_id TEXT PRIMARY KEY,        -- "Kenne ich nicht" im Bewerten-Bereich, nur dort ausgeblendet
    skipped_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ratings (
    title_id TEXT PRIMARY KEY,
    imdb REAL,                        -- IMDb-Wertung 0..10
    rt INTEGER,                       -- Rotten Tomatoes in Prozent
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    ok INTEGER,
    message TEXT
);
CREATE INDEX IF NOT EXISTS idx_avail_service ON availability(service);
"""


MIGRATIONS = [
    ("titles", "trailer", "TEXT"),
    ("titles", "de_missing", "INTEGER"),   # 1 = kein deutscher Text bei TMDB (Hinweis auf Originalfassung)
    ("titles", "imdb_id", "TEXT"),
    ("availability", "first_seen", "TEXT"),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL") if path != ":memory:" else None
    conn.executescript(SCHEMA)
    # Spalten, die nach der ersten Version dazukamen
    for table, col, typ in MIGRATIONS:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            if (table, col) == ("availability", "first_seen"):
                conn.execute("UPDATE availability SET first_seen = last_seen")
    conn.commit()
    return conn


def upsert_title(conn: sqlite3.Connection, t: dict) -> None:
    conn.execute(
        """INSERT INTO titles (id, tmdb_id, media_type, title, original_title, overview, year, runtime,
                               seasons, genres, keywords, people, poster_path, vote_average, vote_count, details_at, trailer, de_missing, imdb_id)
           VALUES (:id, :tmdb_id, :media_type, :title, :original_title, :overview, :year, :runtime,
                   :seasons, :genres, :keywords, :people, :poster_path, :vote_average, :vote_count, :details_at, :trailer, :de_missing, :imdb_id)
           ON CONFLICT(id) DO UPDATE SET
             title=excluded.title, original_title=excluded.original_title, overview=excluded.overview,
             year=excluded.year, runtime=excluded.runtime, seasons=excluded.seasons, genres=excluded.genres,
             keywords=excluded.keywords, people=excluded.people, poster_path=excluded.poster_path,
             vote_average=excluded.vote_average, vote_count=excluded.vote_count, details_at=excluded.details_at,
             trailer=excluded.trailer, de_missing=excluded.de_missing,
             imdb_id=coalesce(excluded.imdb_id, titles.imdb_id)""",
        {
            **t,
            "genres": json.dumps(t.get("genres", [])),
            "keywords": json.dumps(t.get("keywords", [])),
            "people": json.dumps(t.get("people", [])),
            "trailer": t.get("trailer"),
            "de_missing": t.get("de_missing"),
            "imdb_id": t.get("imdb_id"),
        },
    )


def set_feedback(conn: sqlite3.Connection, title_id: str, status: str, rating: float | None) -> None:
    conn.execute(
        """INSERT INTO feedback (title_id, rating, status, updated_at) VALUES (?, ?, ?, ?)
           ON CONFLICT(title_id) DO UPDATE SET rating=excluded.rating, status=excluded.status,
           updated_at=excluded.updated_at""",
        (title_id, rating, status, now_iso()),
    )
    conn.commit()


def clear_feedback(conn: sqlite3.Connection, title_id: str) -> None:
    conn.execute("DELETE FROM feedback WHERE title_id = ?", (title_id,))
    conn.commit()
