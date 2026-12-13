# MovieReco – Konzept

Stand: 13.12.2026 · Plan als Claude-Doc: https://claude.ai/artifact/Xg3tVDTPh1q6Py6wF9ypuH

## Ziel

Eine kleine Web-App auf dem Homeserver schlägt nach drei bis vier kurzen Fragen genau drei Filme, Serien oder Dokus vor, die gerade auf Prime Video, WOW, ARD Mediathek oder ZDF laufen. Die Reihenfolge richtet sich nach Michaels eigenem Feedback, nicht nach fremden Bewertungen oder Plattform-Promo. Titel, die bald verschwinden, rücken nach vorne. Ob ein Film neu oder alt ist, spielt keine Rolle. Ein Nutzer, Zugriff per Handy oder Fernseher-Browser.

## Ablauf

1. App öffnen (Handy oder TV-Browser, nur Heimnetz/WireGuard).
2. Rückfrage zum letzten Vorschlag: „Gestern geschaut? Wie war er?“ (Daumen hoch, neutral, runter, nicht geschaut).
3. Drei bis vier Fragen: Stimmung, Art (Film, Serie, Doku), Zeit, Anspruch. Jede überspringbar. Knopf „Einfach überraschen“ überspringt alle.
4. Drei Vorschläge mit Poster, Kurzinhalt, Laufzeit, Dienst und ggf. „Nur noch 5 Tage in der ARD Mediathek“.
5. Aktionen pro Vorschlag: „Schaue ich“, „Schon gesehen“ (mit Bewertung), „Nein danke“ (nie wieder zeigen), „Merken“.

Im Hintergrund holt ein nächtlicher Abgleich alle Titel der vier Dienste und die Ablaufdaten in die lokale SQLite-Datenbank. Vorschläge kommen ohne Wartezeit aus der Datenbank.

## Datenquellen

| Quelle | Wofür | Hinweis |
| --- | --- | --- |
| TMDB-API | Filme, Serien, Dokus mit Genres, Schlagwörtern, Regie, Darstellern, Poster, Verfügbarkeit in DE | kostenlos für private Nutzung. Pflicht: TMDB-Logo und Hinweis „This product uses the TMDB API but is not endorsed or certified by TMDB.“ im Info-Bereich |
| JustWatch (über TMDB, `watch/providers`) | Welcher Titel läuft auf Prime, WOW, ARD, ZDF | Quellenangabe „Daten: JustWatch“ Pflicht |
| Seiten der ARD- und ZDF-Mediathek | Ablaufdatum („verfügbar bis“, bei ZDF im Quelltext als `expires`) | kann brechen, wenn die Seiten umgebaut werden |
| Prime-Video-Merkliste im Browser | Ablaufdatum bei Prime („Mit Prime verfügbar bis“) | nur für Titel auf der Merkliste, Auslese-Weg erst testen (Phase 3) |

Für WOW gibt es keine bekannte Quelle für Ablaufdaten. TMDB und IMDb sind verschiedene Datenbanken; IMDb hat keine kostenlose Schnittstelle.

## Empfehlungslogik

**Harte Filter**
- Läuft gerade auf Prime Video (Abo), WOW, ARD Mediathek oder ZDF. Leih- und Kaufangebote fallen raus.
- Noch nicht gesehen, nicht „Nein danke“. Serien: noch nicht angefangen oder neue Staffel.

**Punktzahl**

```
Score = 0,45 · Geschmack + 0,25 · Passung + 0,20 · Ablauf + 0,10 · Zufall
```

- Geschmack: Ähnlichkeit zu Titeln mit Daumen hoch (Genres, Schlagwörter, Regie, Darsteller, Sender). Daumen runter zieht Ähnliches nach unten.
- Passung: wie gut der Titel zu den Antworten des Abends passt. Abbildung Antwort → TMDB-Genres/Schlagwörter in einer Konfigurationsdatei (z. B. Spannung → Thriller, Krimi, Mystery; True Crime → Dokumentation + Schlagwörter „true crime“, „murder“).
- Ablauf: voller Bonus bei ≤ 7 Tagen Restlaufzeit, halber bei ≤ 14 Tagen.
- Zufall: etwas Abwechslung.
- Kein Altersfaktor, kein Neuheitsbonus.
- Kaltstart: bis ca. 30 eigene Bewertungen hilft die TMDB-Wertung als Platzhalter im Geschmacksteil, danach fällt sie weg.

**Stimmungen:** Lachen, Spannung, Nachdenken, Gänsehaut, Wohlfühlen, Action.
**Doku-Schwerpunkt:** True Crime und Doku-Drama als eigene Knöpfe.

## Verlauf („zuletzt gesehen“)

| Weg | Wann |
| --- | --- |
| Nachfrage der App am Tag nach einem Vorschlag | Phase 1/2 |
| Schnellerfassung bekannter Titel per Suchfeld beim Einrichten | Phase 1 |
| Import Prime-Video-Verlauf als CSV (Browser-Skript, mit deutschem Konto erst testen) | Phase 2 |
| WOW, ARD, ZDF: kein Export, nur Nachfrage/manuell | – |

## Technik und Betrieb

- Debian-LXC auf dem Proxmox-Futro, unprivilegiert, ohne Docker. 1 Kern, 512 MB RAM, 4 GB Platte.
- Python + FastAPI als systemd-Dienst, SQLite, Oberfläche HTML + htmx als PWA.
- Nächtlicher Abgleich nach dem Proxmox-Backup.
- Zugriff nur Heimnetz und WireGuard, ohne Login, ohne HTTPS. Name über AdGuard.
- Installationsskript im Repo (`docs/INSTALLATION.md` folgt mit Phase 1).
- Der TMDB-Lesezugriffstoken liegt nur in `.env` im Container, nie im Repo.

## Fahrplan

1. **Phase 1, Grundgerüst:** TMDB-Abgleich (Filme, Serien, Dokus), Fragen-Ablauf, drei Vorschläge, Daumen hoch/runter, Schnellerfassung, Installation im LXC.
2. **Phase 2, Geschmack und Ablauf:** Geschmacksteil, Nachfrage „geschaut?“, Ablaufdaten ARD/ZDF mit Bonus und Hinweis, „Einfach überraschen“, Prime-CSV-Import.
3. **Phase 3, Feinschliff:** Ablaufdaten Prime über Merkliste testen, Merkliste, Statistik, neue Staffeln melden, optional Freitext-Wunsch per Sprachmodell.

## TMDB-Zugang

Antrag im TMDB-Konto unter Einstellungen → API. Angaben:

| Feld | Eintrag |
| --- | --- |
| Art der Nutzung | persönlich, nicht kommerziell; Anwendungsart „Website“ oder „Sonstiges“ |
| Name | MovieReco |
| Anwendungs-URL | https://github.com/nexaframe/moviereco |
| Zusammenfassung | Private web app on my home server that suggests movies, series and documentaries from my streaming subscriptions based on my own ratings. Single user, not public, non-commercial. TMDB and JustWatch are credited in the app. |

Die App nutzt das „Lesezugriffstoken (API Read Access Token)“.

## Entscheidungen (13.12.2026, Michael)

- Proxmox-LXC ohne Docker.
- Ein Nutzer, kein Login.
- Filme, Serien und Dokus (True Crime, Doku-Drama).
- WOW bleibt drin, auch ohne Ablaufdaten (Michael zahlt und nutzt es).
- TMDB-Zugang ist beantragt.
- Geschmack aus eigenem Feedback statt externer Wertung; neue Filme nicht benachteiligen; bald ablaufende Titel bevorzugen.

## Offen

- IP und Container-ID für den neuen LXC.
