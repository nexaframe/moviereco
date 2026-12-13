# MovieReco installieren (Proxmox)

Ein Skript legt den Container an und installiert die App. Du brauchst nur die Proxmox-Shell und deinen TMDB-Lesezugriffstoken.

## 1. Vorbereitung

- TMDB: unter Einstellungen → API den **Lesezugriffstoken (API Read Access Token)** kopieren, den langen Wert, nicht den kurzen API-Schlüssel.
- Freie IP überlegen (optional). Ohne Angabe holt sich der Container eine Adresse per DHCP.

## 2. Skript starten

Proxmox-Weboberfläche → Knoten `proxmox` → **Shell**. Dann einfügen:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/nexaframe/moviereco/HEAD/deploy/create-lxc.sh)"
```

Mit fester IP (Beispiel, Adresse anpassen):

```bash
IP=192.168.178.40/24 GW=192.168.178.1 bash -c "$(curl -fsSL https://raw.githubusercontent.com/nexaframe/moviereco/HEAD/deploy/create-lxc.sh)"
```

Das Skript
1. zeigt den Plan (Container-Nummer, 1 Kern, 512 MB RAM, 4 GB) und fragt „Weiter?“,
2. fragt den Token ab (Eingabe unsichtbar, landet nur in `/etc/moviereco.env` im Container),
3. lädt die Debian-Vorlage, legt den unprivilegierten Container an (Autostart an),
4. installiert die App als Dienst und startet den ersten Abgleich.

Am Ende steht die Adresse, z. B. `http://192.168.178.40:8000`.

## 3. Danach

- Erster Abgleich: dauert je nach Umfang 10 bis 30 Minuten. Stand: `pct exec <CTID> -- journalctl -u moviereco-sync -f` oder in der App unter **Info**.
- Name statt IP: in AdGuard unter Filter → DNS-Umschreibungen z. B. `filme.home` → IP des Containers.
- Handy: Seite öffnen, „Zum Home-Bildschirm“ wählen.
- Von unterwegs: über das WireGuard-VPN der Fritzbox wie die anderen Dienste.
- Backup: der Container läuft im nächtlichen Proxmox-Backup mit, wenn er dort ausgewählt ist (bei „alle Gäste“ automatisch).

## Update

```bash
pct exec <CTID> -- bash /opt/moviereco/deploy/install.sh
```

## Nützliches

| Was | Befehl |
| --- | --- |
| Abgleich sofort starten | `pct exec <CTID> -- systemctl start moviereco-sync` |
| Log der App | `pct exec <CTID> -- journalctl -u moviereco -n 50` |
| Anbieternamen bei TMDB prüfen | `pct exec <CTID> -- bash -c 'cd /opt/moviereco && set -a && . /etc/moviereco.env && .venv/bin/python -m app.sync --providers'` |
| Token ändern | `pct exec <CTID> -- nano /etc/moviereco.env`, danach `systemctl restart moviereco` |

Der Token gehört nie ins Repo oder in Notizen.

## Optional: IMDb- und Rotten-Tomatoes-Wertung

1. Kostenlosen Schlüssel holen: https://www.omdbapi.com/apikey.aspx (Variante „FREE“, 1000 Abrufe pro Tag). Der Schlüssel kommt per Mail und muss dort einmal aktiviert werden.
2. In der Proxmox-Shell die Konfiguration öffnen:
   ```
   pct exec 103 -- nano /etc/moviereco.env
   ```
3. Unten eine Zeile ergänzen: `OMDB_API_KEY=<dein Schlüssel>`, speichern mit Strg+O, Enter, Strg+X.
4. App neu starten:
   ```
   pct exec 103 -- systemctl restart moviereco
   ```

Die Wertungen werden nur für angezeigte Titel geholt und 30 Tage zwischengespeichert. Ohne Schlüssel zeigt die App nur die TMDB-Wertung.
