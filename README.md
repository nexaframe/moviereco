# MovieReco

Private Web-App für den Homeserver: Nach ein paar Fragen schlägt sie drei Filme, Serien oder Dokus vor, die gerade auf Prime Video, WOW, ARD- oder ZDF-Mediathek laufen. Sortiert wird nach dem eigenen Feedback, bald ablaufende Titel kommen nach vorne.

- Konzept: [docs/KONZEPT.md](docs/KONZEPT.md)
- Installation auf Proxmox: [docs/INSTALLATION.md](docs/INSTALLATION.md)
- Stand: Phase 1 (Abgleich, Umschalter Filme/Serien, Fragen, Vorschläge mit Überspringen, Rückfrage und Bewerten mit Schieber 1–10)

## Entwicklung

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest
TMDB_READ_TOKEN=... .venv/bin/python -m app.sync      # Abgleich
TMDB_READ_TOKEN=... .venv/bin/uvicorn app.main:app     # http://127.0.0.1:8000
```

This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming-Verfügbarkeit: JustWatch.
