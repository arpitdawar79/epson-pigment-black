#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source venv/bin/activate
dest="${1:-$HOME/Applications/Pigment.app}"
if [[ -e "$dest" && "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$dest/Contents/Info.plist" 2>/dev/null || true)" != "org.epsonpigmentblack.pigment" ]]; then
  echo "An unrelated app or folder already exists at $dest" >&2
  exit 1
fi
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/Pigment.iconset" "$tmp/Pigment.app/Contents/"{MacOS,Resources}
contents="$tmp/Pigment.app/Contents"
swiftc studio/Pigment.swift -o "$contents/MacOS/Pigment"
swift studio/Icon.swift "$tmp/Pigment.iconset"
iconutil -c icns "$tmp/Pigment.iconset" -o "$contents/Resources/Pigment.icns"
python - "$contents" <<'PY'
from pathlib import Path
import sys, plistlib
(Path(sys.argv[1])/'Info.plist').write_bytes(plistlib.dumps(dict(
    CFBundleDisplayName='Pigment', CFBundleName='Pigment', CFBundleIconFile='Pigment',
    CFBundleIdentifier='org.epsonpigmentblack.pigment', CFBundleExecutable='Pigment',
    CFBundleShortVersionString=Path('VERSION').read_text().strip(),CFBundleVersion='1', CFBundlePackageType='APPL',
    NSHighResolutionCapable=True, StudioRoot=str(Path.cwd()),
    NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True),
    NSLocalNetworkUsageDescription='Send reviewed print jobs directly to your Epson L8180.',
    NSDesktopFolderUsageDescription='Open your label PDFs and run the local print utility.')))
PY
codesign --force --sign - "$tmp/Pigment.app"
mkdir -p "$(dirname "$dest")"
ditto "$tmp/Pigment.app" "$dest"
codesign --verify "$dest"
printf 'Built %s\n' "$dest"
