#!/usr/bin/env bash
# Installiert oder aktualisiert MovieReco IM Container (Debian). Mehrfach ausführbar.
set -euo pipefail
APP_DIR=/opt/moviereco
DATA_DIR=/var/lib/moviereco
ENV_FILE=/etc/moviereco.env

export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq python3 python3-venv git sqlite3 ca-certificates >/dev/null

id moviereco >/dev/null 2>&1 || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin moviereco
install -d -o moviereco -g moviereco -m 750 "$DATA_DIR"
chown -R moviereco:moviereco "$DATA_DIR"   # falls Dateien versehentlich root gehoeren

# Erst den neuen Stand holen, dann die frische Kopie dieses Skripts ausführen
if [ -d "$APP_DIR/.git" ] && [ "${MOVIERECO_PULLED:-}" != 1 ]; then
  git -C "$APP_DIR" pull -q --ff-only
  MOVIERECO_PULLED=1 exec bash "$APP_DIR/deploy/install.sh"
fi

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

touch "$ENV_FILE"
chown root:moviereco "$ENV_FILE"; chmod 640 "$ENV_FILE"
grep -q '^MOVIERECO_DB=' "$ENV_FILE" || echo "MOVIERECO_DB=$DATA_DIR/moviereco.sqlite3" >> "$ENV_FILE"

install -m 644 "$APP_DIR"/deploy/systemd/*.service "$APP_DIR"/deploy/systemd/*.timer /etc/systemd/system/
ln -sf "$APP_DIR/deploy/install.sh" /usr/local/bin/moviereco-update
chmod +x "$APP_DIR/deploy/install.sh"

systemctl daemon-reload
systemctl enable -q --now moviereco.service moviereco-sync.timer
systemctl restart moviereco.service

# Erster Abgleich, falls es noch keinen erfolgreichen gab (nur lesend pruefen, als App-Nutzer)
DB="$DATA_DIR/moviereco.sqlite3"
if ! { [ -f "$DB" ] && runuser -u moviereco -- sqlite3 -readonly "$DB" "SELECT 1 FROM sync_log WHERE ok=1 LIMIT 1" 2>/dev/null | grep -q 1; }; then
  systemctl start --no-block moviereco-sync.service
fi
echo "MovieReco installiert: http://$(hostname -I | awk '{print $1}'):8000"
