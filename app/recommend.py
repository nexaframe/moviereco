"""Empfehlungslogik: harte Filter, dann Punktzahl.

Score = 0,45 Geschmack + 0,25 Passung + 0,20 Ablauf + 0,10 Zufall
Kein Altersfaktor: neue und alte Titel werden gleich behandelt.
"""
import json
import math
import random
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from . import moods as M

WEIGHTS = {"taste": 0.45, "fit": 0.25, "expiry": 0.20, "random": 0.10}
COLD_START_RATINGS = 30


@dataclass
class Answers:
    media: str | None = "movie"     # 'movie' | 'tv' | None (beides)
    mood: str | None = None
    kind: str | None = None
    duration: str | None = None
    depth: str | None = None
    only_new: bool = False


@dataclass
class Pick:
    row: dict
    score: float
    parts: dict
    services: list = field(default_factory=list)
    expires_in: int | None = None
    new_label: str | None = None


def _features(row: dict) -> list[tuple[str, float]]:
    feats = [(f"g:{g}", 1.0) for g in row["genres"]]
    feats += [(f"k:{k}", 0.7) for k in row["keywords"][:25]]
    feats += [(f"p:{p}", 1.5) for p in row["people"]]
    return feats


def _load(row: sqlite3.Row) -> dict:
    d = dict(row)
    for key in ("genres", "keywords", "people"):
        d[key] = json.loads(d[key] or "[]")
    return d


def build_profile(conn: sqlite3.Connection) -> tuple[dict[str, float], int]:
    """Gewicht je Merkmal aus eigenen Bewertungen. Rueckgabe: (Profil, Anzahl Bewertungen)."""
    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    rows = conn.execute(
        """SELECT t.*, f.rating, f.status FROM feedback f JOIN titles t ON t.id = f.title_id
           WHERE f.rating IS NOT NULL OR f.status = 'nope'""").fetchall()
    for r in rows:
        d = _load(r)
        value = d["rating"] if d["rating"] is not None else -0.5  # "Nein danke" = leicht negativ
        for f, _w in _features(d):
            sums[f] = sums.get(f, 0.0) + value
            counts[f] = counts.get(f, 0) + 1
    profile = {f: sums[f] / (counts[f] + 1) for f in sums}  # +1 daempft Einzelfaelle
    n_rated = sum(1 for r in rows if r["rating"] is not None)
    return profile, n_rated


def taste_score(row: dict, profile: dict[str, float], n_rated: int) -> float:
    feats = _features(row)
    if profile and feats:
        total_w = sum(w for _f, w in feats)
        raw = sum(profile.get(f, 0.0) * w for f, w in feats) / total_w
        own = 0.5 + 0.5 * math.tanh(raw * 4)
    else:
        own = 0.5
    # Kaltstart: TMDB-Wertung als Platzhalter, verschwindet mit eigenen Bewertungen
    cold = max(0.0, 1 - n_rated / COLD_START_RATINGS)
    if cold == 0:
        return own
    v, n = row.get("vote_average") or 0, row.get("vote_count") or 0
    bayes = (v * n + 6.5 * 200) / (n + 200)
    tmdb = min(1.0, max(0.0, (bayes - 5) / 3.5))
    return (1 - cold) * own + cold * tmdb


def matches_kind(row: dict, kind: str | None) -> bool:
    genres, kws = set(row["genres"]), set(row["keywords"])
    is_doc = M.DOCUMENTARY in genres
    if kind in (None, ""):
        return True
    if kind == "fiktion":
        return not is_doc
    if kind == "doku":
        return is_doc
    if kind == "truecrime":
        return bool(kws & M.TRUE_CRIME_KEYWORDS) or (is_doc and M.CRIME in genres)
    if kind == "dokudrama":
        return bool(kws & M.DOKUDRAMA_KEYWORDS)
    return True


def matches_duration(row: dict, duration: str | None) -> bool:
    rt = row.get("runtime")
    if not duration or duration == "egal" or not rt:
        return True
    if duration == "kurz":
        return rt <= (35 if row["media_type"] == "tv" else 100)
    return True


def fit_score(row: dict, a: Answers) -> float:
    genres = set(row["genres"])
    score = 0.5
    if a.mood in M.MOODS:
        weights = M.MOODS[a.mood]["genres"]
        score = max((weights.get(g, 0.0) for g in genres), default=0.0)
    if a.depth == "leicht":
        score += 0.15 * bool(genres & M.LIGHT_GENRES) - 0.15 * bool(genres & M.HEAVY_GENRES)
    elif a.depth == "voll":
        score += 0.15 * bool(genres & M.HEAVY_GENRES) - 0.1 * bool(genres & M.LIGHT_GENRES)
    if a.duration == "lang" and (row.get("runtime") or 0) >= 130:
        score += 0.1
    return min(1.0, max(0.0, score))


def expiry_score(days: int | None) -> float:
    if days is None:
        return 0.0
    if days <= 7:
        return 1.0
    if days <= 14:
        return 0.5
    return 0.0


def recommend(conn: sqlite3.Connection, a: Answers, n: int = 3, exclude: set[str] | None = None,
              seed: int | None = None, today: date | None = None) -> list[Pick]:
    """Gleicher seed = gleiche Zufallsanteile je Titel. So bleiben beim Ueberspringen die anderen Vorschlaege stehen."""
    seed = random.randrange(1 << 30) if seed is None else seed
    today = today or date.today()
    exclude = exclude or set()
    profile, n_rated = build_profile(conn)

    rows = conn.execute(
        """SELECT t.*, group_concat(a.service) AS services, min(a.expires_at) AS expires_at,
                  min(a.first_seen) AS first_seen
           FROM titles t JOIN availability a ON a.title_id = t.id
           LEFT JOIN feedback f ON f.title_id = t.id
           WHERE f.title_id IS NULL
           GROUP BY t.id""").fetchall()

    baseline = conn.execute("SELECT min(first_seen) AS b FROM availability").fetchone()["b"]

    picks: list[Pick] = []
    for r in rows:
        row = _load(r)
        label = new_label(row, baseline, today)
        if a.only_new and not label:
            continue
        if row["id"] in exclude or set(row["genres"]) & M.EXCLUDE_ALWAYS:
            continue
        if a.media and row["media_type"] != a.media:
            continue
        if not matches_kind(row, a.kind) or not matches_duration(row, a.duration):
            continue
        if a.mood in M.MOODS and a.kind not in ("truecrime", "dokudrama", "doku"):
            if not set(row["genres"]) & set(M.MOODS[a.mood]["genres"]):
                continue
        days = None
        if row.get("expires_at"):
            try:
                days = (date.fromisoformat(row["expires_at"][:10]) - today).days
            except ValueError:
                days = None
        parts = {
            "taste": taste_score(row, profile, n_rated),
            "fit": fit_score(row, a),
            "expiry": expiry_score(days),
            "random": random.Random(f"{seed}:{row['id']}").random(),
        }
        score = sum(WEIGHTS[k] * v for k, v in parts.items())
        picks.append(Pick(row=row, score=score, parts=parts,
                          services=sorted(set((row.get("services") or "").split(","))), expires_in=days,
                          new_label=label))

    picks.sort(key=lambda p: p.score, reverse=True)
    return picks[:n]


NEW_DAYS = 21


def new_label(row: dict, baseline: str | None, today: date) -> str | None:
    """'Neu bei Prime', wenn der Titel in den letzten 3 Wochen auf einem Dienst dazukam
    (nicht beim allerersten Abgleich), sonst 'Neuerscheinung', wenn er dieses oder letztes Jahr erschien."""
    fs = row.get("first_seen")
    if fs and baseline:
        try:
            first, base = date.fromisoformat(fs[:10]), date.fromisoformat(baseline[:10])
            if first > base and (today - first).days <= NEW_DAYS:
                service = sorted((row.get("services") or "").split(","))[0]
                return f"Neu bei {service}" if service else "Neu"
        except ValueError:
            pass
    if row.get("year") and row["year"] >= today.year - 1:
        return "Neuerscheinung"
    return None


def rate_queue(conn: sqlite3.Connection, media: str | None = "movie", n: int = 20,
               exclude: set[str] | None = None) -> list[dict]:
    """Bekannte Titel zuerst (viele TMDB-Stimmen), ohne Feedback und nicht uebersprungen."""
    sql = """SELECT t.* FROM titles t
             LEFT JOIN feedback f ON f.title_id = t.id
             LEFT JOIN rate_skip s ON s.title_id = t.id
             WHERE f.title_id IS NULL AND s.title_id IS NULL"""
    params: list = []
    if media:
        sql += " AND t.media_type = ?"
        params.append(media)
    if exclude:
        sql += f" AND t.id NOT IN ({','.join('?' * len(exclude))})"
        params += list(exclude)
    sql += " ORDER BY coalesce(t.vote_count, 0) DESC LIMIT ?"
    params.append(n)
    return [_load(r) for r in conn.execute(sql, params).fetchall()]


def pending_question(conn: sqlite3.Connection) -> dict | None:
    """Der aelteste Titel mit Status 'watching' -> Rueckfrage 'Hast du ... geschaut?'"""
    r = conn.execute(
        """SELECT t.* FROM feedback f JOIN titles t ON t.id = f.title_id
           WHERE f.status = 'watching' ORDER BY f.updated_at LIMIT 1""").fetchone()
    return _load(r) if r else None


def next_to_rate(conn: sqlite3.Connection, media: str | None = "movie") -> dict | None:
    """Bekannte Titel zuerst (viele TMDB-Stimmen), noch ohne Feedback und nicht uebersprungen."""
    sql = """SELECT t.* FROM titles t
             LEFT JOIN feedback f ON f.title_id = t.id
             LEFT JOIN rate_skip s ON s.title_id = t.id
             WHERE f.title_id IS NULL AND s.title_id IS NULL"""
    params: list = []
    if media:
        sql += " AND t.media_type = ?"
        params.append(media)
    sql += " ORDER BY coalesce(t.vote_count, 0) DESC LIMIT 1"
    r = conn.execute(sql, params).fetchone()
    return _load(r) if r else None
