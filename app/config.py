"""Einstellungen aus Umgebungsvariablen (im Container aus /etc/moviereco.env)."""
import os
from dataclasses import dataclass, field

DEFAULT_SERVICES = (
    "Prime=Amazon Prime Video|Amazon Prime Video with Ads;"
    "WOW=WOW;"
    "ARD=ARD Mediathek;"
    "ZDF=ZDF"
)


def parse_services(spec: str) -> dict[str, list[str]]:
    """'Prime=A|B;WOW=C' -> {'Prime': ['A', 'B'], 'WOW': ['C']}"""
    services: dict[str, list[str]] = {}
    for part in spec.split(";"):
        if "=" not in part:
            continue
        label, names = part.split("=", 1)
        services[label.strip()] = [n.strip() for n in names.split("|") if n.strip()]
    return services


@dataclass
class Settings:
    tmdb_token: str = field(default_factory=lambda: os.environ.get("TMDB_READ_TOKEN", ""))
    db_path: str = field(default_factory=lambda: os.environ.get("MOVIERECO_DB", "data/moviereco.sqlite3"))
    services: dict = field(default_factory=lambda: parse_services(os.environ.get("MOVIERECO_SERVICES", DEFAULT_SERVICES)))
    region: str = field(default_factory=lambda: os.environ.get("MOVIERECO_REGION", "DE"))
    language: str = field(default_factory=lambda: os.environ.get("MOVIERECO_LANGUAGE", "de-DE"))
    max_pages: int = field(default_factory=lambda: int(os.environ.get("MOVIERECO_MAX_PAGES", "500")))
    details_max_age_days: int = 30


def get_settings() -> Settings:
    return Settings()
