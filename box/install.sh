#!/bin/sh
# CamTrack Box installer for Debian 12, Ubuntu 22.04+/24.04 or Raspberry Pi OS (64-bit). Run as root from a copy of
# the CamTrack repository:   sudo sh box/install.sh --server https://<your CamTrack server>
#
# What it does: installs Python and ffmpeg, creates a "camtrack" system user, copies the edge agent to /opt/camtrack,
# makes a setup PIN for the box label, writes the agent config, and installs one systemd service that shows the
# pairing page on port 8090 and then runs the agent. Camera passwords are never asked for here; they are typed by
# the owner in the CamTrack app. Footage stays on the box (/var/lib/camtrack).
#
# Options: --server URL     the CamTrack server (required unless CAMTRACK_SERVER is set)
#          --hostname NAME  set the box's network name (default camtrack-box, so http://camtrack-box.local:8090)
#          --no-systemd     install files only (for containers and tests)
#          --skip-packages  do not run apt-get (packages already installed)
set -eu

SERVER="${CAMTRACK_SERVER:-}"
HOSTNAME_WANTED="camtrack-box"
USE_SYSTEMD=1
INSTALL_PACKAGES=1
while [ $# -gt 0 ]; do
  case "$1" in
    --server) SERVER="$2"; shift 2 ;;
    --hostname) HOSTNAME_WANTED="$2"; shift 2 ;;
    --no-systemd) USE_SYSTEMD=0; shift ;;
    --skip-packages) INSTALL_PACKAGES=0; shift ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

if [ "$(id -u)" -ne 0 ]; then echo "Run this as root (sudo)." >&2; exit 1; fi
case "$SERVER" in
  https://*) ;;
  "") echo "Give your CamTrack server: --server https://..." >&2; exit 2 ;;
  *) echo "The server address must start with https://" >&2; exit 2 ;;
esac

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/camtrack
DATA=/var/lib/camtrack
ETC=/etc/camtrack

if [ "$INSTALL_PACKAGES" -eq 1 ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q --no-install-recommends python3 python3-venv python3-pip ffmpeg avahi-daemon ca-certificates
fi

id camtrack >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin camtrack
# Let the agent find USB cameras if the owner plugs one in.
getent group video >/dev/null 2>&1 && usermod -a -G video camtrack || true

mkdir -p "$APP" "$DATA" "$ETC"
rm -rf "$APP/edge-agent" "$APP/edge_core"
cp -r "$REPO/edge-agent" "$APP/edge-agent"
cp -r "$REPO/edge_core" "$APP/edge_core"
rm -f "$APP/edge-agent/config.yaml" "$APP/edge-agent/edge_queue.db"   # never ship a developer's pairing
find "$APP" -name "__pycache__" -type d -prune -exec rm -rf {} +

if [ ! -x "$APP/venv/bin/python" ]; then python3 -m venv "$APP/venv"; fi
"$APP/venv/bin/pip" install -q --upgrade pip
"$APP/venv/bin/pip" install -q -r "$APP/edge-agent/requirements.txt"

# Setup PIN: 8 random digits, readable by the service only. Printed once for the box label.
if [ ! -s "$ETC/box-pin" ]; then
  "$APP/venv/bin/python" -c "import secrets; print(''.join(secrets.choice('0123456789') for _ in range(8)))" > "$ETC/box-pin"
  NEW_PIN=1
else
  NEW_PIN=0
fi
chown root:camtrack "$ETC/box-pin"
chmod 0640 "$ETC/box-pin"

if [ ! -f "$DATA/config.yaml" ]; then
  cat > "$DATA/config.yaml" <<YAML
agent_name: "CamTrack Box"
backend_url: "$SERVER"
detector:
  type: onnx
  onnx_model_path: $APP/edge-agent/models/yolox_nano.onnx
  confidence_threshold: 0.45
queue_db_path: $DATA/edge_queue.db
recording:
  dir: $DATA/recordings
YAML
fi
chown -R camtrack:camtrack "$DATA"
chmod 0750 "$DATA"
chmod 0640 "$DATA/config.yaml"

if [ "$USE_SYSTEMD" -eq 1 ]; then
  sed -e "s#@APP@#$APP#g" -e "s#@DATA@#$DATA#g" -e "s#@ETC@#$ETC#g" -e "s#@SERVER@#$SERVER#g" \
    "$REPO/box/camtrack-box.service" > /etc/systemd/system/camtrack-box.service
  if [ -n "$HOSTNAME_WANTED" ] && command -v hostnamectl >/dev/null 2>&1; then
    hostnamectl set-hostname "$HOSTNAME_WANTED" || true
  fi
  systemctl daemon-reload
  systemctl enable --now camtrack-box.service
fi

echo "CamTrack Box installed."
if [ "$NEW_PIN" -eq 1 ]; then
  echo "Setup PIN (write it on the box label, it is needed to pair): $(cat "$ETC/box-pin")"
fi
echo "Pair it: on a phone on the same network open http://${HOSTNAME_WANTED}.local:8090 (or http://<box IP>:8090)."
