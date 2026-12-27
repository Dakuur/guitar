#!/usr/bin/env bash
# Sets up guitar on a Raspberry Pi, for the current user and without root. Safe to run again.
set -euo pipefail
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}

for tool in git curl flock python3; do
  command -v "$tool" > /dev/null || { echo "Missing: $tool"; exit 1; }
done
python3 -c 'import sys, ensurepip; assert sys.version_info >= (3, 11)' || { echo "Needs Python 3.11 or later, with python3-venv"; exit 1; }

cd ~
[[ -d guitar ]] || git clone -q --branch production https://github.com/Dakuur/guitar.git guitar
cd guitar
if ! grep -qs '^SPOTIFY_CLIENT_ID=.' .env; then
  echo "Add ~/guitar/.env with your Client ID (see .env.example), then run this again"
  exit 1
fi
chmod 600 .env
if ! systemctl --user -q is-active guitar.service && curl -s -m 3 -o /dev/null http://127.0.0.1:8000/; then
  echo "Another program already uses port 8000"
  exit 1
fi

[[ -d .venv ]] || python3 -m venv .venv
.venv/bin/pip install -q --require-hashes -r deploy/requirements.txt

mkdir -p ~/.config/systemd/user
cp deploy/*.service deploy/*.timer ~/.config/systemd/user/
loginctl enable-linger # keep running without an open session
systemctl --user daemon-reload
systemctl --user enable -q guitar.service guitar-update.timer
systemctl --user restart guitar.service guitar-update.timer

for _ in {1..30}; do
  sleep 1
  if curl -fsS -m 3 -o /dev/null http://127.0.0.1:8000/ 2> /dev/null; then echo "guitar $(git rev-parse --short HEAD) is running"; exit 0; fi
done
journalctl --user -u guitar.service -n 20 --no-pager
exit 1
