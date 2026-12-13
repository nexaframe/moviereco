"""Weboberflaeche (FastAPI, serverseitiges HTML)."""
import json
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import moods as M
from .config import get_settings
from .db import clear_feedback, connect, set_feedback, upsert_title
from .recommend import Answers, pending_question, recommend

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


def tmdb_url(row: dict) -> str:
    return f"https://www.themoviedb.org/{row['media_type']}/{row['tmdb_id']}/watch?locale=DE"


templates.env.globals.update(M=M, POSTER=POSTER, tmdb_url=tmdb_url)


def _api(request: Request):
    from .tmdb import TMDB
    s = request.app.state.settings
    return TMDB(s.tmdb_token, s.language, s.region)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    conn = request.app.state.db
    counts = conn.execute("SELECT count(DISTINCT title_id) AS n FROM availability").fetchone()["n"]
    return templates.TemplateResponse(request, "index.html", {
        "pending": pending_question(conn), "available": counts,
    })


@app.get("/vorschlaege", response_class=HTMLResponse)
def suggestions(request: Request, mood: str = "", kind: str = "", duration: str = "", depth: str = "",
                exclude: str = ""):
    conn = request.app.state.db
    answers = Answers(mood or None, kind or None, duration or None, depth or None)
    excluded = {e for e in exclude.split(",") if e}
    picks = recommend(conn, answers, exclude=excluded)
    shown = ",".join(sorted(excluded | {p.row["id"] for p in picks}))
    return templates.TemplateResponse(request, "results.html", {
        "picks": picks, "answers": answers, "shown": shown,
        "query": {"mood": mood, "kind": kind, "duration": duration, "depth": depth},
    })


@app.post("/feedback")
def feedback(request: Request, title_id: str = Form(...), action: str = Form(...), back: str = Form("/")):
    conn = request.app.state.db
    mapping = {
        "watching": ("watching", None), "gut": ("seen", 1), "okay": ("seen", 0), "schlecht": ("seen", -1),
        "gesehen": ("seen", None), "nope": ("nope", None),
    }
    if action == "nicht":
        clear_feedback(conn, title_id)  # doch nicht geschaut -> wieder vorschlagbar
    elif action in mapping:
        status, rating = mapping[action]
        set_feedback(conn, title_id, status, rating)
    if not back.startswith("/"):
        back = "/"
    return RedirectResponse(back, status_code=303)


@app.get("/erfassen", response_class=HTMLResponse)
def capture(request: Request, q: str = ""):
    conn = request.app.state.db
    results, error = [], None
    if q.strip():
        try:
            results = _api(request).search(q.strip())[:12]
        except Exception as exc:
            error = f"Suche bei TMDB fehlgeschlagen: {exc}"
    rated = conn.execute(
        """SELECT t.title, t.year, t.media_type, f.rating, f.status, f.updated_at FROM feedback f
           JOIN titles t ON t.id = f.title_id ORDER BY f.updated_at DESC LIMIT 30""").fetchall()
    return templates.TemplateResponse(request, "capture.html", {
        "q": q, "results": results, "error": error, "rated": rated,
    })


@app.post("/erfassen")
def capture_post(request: Request, media_type: str = Form(...), tmdb_id: int = Form(...),
                 action: str = Form(...), q: str = Form("")):
    from .tmdb import normalize
    conn = request.app.state.db
    tid = f"{media_type}:{tmdb_id}"
    if not conn.execute("SELECT 1 FROM titles WHERE id = ?", (tid,)).fetchone():
        upsert_title(conn, normalize(media_type, _api(request).details(media_type, tmdb_id)))
    rating = {"gut": 1, "okay": 0, "schlecht": -1}.get(action)
    set_feedback(conn, tid, "nope" if action == "nope" else "seen", rating)
    return RedirectResponse(f"/erfassen?q={q}", status_code=303)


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
