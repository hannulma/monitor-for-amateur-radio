#!/usr/bin/env bash
# Kääntää Direwolfin (GPL, wb2osz/direwolf) ohjelmapaketin mukaan: Linux x86_64 ja macOS universal2.
# Hamlib (lähettimen avaus rigctld:n kautta, PTT RIG) ja macOS:ssä PortAudio käännetään staattisiksi, jotta
# valmis direwolf ei tarvitse käyttäjän koneelle asennettuja kirjastoja (Linuxissa vain ALSA ja libudev, jotka
# ovat työpöytäjakeluissa valmiina).
#
# Käyttö: tools/build_direwolf.sh <kohdekansio>   → <kohde>/direwolf, gen_packets, data-tiedostot ja LICENSE
set -euo pipefail

mkdir -p "$(dirname "${1:-build/direwolf}")"
OUT="$(cd "$(dirname "${1:-build/direwolf}")" && pwd)/$(basename "${1:-build/direwolf}")"
DW_REPO=https://github.com/wb2osz/direwolf
DW_REF=eda1383f5fa9d8ba3cb27f99db1d2c79494404c9      # 1.8.2 (toukokuu 2026, sisältää KISS- ja MIC-E-tietoturvakorjaukset)
HAMLIB_VER=4.6.5
PORTAUDIO_TAG=v19.7.0
HIDAPI_TAG=hidapi-0.14.0
JOBS=$( (nproc || sysctl -n hw.ncpu) 2>/dev/null || echo 4)
WORK="$(mktemp -d)"
PREFIX="$WORK/prefix"
OS="$(uname -s)"
case "$OS" in MINGW*|UCRT*|MSYS*|CLANG*) OS=Windows ;; esac
CMAKE_EXTRA=()
EXE=""
if [ "$OS" = "Windows" ]; then
  EXE=".exe"
  CMAKE_EXTRA+=(-G "MSYS Makefiles" -DCMAKE_EXE_LINKER_FLAGS="-static")
  WINFLAGS="-include assert.h -Wno-error=implicit-function-declaration"     # Hamlib 4.6.5 + GCC 15 (precise_time.c)
else
  WINFLAGS=""
fi
CMAKE_EXTRA+=(-DCMAKE_POLICY_VERSION_MINIMUM=3.5)        # CMake 4: vanhat cmake_minimum_required-rivit
if [ "$OS" = "Darwin" ]; then
  export MACOSX_DEPLOYMENT_TARGET=11.0
  ARCHS="-arch arm64 -arch x86_64"
  CMAKE_EXTRA+=(-DCMAKE_OSX_ARCHITECTURES="arm64;x86_64" -DCMAKE_OSX_DEPLOYMENT_TARGET=11.0)
else
  ARCHS=""
fi

echo "== Hamlib $HAMLIB_VER (staattinen)"
cd "$WORK"
curl -fsSL -o hamlib.tgz "https://github.com/Hamlib/Hamlib/releases/download/$HAMLIB_VER/hamlib-$HAMLIB_VER.tar.gz"
tar xzf hamlib.tgz
cd "hamlib-$HAMLIB_VER"
CFLAGS="-O2 $ARCHS $WINFLAGS" CXXFLAGS="-O2 $ARCHS" LDFLAGS="$ARCHS" ./configure --prefix="$PREFIX" --enable-static --disable-shared \
  --disable-dependency-tracking --without-libusb --without-cxx-binding --without-perl-binding --without-tcl-binding \
  --without-python-binding --without-lua-binding --without-readline --without-xml-support --without-indi \
  --disable-winradio >/dev/null
make -j"$JOBS" >/dev/null
make install >/dev/null

if [ "$OS" = "Darwin" ]; then
  echo "== PortAudio $PORTAUDIO_TAG (staattinen, universal)"
  cd "$WORK"
  git clone -q --depth 1 --branch "$PORTAUDIO_TAG" https://github.com/PortAudio/portaudio.git portaudio
  cmake -S portaudio -B pa-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DPA_BUILD_SHARED=OFF -DPA_BUILD_STATIC=ON -DBUILD_SHARED_LIBS=OFF "${CMAKE_EXTRA[@]}" >/dev/null
  cmake --build pa-build -j"$JOBS" >/dev/null
  cmake --install pa-build >/dev/null
  echo "== hidapi $HIDAPI_TAG (staattinen, universal; CM108-lähettimen avaus)"
  git clone -q --depth 1 --branch "$HIDAPI_TAG" https://github.com/libusb/hidapi.git hidapi
  cmake -S hidapi -B hid-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" -DBUILD_SHARED_LIBS=OFF \
    "${CMAKE_EXTRA[@]}" >/dev/null
  cmake --build hid-build -j"$JOBS" >/dev/null
  cmake --install hid-build >/dev/null
  CMAKE_EXTRA+=(-DPORTAUDIO_INCLUDE_DIRS="$PREFIX/include" -DPORTAUDIO_LIBRARIES="$PREFIX/lib/libportaudio.a"
                -DHIDAPI_INCLUDE_DIRS="$PREFIX/include/hidapi" -DHIDAPI_LIBRARIES="$PREFIX/lib/libhidapi.a")
fi

echo "== Direwolf $DW_REF"
cd "$WORK"
mkdir dw && cd dw
git init -q && git remote add origin "$DW_REPO"
git fetch -q --depth 1 origin "$DW_REF" && git checkout -q FETCH_HEAD
# Muutos (GPL: merkitty SOURCES.txt:hen): KISS TCP -portti vain paikalliseen osoitteeseen 127.0.0.1. Alkuperäinen
# kuuntelee kaikkia verkkoliitäntöjä ilman tunnistautumista – lähiverkon laite voisi lähettää käyttäjän radiolla.
sed -i.orig -e 's/getaddrinfo(NULL, tcp_port_str/getaddrinfo("127.0.0.1", tcp_port_str/' \
  -e 's/sockaddr.sin_addr.s_addr = INADDR_ANY;/sockaddr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);/' src/kissnet.c
grep -q 'getaddrinfo("127.0.0.1", tcp_port_str' src/kissnet.c && grep -q 'htonl(INADDR_LOOPBACK)' src/kissnet.c \
  || { echo "kissnet.c-muutos epäonnistui"; exit 1; }
rm -f src/kissnet.c.orig
# Muutos 2 (Windows): lähtölaite "null" = ei äänikorttia ulospäin. SDR-tikulla on vain vastaanotto, ja alkuperäinen vaatii
# silloinkin äänilähdön (Linuxissa ALSAn null-laite ja macOS:ssä standardisyöte eivät avaa lähtöä).
sed -i.orig -e 's/WAVE_MAPPER \&\& strlen(pa->adev\[a\].adevice_out) >= 1) {/WAVE_MAPPER \&\& strlen(pa->adev[a].adevice_out) >= 1 \&\& strcasecmp(pa->adev[a].adevice_out, "null") != 0) {/' \
  -e 's/err = waveOutOpen (/err = strcasecmp(pa->adev[a].adevice_out, "null") == 0 ? MMSYSERR_NOERROR : waveOutOpen (/' src/audio_win.c
grep -q '"null") != 0) {' src/audio_win.c && grep -q 'MMSYSERR_NOERROR : waveOutOpen' src/audio_win.c \
  || { echo "audio_win.c-muutos epäonnistui"; exit 1; }
rm -f src/audio_win.c.orig
# Muutos 3 (Windows): tuloste heti eikä 4 kt:n erissä, kun se menee ohjelmalle putkessa. Muuten ohjelma ei näe, että Direwolf on
# käynnissä, eikä äänitasoa. Muissa järjestelmissä alkuperäinen tekee tämän itse (setlinebuf).
sed -i.orig 's|^\t//setlinebuf (stdout);   setvbuf???|\tsetvbuf (stdout, NULL, _IONBF, 0);|' src/direwolf.c
grep -q 'setvbuf (stdout, NULL, _IONBF, 0);' src/direwolf.c || { echo "direwolf.c-muutos epäonnistui"; exit 1; }
rm -f src/direwolf.c.orig
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig"
EXTRA_LIBS=""
[ "$OS" = "Windows" ] && EXTRA_LIBS="-lws2_32 -lwinmm -liphlpapi -lsetupapi -lhid"
[ "$OS" = "Darwin" ] && EXTRA_LIBS="-framework CoreAudio -framework AudioToolbox -framework AudioUnit -framework CoreServices -framework Carbon -framework IOKit -framework CoreFoundation -framework AppKit"
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$PREFIX" \
  -DHAMLIB_INCLUDE_DIR="$PREFIX/include" -DHAMLIB_LIBRARY="$PREFIX/lib/libhamlib.a" \
  -DCMAKE_C_STANDARD_LIBRARIES="$EXTRA_LIBS -lpthread -lm $([ "$OS" = Linux ] && echo -ldl)" "${CMAKE_EXTRA[@]}" > "$WORK/dw-cmake.log"
grep -iE "hamlib|portaudio|alsa|udev" "$WORK/dw-cmake.log" || true
cmake --build build -j"$JOBS" --target direwolf gen_packets atest >/dev/null

mkdir -p "$OUT"
cp "build/src/direwolf$EXE" "build/src/gen_packets$EXE" "build/src/atest$EXE" "$OUT/"
cp data/tocalls.yaml data/symbols-new.txt data/symbolsX.txt "$OUT/"
cp LICENSE "$OUT/LICENSE-direwolf.txt"
{ echo "Dire Wolf – https://github.com/wb2osz/direwolf (GPL-2.0)"; echo "Lähdekoodi / source: $DW_REPO/tree/$DW_REF";
  echo "Muutettu / modified: src/kissnet.c – KISS TCP kuuntelee vain 127.0.0.1 / listens on localhost only (tools/build_direwolf.sh)";
  echo "Muutettu / modified: src/audio_win.c – lähtölaite null ei avaa äänikorttia / output device null opens no sound card (tools/build_direwolf.sh)";
  echo "Muutettu / modified: src/direwolf.c – Windowsissa tuloste ilman puskurointia / unbuffered output on Windows (tools/build_direwolf.sh)";
  echo "Hamlib $HAMLIB_VER – https://github.com/Hamlib/Hamlib (LGPL-2.1)";
  [ "$OS" = "Darwin" ] && echo "PortAudio $PORTAUDIO_TAG – https://github.com/PortAudio/portaudio (MIT)" &&
    echo "hidapi $HIDAPI_TAG – https://github.com/libusb/hidapi (BSD)"; true; } > "$OUT/SOURCES.txt"
"$OUT/direwolf$EXE" -h 2>&1 | head -2 || true
case "$OS" in
  Darwin) lipo -info "$OUT/direwolf"; otool -L "$OUT/direwolf" ;;
  Windows) ldd "$OUT/direwolf.exe" | grep -vi "/c/windows" || true ;;
  *) ldd "$OUT/direwolf" || true ;;
esac
rm -rf "$WORK"
echo "== valmis: $OUT"
