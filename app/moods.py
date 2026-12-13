"""Abbildung der Antworten auf TMDB-Genres und Schlagwoerter. Frei anpassbar."""

# TMDB-Genre-IDs (Filme und Serien gemischt)
ACTION, ADVENTURE, ANIMATION, COMEDY, CRIME, DOCUMENTARY, DRAMA = 28, 12, 16, 35, 80, 99, 18
FAMILY, FANTASY, HISTORY, HORROR, MUSIC, MYSTERY, ROMANCE = 10751, 14, 36, 27, 10402, 9648, 10749
SCIFI, THRILLER, WAR, WESTERN = 878, 53, 10752, 37
TV_ACTION, TV_SCIFI, TV_WAR, TV_KIDS, TV_REALITY = 10759, 10765, 10768, 10762, 10764

MOODS = {
    "lachen": {"label": "Lachen", "genres": {COMEDY: 1.0, FAMILY: 0.3, ANIMATION: 0.3}},
    "spannung": {"label": "Spannung", "genres": {THRILLER: 1.0, CRIME: 0.9, MYSTERY: 0.9}},
    "nachdenken": {"label": "Nachdenken", "genres": {DRAMA: 1.0, HISTORY: 0.8, DOCUMENTARY: 0.8, WAR: 0.6, TV_WAR: 0.6}},
    "gaensehaut": {"label": "Gänsehaut", "genres": {HORROR: 1.0, THRILLER: 0.6, MYSTERY: 0.6}},
    "wohlfuehlen": {"label": "Wohlfühlen", "genres": {ROMANCE: 1.0, COMEDY: 0.7, FAMILY: 0.7, MUSIC: 0.6, ANIMATION: 0.5}},
    "action": {"label": "Action", "genres": {ACTION: 1.0, TV_ACTION: 1.0, ADVENTURE: 0.8, SCIFI: 0.7, TV_SCIFI: 0.7, FANTASY: 0.5}},
}

MEDIA = {"movie": "Filme", "tv": "Serien"}

# Art innerhalb von Filme bzw. Serien
KINDS = {
    "fiktion": {"movie": "Spielfilm", "tv": "Serie"},
    "doku": {"movie": "Doku", "tv": "Doku"},
    "truecrime": {"movie": "True Crime", "tv": "True Crime"},
    "dokudrama": {"movie": "Doku-Drama", "tv": "Doku-Drama"},
}

TRUE_CRIME_KEYWORDS = {"true crime", "serial killer", "murder investigation", "unsolved murder", "cold case"}
DOKUDRAMA_KEYWORDS = {"docudrama", "based on true story", "based on a true story", "biography", "based on real events"}

DURATIONS = {"kurz": "Kurz", "egal": "Egal", "lang": "Darf lang sein"}
DEPTH = {"leicht": "Leichte Kost", "voll": "Volle Aufmerksamkeit"}

LIGHT_GENRES = {COMEDY, FAMILY, ROMANCE, ANIMATION, ACTION, ADVENTURE, TV_ACTION}
HEAVY_GENRES = {DRAMA, HISTORY, WAR, TV_WAR, DOCUMENTARY, MYSTERY, SCIFI}
EXCLUDE_ALWAYS = {TV_KIDS, TV_REALITY, 10763, 10766, 10767}  # Kinder, Reality, News, Soap, Talk
