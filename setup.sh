#!/usr/bin/env bash
# Build the application locally. No printer traffic during installation.
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then echo "The beta installer supports macOS."; exit 1; fi
if [[ "$(pwd -P)" == *" "* ]]; then
  echo "Move the source folder to a path without spaces (the upstream build uses Autotools)."
  exit 1
fi
if ! command -v brew >/dev/null; then
  for brew_bin in /opt/homebrew/bin/brew /usr/local/bin/brew; do
    if [[ -x "$brew_bin" ]]; then eval "$("$brew_bin" shellenv)"; break; fi
  done
fi
command -v brew >/dev/null || { echo "Install Homebrew from https://brew.sh/ first."; exit 1; }
xcode-select -p >/dev/null 2>&1 || { echo "Install Xcode Command Line Tools: xcode-select --install"; exit 1; }
deps=(python@3.14 autoconf automake libtool gettext glib pkgconf)
missing=()
for dep in "${deps[@]}"; do
  if ! brew list --versions "$dep" >/dev/null 2>&1; then missing+=("$dep"); fi
done
if (( ${#missing[@]} )); then
  echo "Install required Homebrew packages first: brew install ${missing[*]}"
  exit 1
fi
if [[ ! -x venv/bin/python ]]; then
  "$(brew --prefix python@3.14)/bin/python3.14" -m venv venv
fi
source venv/bin/activate
python -m pip install --only-binary=:all: -r requirements.txt
./build_pigment_renderer.sh
./build_studio.sh "${1:-$HOME/Applications/Pigment.app}"
echo "Installation complete. Open Pigment.app, choose a PDF and configure your printer."
