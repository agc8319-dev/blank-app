#!/usr/bin/env bash
# One command: set up if needed, then launch.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "→ Creating virtualenv…"
  python3 -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate

echo "→ Installing requirements…"
pip install -q --upgrade pip
pip install -q -r requirements.txt

if [ ! -f .streamlit/secrets.toml ] && [ -z "${PSA_API_TOKEN:-}" ]; then
  cp .streamlit/secrets.toml.example .streamlit/secrets.toml
  echo "→ Created .streamlit/secrets.toml — paste your PSA token in it,"
  echo "  or just paste the token into the app sidebar."
fi

echo "→ Starting Slab Scanner…"
exec streamlit run streamlit_app.py
