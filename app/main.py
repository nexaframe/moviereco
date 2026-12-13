"""Weboberflaeche (FastAPI, serverseitiges HTML)."""
import os
import random
from urllib.parse import urlencode
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import moods as M
from .config import get_settings
from .db import clear_feedback, connect, set_feedback, upsert_title
from .recommend import Answers, next_to_rate, pending_question, recommend

HERE = os.path.dirname(__file__)
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))
POSTER = "https://image.tmdb.org/t/p/w342"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.db = connect(settings.db_path)
    yield
    app.state.db.close()


app = FastAPI(title="MovieReco", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")


templates.env.globals.update(M=M, POSTER=POSTER)
templates.env.globals.update(I=templates.env.get_template("_icons.html").module)


def _api(request: Request):
    from .tmdb import TMDB
    s = request.app.state.settings
    return TMDB(s.tmdb_token, s.language, s.region)


def _media(value: str) -> str:
    return value if value in M.MEDIA else "movie"


@app.get("/", response_class=HTMLResponse)
def index(request: Request, media: str = "movie"):
    conn = request.app.state.db
    counts = conn.execute("SELECT count(DISTINCT title_id) AS n FROM availability").fetchone()["n"]
    return templates.TemplateResponse(request, "index.html", {
        "pending": pending_question(conn), "available": counts, "media": _media(media),
    })


@app.get("/vorschlaege", response_class=HTMLResponse)
def suggestions(request: Request, media: str = "movie", mood: str = "", kind: str = "", duration: str = "",
                depth: str = "", exclude: str = "", seed: int | None = None):
    conn = request.app.state.db
    media = _media(media)
    if seed is None:
        seed = random.randrange(1 << 30)
    answers = Answers(media, mood or None, kind or None, duration or None, depth or None)
    excluded = {e for e in exclude.split(",") if e}
    picks = recommend(conn, answers, exclude=excluded, seed=seed)
    query = {"media": media, "mood": mood, "kind": kind, "duration": duration, "depth": depth}
    base = "/vorschlaege?" + urlencode(query)
    return templates.TemplateResponse(request, "results.html", {
        "picks": picks, "answers": answers, "query": query, "media": media,
        # gleiche Liste, ein Titel mehr ausgeschlossen, gleicher seed -> nur dieser wird ersetzt
        "skip_url": lambda tid: base + "&" + urlencode({"exclude": ",".join(sorted(excluded | {tid})), "seed": seed}),
        "same_url": base + "&" + urlencode({"exclude": ",".join(sorted(excluded)), "seed": seed}),
        "more_url": base + "&" + urlencode({"exclude": ",".join(sorted(excluded | {p.row["id"] for p in picks}))}),
    })


FEEDBACK = {
    "watching": ("watching", None), "gut": ("seen", 1), "okay": ("seen", 0), "schlecht": ("seen", -1),
    "gesehen": ("seen", None), "nope": ("nope", None),
}


def from_score(score: int) -> float:
    """Schieber 1..10 -> Bewertung -1..1 (5,5 = neutral)."""
    score = min(10, max(1, int(score)))
    return round((score - 5.5) / 4.5, 3)


def to_score(rating: float) -> int:
    return round(rating * 4.5 + 5.5)


templates.env.globals.update(to_score=to_score)


def _apply(conn, title_id: str, action: str, score: int | None) -> None:
    if action == "score" and score is not None:
        set_feedback(conn, title_id, "seen", from_score(score))
    elif action in FEEDBACK:
        status, rating = FEEDBACK[action]
        set_feedback(conn, title_id, status, rating)


@app.post("/feedback")
def feedback(request: Request, title_id: str = Form(...), action: str = Form(...), back: str = Form("/"),
             score: int | None = Form(None)):
    conn = request.app.state.db
    if action == "nicht":
        clear_feedback(conn, title_id)  # doch nicht geschaut -> wieder vorschlagbar
    else:
        _apply(conn, title_id, action, score)
    if not back.startswith("/"):
        back = "/"
    return RedirectResponse(back, status_code=303)


@app.get("/bewerten", response_class=HTMLResponse)
def rate(request: Request, media: str = "movie", q: str = ""):
    conn = request.app.state.db
    media = _media(media)
    results, error = [], None
    if q.strip():
        try:
            results = _api(request).search(q.strip())[:12]
        except Exception as exc:
            error = f"Suche bei TMDB fehlgeschlagen: {exc}"
    rated = conn.execute(
        """SELECT t.title, t.year, t.media_type, f.rating, f.status FROM feedback f
           JOIN titles t ON t.id = f.title_id ORDER BY f.updated_at DESC LIMIT 20""").fetchall()
    n_rated = conn.execute("SELECT count(*) AS n FROM feedback WHERE rating IS NOT NULL").fetchone()["n"]
    return templates.TemplateResponse(request, "rate.html", {
        "media": media, "q": q, "results": results, "error": error, "rated": rated, "n_rated": n_rated,
        "card": None if q.strip() else next_to_rate(conn, media),
    })


@app.post("/bewerten")
def rate_post(request: Request, action: str = Form(...), title_id: str = Form(""), media_type: str = Form(""),
              tmdb_id: int = Form(0), media: str = Form("movie"), q: str = Form(""),
              score: int | None = Form(None)):
    from .tmdb import normalize
    conn = request.app.state.db
    if not title_id:
        title_id = f"{media_type}:{tmdb_id}"
        if not conn.execute("SELECT 1 FROM titles WHERE id = ?", (title_id,)).fetchone():
            upsert_title(conn, normalize(media_type, _api(request).details(media_type, tmdb_id)))
            conn.commit()
    if action == "unbekannt":
        conn.execute("INSERT OR REPLACE INTO rate_skip (title_id, skipped_at) VALUES (?, datetime('now'))",
                     (title_id,))
        conn.commit()
    else:
        _apply(conn, title_id, action, score)
    return RedirectResponse("/bewerten?" + urlencode({"media": _media(media), "q": q}), status_code=303)


@app.get("/info", response_class=HTMLResponse)
def info(request: Request):
    conn = request.app.state.db
    last = conn.execute("SELECT * FROM sync_log ORDER BY id DESC LIMIT 5").fetchall()
    per_service = conn.execute(
        "SELECT service, count(*) AS n FROM availability GROUP BY service ORDER BY service").fetchall()
    stats = conn.execute(
        "SELECT count(*) AS n, sum(rating IS NOT NULL) AS rated FROM feedback").fetchone()
    return templates.TemplateResponse(request, "info.html", {
        "syncs": last, "per_service": per_service, "stats": stats,
    })


@app.get("/health")
def health():
    return {"ok": True}
