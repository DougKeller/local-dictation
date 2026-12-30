#!/usr/bin/env bash
# Install dictate for the current user: venv, model download, systemd user
# service, and a desktop autostart entry that starts it at login (X11 only).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${DICTATE_VENV:-$HOME/.local/share/dictate/venv}"
UNIT_DIR="$HOME/.config/systemd/user"
AUTOSTART_DIR="$HOME/.config/autostart"

if [[ "${XDG_SESSION_TYPE:-x11}" != "x11" ]]; then
  echo "warning: dictate needs an X11 session (found ${XDG_SESSION_TYPE})" >&2
fi

missing=()
# python3-dev and gcc: evdev (pynput's Linux backend) has no binary wheels, so
# pip compiles its C extension against Python.h.
for pkg in python3-venv python3-dev gcc python3-gi python3-gi-cairo python3-cairo \
           python3-xlib gir1.2-gtk-3.0 libportaudio2 libnotify-bin; do
  dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
done
if ((${#missing[@]})); then
  echo "Installing system packages: ${missing[*]}"
  sudo apt-get install -y "${missing[@]}"
fi

# --system-site-packages: PyGObject, pycairo and python-xlib come from apt.
if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv --system-site-packages "$VENV"
fi
"$VENV/bin/pip" install --upgrade pip >/dev/null
"$VENV/bin/pip" install -r "$REPO/requirements.txt"

echo "Downloading the speech model (first run only)..."
"$VENV/bin/python" -c 'import onnx_asr; onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", quantization="int8")'

mkdir -p "$UNIT_DIR" "$AUTOSTART_DIR"
sed -e "s|@VENV@|$VENV|g" -e "s|@REPO@|$REPO|g" "$REPO/dictate.service.in" > "$UNIT_DIR/dictate.service"
cp "$REPO/dictate.desktop" "$AUTOSTART_DIR/dictate.desktop"

systemctl --user daemon-reload
systemctl --user restart dictate.service
echo "Installed. Hold Alt to dictate. Logs: journalctl --user -u dictate -f"
