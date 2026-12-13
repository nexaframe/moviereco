"""Naechtlicher Abgleich: Was laeuft gerade auf den eigenen Diensten?

Aufruf: python -m app.sync            (voller Abgleich)
        python -m app.sync --providers (zeigt die TMDB-Anbieternamen fuer DE)
"""
import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone

from .config import Settings, get_settings
from .db import connect, now_iso, upsert_title
from .tmdb import TMDB, normalize

log = logging.getLogger("moviereco.sync")
MEDIA_TYPES = ("movie", "tv")


def resolve_providers(api: TMDB, services: dict[str, list[str]]) -> dict[str, dict[str, list[int]]]:
    """-> {'movie': {'Prime': [9, 2100]}, 'tv': {...}} anhand der Anbieternamen."""
    result: dict[str, dict[str, list[int]]] = {}
    for mt in MEDIA_TYPES:
        by_name = {p["provider_name"].lower(): p["provider_id"] for p in api.providers(mt)}
        result[mt] = {}
        for label, names in services.items():
            ids = [by_name[n.lower()] for n in names if n.lower() in by_name]
            if ids:
                result[mt][label] = ids
            else:
                log.warning("Kein TMDB-Anbieter gefunden fuer %s (%s, %s)", label, ", ".join(names), mt)
    return result


def run_sync(settings: Settings | None = None, api: TMDB | None = None, conn=None) -> str:
    settings = settings or get_settings()
    conn = conn or connect(settings.db_path)
    api = api or TMDB(settings.tmdb_token, settings.language, settings.region)
    started = now_iso()
    conn.execute("UPDATE sync_log SET ok=0, finished_at=?, message='abgebrochen' WHERE finished_at IS NULL", (started,))
    cur = conn.execute("INSERT INTO sync_log (started_at) VALUES (?)", (started,))
    log_id = cur.lastrowid
    conn.commit()
    try:
        providers = resolve_providers(api, settings.services)
        seen: dict[str, set[str]] = {}  # title_id -> services
        for mt in MEDIA_TYPES:
            for label, ids in providers[mt].items():
                page, total = 1, 1
                while page <= min(total, settings.max_pages):
                    data = api.discover(mt, ids, page)
                    total = data.get("total_pages", 1)
                    for r in data.get("results", []):
                        seen.setdefault(f"{mt}:{r['id']}", set()).add(label)
                    page += 1
                log.info("%s %s: %d Seiten", label, mt, min(total, settings.max_pages))

        stamp = now_iso()

        def mark_available(tid: str) -> None:
            for label in seen[tid]:
                conn.execute(
                    """INSERT INTO availability (title_id, service, last_seen, first_seen) VALUES (?, ?, ?, ?)
                       ON CONFLICT(title_id, service) DO UPDATE SET last_seen=excluded.last_seen""",
                    (tid, label, stamp, stamp))

        # Titel mit aktuellen Details sofort als verfuegbar eintragen
        cutoff = (datetime.now(timezone.utc) - timedelta(days=settings.details_max_age_days)).isoformat()
        fresh = {row["id"] for row in conn.execute(
            "SELECT id FROM titles WHERE details_at >= ? AND trailer IS NOT NULL", (cutoff,))}
        for tid in seen:
            if tid in fresh:
                mark_available(tid)
        conn.commit()

        # Details fuer neue oder alte Eintraege holen. Kurze Schreibvorgaenge, damit die App
        # waehrenddessen bewerten kann, und jeder fertige Titel ist sofort vorschlagbar.
        todo = [tid for tid in seen if tid not in fresh]
        for i, tid in enumerate(todo, 1):
            mt, tmdb_id = tid.split(":")
            try:
                row = normalize(mt, api.details(mt, int(tmdb_id)))
                upsert_title(conn, row)
                mark_available(tid)
                conn.commit()
            except Exception as exc:  # einzelner Titel darf den Lauf nicht stoppen
                conn.rollback()
                log.warning("Details fuer %s fehlgeschlagen: %s", tid, exc)
            if i % 500 == 0:
                log.info("Details %d/%d", i, len(todo))

        # Titel mit aelteren Details, die gerade nicht neu geladen wurden, aber bekannt sind
        known = {row["id"] for row in conn.execute("SELECT id FROM titles")}
        for tid in seen:
            if tid in known:
                mark_available(tid)
        conn.commit()

        conn.execute("CREATE TEMP TABLE IF NOT EXISTS seen_now (title_id TEXT, service TEXT)")
        conn.execute("DELETE FROM seen_now")
        conn.executemany("INSERT INTO seen_now VALUES (?, ?)",
                         [(tid, label) for tid, labels in seen.items() for label in labels])
        removed = conn.execute(
            """DELETE FROM availability WHERE NOT EXISTS (SELECT 1 FROM seen_now s
               WHERE s.title_id = availability.title_id AND s.service = availability.service)""").rowcount
        msg = f"{len(seen)} Titel verfuegbar, {len(todo)} Details geladen, {removed} nicht mehr verfuegbar"
        conn.execute("UPDATE sync_log SET finished_at=?, ok=1, message=? WHERE id=?", (now_iso(), msg, log_id))
        conn.commit()
        log.info(msg)
        return msg
    except Exception as exc:
        conn.execute("UPDATE sync_log SET finished_at=?, ok=0, message=? WHERE id=?",
                     (now_iso(), str(exc)[:500], log_id))
        conn.commit()
        raise


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # keine Zeile pro Anfrage
    parser = argparse.ArgumentParser(description="MovieReco Abgleich")
    parser.add_argument("--providers", action="store_true", help="Anbieternamen fuer die Region zeigen")
    args = parser.parse_args(argv)
    settings = get_settings()
    if args.providers:
        api = TMDB(settings.tmdb_token, settings.language, settings.region)
        for mt in MEDIA_TYPES:
            print(f"== {mt}")
            for p in sorted(api.providers(mt), key=lambda p: p["provider_name"].lower()):
                print(f"{p['provider_id']:>6}  {p['provider_name']}")
        return 0
    run_sync(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
