#!/usr/bin/env bash
# Lentokoneviestien tulkki selaimeen: @airframes/acars-decoder (MIT) yhdeksi tiedostoksi bmmonitor/static/vendor/acars/.
# Ajetaan käsin, kun versiota vaihdetaan. Tarvitsee Noden (npm). Kirjasto ei ota yhteyttä verkkoon; testi vahtii tätä.
#   tools/make_acars_decoder.sh [versio]
set -euo pipefail
VER="${1:-1.22.1}"
OUT="$(cd "$(dirname "$0")/.." && pwd)/bmmonitor/static/vendor/acars"
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
cd "$W"
npm init -y >/dev/null
npm i --ignore-scripts --no-audit --no-fund "@airframes/acars-decoder@$VER" esbuild@0.25.12 >/dev/null
echo 'export {MessageDecoder} from "@airframes/acars-decoder";' > e.mjs
node node_modules/esbuild/install.js 2>/dev/null || true
node_modules/.bin/esbuild e.mjs --bundle --minify --format=iife --global-name=AcarsDecoder --target=es2020 --charset=utf8 --legal-comments=none \
  --banner:js="/* @airframes/acars-decoder $VER (MIT, Airframes contributors), pako (MIT AND Zlib). LICENSE.txt */" --outfile="$OUT/acars-decoder.js"
{ echo "@airframes/acars-decoder $VER - https://github.com/airframesio/acars-decoder-typescript"; echo
  L=node_modules/@airframes/acars-decoder; cat "$L/License.md" 2>/dev/null || cat "$L"/LICENSE* 2>/dev/null || curl -fsSL "https://raw.githubusercontent.com/airframesio/acars-decoder-typescript/master/License.md"
  echo; echo "----"; echo "pako $(node -p "require('./node_modules/pako/package.json').version") - https://github.com/nodeca/pako"; echo; cat node_modules/pako/LICENSE; echo; echo "----"
  echo "airports.json: OurAirports (https://ourairports.com/data/), public domain (Unlicense). tools/make_airports.py"; } > "$OUT/LICENSE.txt"
ls -la "$OUT"
