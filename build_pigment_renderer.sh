#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
root="$(pwd -P)"
source venv/bin/activate
commit=ef2690a47e495c48bf6b61843d262f7e10f348e3
checksum=9a7a05ed1165089e52af308c97a483114f1720c345622b32df1d31f7aef5dd1c
mkdir -p research
archive="$root/research/gutenprint-$commit.tar.gz"
source_dir="$root/research/gutenprint-$commit"
prefix="$root/research/gutenprint-local"
if [[ ! -f "$archive" ]]; then
  curl --fail --location --retry 3 "https://codeload.github.com/sliedes/gutenprint/tar.gz/$commit" -o "$archive.part"
  mv "$archive.part" "$archive"
fi
printf '%s  %s\n' "$checksum" "$archive" | shasum -a 256 -c -
if [[ ! -d "$source_dir" ]]; then
  tar -xzf "$archive" -C "$root/research"
fi
brew_root="$(brew --prefix)"
export PATH="$brew_root/opt/gettext/bin:$brew_root/opt/libtool/libexec/gnubin:$PATH"
export PKG_CONFIG_PATH="$brew_root/opt/glib/lib/pkgconfig:$brew_root/opt/gettext/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
cd "$source_dir"
./autogen.sh --prefix="$prefix" --without-gimp2 --without-cups --disable-nls --disable-testpattern --disable-escputil
make -j4
make install
cd "$root"
cp l8180_inputslots.xml "$prefix/share/gutenprint/5.3/xml/escp2/inputslots/l8180.xml"
python - "$prefix" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1]) / 'share/gutenprint/5.3/xml/escp2/model/model_139.xml'
data = p.read_text()
if 'inputslots/rx680.xml' not in data and 'inputslots/l8180.xml' not in data:
    raise SystemExit('Unexpected upstream feeder profile; refusing to patch')
p.write_text(data.replace('inputslots/rx680.xml', 'inputslots/l8180.xml'))
PY
clang -Wall -Wextra -O3 -dynamiclib packbits.c -o libpigment_packbits.dylib
clang -O2 -I"$prefix/include" pigment_raster.c -L"$prefix/lib" -lgutenprint "-Wl,-rpath,$prefix/lib" -o pigment_raster
./pigment_raster --geometry
