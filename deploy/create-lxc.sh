#!/usr/bin/env bash
# MovieReco: legt auf dem Proxmox-Host einen Debian-LXC an und installiert die App darin.
# Aufruf in der Proxmox-Shell (als root):
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/nexaframe/moviereco/HEAD/deploy/create-lxc.sh)"
# Optionen per Umgebungsvariable, z. B.:  CTID=106 IP=192.168.178.40/24 GW=192.168.178.1 bash create-lxc.sh
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/nexaframe/moviereco.git}"
CTID="${CTID:-$(pvesh get /cluster/nextid)}"
CT_HOSTNAME="${CT_HOSTNAME:-moviereco}"
STORAGE="${STORAGE:-local-lvm}"
TEMPLATE_STORAGE="${TEMPLATE_STORAGE:-local}"
BRIDGE="${BRIDGE:-vmbr0}"
IP="${IP:-dhcp}"            # z. B. 192.168.178.40/24 (dann auch GW setzen)
GW="${GW:-}"
CORES="${CORES:-1}"
MEMORY="${MEMORY:-512}"
SWAP="${SWAP:-256}"
DISK="${DISK:-4}"

say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mFehler: %s\033[0m\n' "$*" >&2; exit 1; }

command -v pct >/dev/null || die "Dieses Skript läuft nur in der Proxmox-Shell (pct fehlt)."
[ "$(id -u)" = 0 ] || die "Bitte als root ausführen."
pct status "$CTID" >/dev/null 2>&1 && die "Container $CTID gibt es schon. Andere CTID wählen: CTID=... bash create-lxc.sh"

say "Plan: Container $CTID '$CT_HOSTNAME', $CORES Kern, ${MEMORY} MB RAM, ${DISK} GB auf $STORAGE, Netz $IP"
read -r -p "Weiter? [j/N] " ok
[[ "$ok" =~ ^[jJyY]$ ]] || die "Abgebrochen, nichts verändert."

say "TMDB-Lesezugriffstoken (API Read Access Token, der lange Wert). Eingabe bleibt unsichtbar."
read -r -s -p "Token: " TMDB_TOKEN; echo
[ -n "$TMDB_TOKEN" ] || die "Kein Token eingegeben."

say "Debian-Vorlage suchen"
ARCH="$(dpkg --print-architecture)"   # amd64 auf dem Futro
pveam update >/dev/null
find_template() { pveam available --section system | awk '{print $2}' | grep -E "^debian-$1-standard_.*_${ARCH}\.tar" | sort -V | tail -1; }
TEMPLATE="$(find_template 13 || true)"
[ -n "$TEMPLATE" ] || TEMPLATE="$(find_template 12 || true)"
[ -n "$TEMPLATE" ] || die "Keine Debian-Vorlage für $ARCH gefunden."
if ! pveam list "$TEMPLATE_STORAGE" | grep -q "$TEMPLATE"; then
  say "Vorlage herunterladen (ca. 130 MB)"
  pveam download "$TEMPLATE_STORAGE" "$TEMPLATE" || die "Download der Vorlage fehlgeschlagen. Nichts angelegt."
fi
pveam list "$TEMPLATE_STORAGE" | grep -q "$TEMPLATE" || die "Vorlage $TEMPLATE fehlt nach dem Download. Nichts angelegt."
echo "Vorlage: $TEMPLATE"

NET="name=eth0,bridge=$BRIDGE,ip=$IP"
[ "$IP" != "dhcp" ] && [ -n "$GW" ] && NET="$NET,gw=$GW"

say "Container anlegen"
pct create "$CTID" "$TEMPLATE_STORAGE:vztmpl/$TEMPLATE" \
  --hostname "$CT_HOSTNAME" --cores "$CORES" --memory "$MEMORY" --swap "$SWAP" \
  --rootfs "$STORAGE:$DISK" --net0 "$NET" --unprivileged 1 --features nesting=1 \
  --onboot 1 --description "MovieReco: Film-Empfehlungen. Repo: $REPO_URL"
pct start "$CTID"

say "Warten auf Netzwerk im Container"
for _ in $(seq 1 30); do
  pct exec "$CTID" -- getent hosts github.com >/dev/null 2>&1 && break
  sleep 2
done
pct exec "$CTID" -- getent hosts github.com >/dev/null 2>&1 || die "Container hat kein Internet/DNS."

say "Token im Container ablegen (/etc/moviereco.env, nur für root und die App lesbar)"
printf 'TMDB_READ_TOKEN=%s\n' "$TMDB_TOKEN" | pct exec "$CTID" -- sh -c 'umask 077; cat > /etc/moviereco.env'
unset TMDB_TOKEN

say "App installieren"
pct exec "$CTID" -- env LANG=C.UTF-8 LC_ALL=C.UTF-8 bash -c "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git ca-certificates >/dev/null \
  && git clone -q '$REPO_URL' /opt/moviereco && bash /opt/moviereco/deploy/install.sh"

CT_IP="$(pct exec "$CTID" -- hostname -I | awk '{print $1}')"
say "Fertig"
echo "Container: $CTID ($CT_HOSTNAME), IP: $CT_IP"
echo "App:       http://$CT_IP:8000"
echo "Der erste Abgleich läuft jetzt im Hintergrund und kann 10 bis 30 Minuten dauern."
echo "Stand ansehen: pct exec $CTID -- journalctl -u moviereco-sync -f"
echo "Update später: pct exec $CTID -- bash /opt/moviereco/deploy/install.sh"
