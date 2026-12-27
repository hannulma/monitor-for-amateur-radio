#!/usr/bin/env bash
# Kääntää SDR-tikun ohjelmat asennuspaketin mukaan (Linux x86_64/arm64, macOS universal2, Windows x86_64):
#   rtl_test, rtl_fm, rtl_sdr  – osmocom/rtl-sdr (GPL-2.0-or-later): tikun tunnistus, FM-ääni ja raakanäytteet
#   dump1090                   – flightaware/dump1090 (GPL-2.0-or-later): lentokoneiden ADS-B-purku näytteistä
# Ne ovat erillisiä ohjelmia, jotka Monitor for Amateur Radio käynnistää (kuten Direwolfin). libusb (LGPL-2.1) ja
# librtlsdr käännetään staattisiksi, joten käyttäjän koneelle ei tarvitse asentaa kirjastoja.
#
# Käyttö: tools/build_sdr.sh <kohdekansio> [fake]
#   fake = tikun tilalle tools/sdrtest/fake_rtlsdr.c (simuloitu vastaanotin testejä varten; ei koskaan julkaisuun)
# Windows: rtl_*-ohjelmat UCRT64-kääntäjällä. dump1090 tarvitsee POSIX-rajapinnan, joten se käännetään MSYS-ympäristön
# omalla gcc:llä (paketti "gcc") ja sen viereen kopioidaan msys-2.0.dll.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "${1:-build/sdr}"
OUT="$(cd "${1:-build/sdr}" && pwd)"
FAKE="${2:-}"
LIBUSB_VER=1.0.29
LIBUSB_SHA=5977fc950f8d1395ccea9bd48c06b3f808fd3c2c961b44b0c2e6e29fc3a70a85
RTL_REPO=https://github.com/osmocom/rtl-sdr
RTL_REF=797f8143266d983c56d8f35d2d442527529dd8a5        # 2.0.3 (elokuu 2026)
D1090_REPO=https://github.com/flightaware/dump1090
D1090_REF=465e06330372ab0586a6a5063c66b60a8750f2b6      # lokakuu 2026
JOBS=$( (nproc || sysctl -n hw.ncpu) 2>/dev/null || echo 4)
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
PREFIX="$WORK/prefix"
OS="$(uname -s)"
case "$OS" in MINGW*|UCRT*|MSYS*|CLANG*) OS=Windows ;; esac
EXE=""; ARCHS=""; LINK=""; CC="${CC:-gcc}"
case "$OS" in
  Windows) EXE=".exe"; LINK="-static" ;;
  Darwin) export MACOSX_DEPLOYMENT_TARGET=11.0; ARCHS="-arch arm64 -arch x86_64"; CC=clang ;;
esac

sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
fetch() {      # fetch <repo> <commit> <kansio>
  mkdir "$3"; ( cd "$3"; git init -q; git remote add origin "$1"; git fetch -q --depth 1 origin "$2"; git checkout -q FETCH_HEAD )
}
must() { grep -q -- "$1" "$2" || { echo "muutos puuttuu: $2: $1"; exit 1; }; }

cd "$WORK"
if [ "$FAKE" != "fake" ]; then
  echo "== libusb $LIBUSB_VER (staattinen)"
  curl -fsSL -o libusb.tar.bz2 "https://github.com/libusb/libusb/releases/download/v$LIBUSB_VER/libusb-$LIBUSB_VER.tar.bz2"
  [ "$(sha256 libusb.tar.bz2)" = "$LIBUSB_SHA" ] || { echo "libusb: väärä tarkistussumma"; exit 1; }
  tar xjf libusb.tar.bz2
  ( cd "libusb-$LIBUSB_VER"
    # ilman udevia: laitteet luetaan sysfs:stä, eikä valmis ohjelma tarvitse libudevia
    CC="$CC" CFLAGS="-O2 $ARCHS" LDFLAGS="$ARCHS" ./configure --prefix="$PREFIX" --enable-static --disable-shared \
      $([ "$OS" = Darwin ] && echo --disable-dependency-tracking) $([ "$OS" = Linux ] && echo --disable-udev) >/dev/null
    make -j"$JOBS" -C libusb >/dev/null
    make -C libusb install >/dev/null )
fi

echo "== rtl-sdr $RTL_REF"
fetch "$RTL_REPO" "$RTL_REF" rtl
cd rtl/src
# Muutokset (GPL: merkitty SOURCES.txt:hen):
# 1) laitelistan tekstit alustetaan tyhjiksi – muuten tikku, jota ei voi avata (ajuri tai oikeudet), tulostaa roskaa
sed -i.orig 's/char vendor\[256\], product\[256\], serial\[256\];/char vendor[256] = "", product[256] = "", serial[256] = "";/' convenience/convenience.c
must 'vendor\[256\] = ""' convenience/convenience.c
sed -i.orig 's/^\t\trtlsdr_get_device_usb_strings(i, vendor, product, serial);$/\t\tvendor[0] = product[0] = serial[0] = 0; rtlsdr_get_device_usb_strings(i, vendor, product, serial);/' convenience/convenience.c
must 'vendor\[0\] = product\[0\]' convenience/convenience.c
# 2) rtl_fm lopettaa, kun tikku irrotetaan tai vastaanottava ohjelma sulkeutuu (alkuperäinen jää pyörimään ja varaa tikun)
sed -i.orig -e 's/^\tif (r != 0 \&\& !do_exit) {$/\tif (!do_exit) {/' \
  -e 's/^\t\tfwrite(s->result, 2, s->result_len, s->file);$/\t\tif (s->result_len > 0 \&\& (fwrite(s->result, 2, s->result_len, s->file) != (size_t)s->result_len || fflush(s->file))) do_exit = 1;/' rtl_fm.c
rm -f ./*.orig convenience/*.orig
must 'fflush(s->file))) do_exit = 1' rtl_fm.c
must '^.if (!do_exit) {' rtl_fm.c

DEFS="-DDETACH_KERNEL_DRIVER -Drtlsdr_STATIC -I../include -I."
LIBS="-lpthread -lm"
if [ "$FAKE" = "fake" ]; then
  LIBSRC="$HERE/sdrtest/fake_rtlsdr.c"
  mkdir -p "$WORK/fakeinc"; : > "$WORK/fakeinc/libusb.h"      # rtl_fm.c viittaa otsikkoon, muttei käytä siitä mitään
  DEFS="$DEFS -I$WORK/fakeinc"
else
  LIBSRC="librtlsdr.c tuner_e4k.c tuner_fc0012.c tuner_fc0013.c tuner_fc2580.c tuner_r82xx.c"
  DEFS="$DEFS -I$PREFIX/include/libusb-1.0"
  LIBS="$PREFIX/lib/libusb-1.0.a $LIBS"
  [ "$OS" = Darwin ] && LIBS="$LIBS -framework IOKit -framework CoreFoundation -framework Security -lobjc"
fi
[ "$OS" = Windows ] && LIBS="$LIBS -lole32 -lsetupapi"
for t in rtl_test rtl_fm rtl_sdr; do
  # shellcheck disable=SC2086
  $CC -std=gnu11 -O2 -w $ARCHS $DEFS -o "$OUT/$t$EXE" $t.c convenience/convenience.c $([ -f getopt/getopt.c ] && [ "$OS" = Windows ] && echo getopt/getopt.c) $LIBSRC $LINK $LIBS
done
cp ../COPYING "$OUT/LICENSE-rtl-sdr.txt"

echo "== dump1090 $D1090_REF"
cd "$WORK"
fetch "$D1090_REPO" "$D1090_REF" dump1090
cd dump1090
VER=$(sed -n '1s/.*(\([^)]*\)).*/\1/p' debian/changelog)
# Muutos (GPL: merkitty SOURCES.txt:hen): päätteen taulukkonäkymä (ncurses) jätetään pois, ohjelma lukee JSON-tiedostot
cat > interactive.c <<'C'
/* Monitor for Amateur Radio: build without the ncurses table view (tools/build_sdr.sh). GPL-2.0-or-later. */
#include "dump1090.h"
void interactiveInit() { }
void interactiveCleanup(void) { }
void interactiveNoConnection(void) { }
void interactiveShowData(void) { }
C
build1090() {   # build1090 <arkkitehtuuri> <uname> <kääntäjä> <liput>
  make clean >/dev/null 2>&1 || true
  make -j"$JOBS" dump1090 ARCH="$1" UNAME="$2" CC="$3" LDFLAGS="$4" CFLAGS="-O3 -w -D_GNU_SOURCE $4" PKGCONFIG=no RTLSDR=no BLADERF=no HACKRF=no LIMESDR=no SOAPYSDR=no \
    DUMP1090_CFLAGS="-std=gnu11 -fno-common" DUMP1090_VERSION="$VER" LIBS_CURSES= LIBS_USB= >/dev/null
}
case "$OS" in
  Darwin)
    build1090 arm64 Darwin clang "-arch arm64"; mv dump1090 d-arm64
    build1090 x86_64 Darwin clang "-arch x86_64"; mv dump1090 d-x86_64
    lipo -create d-arm64 d-x86_64 -output "$OUT/dump1090" ;;
  Windows)
    build1090 x86_64 Linux /usr/bin/gcc ""
    cp dump1090.exe "$OUT/"; cp /usr/bin/msys-2.0.dll "$OUT/" ;;
  *)
    build1090 "$(uname -m)" Linux "$CC" ""; cp dump1090 "$OUT/" ;;
esac
[ "$OS" = Windows ] || strip "$OUT/dump1090" "$OUT"/rtl_* 2>/dev/null || true
cp COPYING "$OUT/LICENSE-dump1090.txt"
{ echo "Separate programs started by Monitor for Amateur Radio / ohjelman käynnistämiä erillisiä ohjelmia"
  echo "rtl_test, rtl_fm, rtl_sdr – rtl-sdr (GPL-2.0-or-later): $RTL_REPO/tree/$RTL_REF"
  echo "  Modified / muutettu (tools/build_sdr.sh): convenience.c – empty strings for sticks that cannot be opened; rtl_fm.c – exits when the stick or the reader disappears"
  echo "libusb $LIBUSB_VER (LGPL-2.1-or-later), static: https://github.com/libusb/libusb/releases/tag/v$LIBUSB_VER"
  echo "dump1090 $VER (GPL-2.0-or-later): $D1090_REPO/tree/$D1090_REF"
  echo "  Modified / muutettu (tools/build_sdr.sh): interactive.c – no ncurses table view; SDR libraries left out, samples are read from standard input"
  [ "$OS" = Windows ] && echo "msys-2.0.dll – MSYS2/Cygwin runtime (LGPL-3.0-or-later with linking exception): https://github.com/msys2/msys2-runtime"
  echo "Build script / käännösskripti: https://github.com/hannulma/monitor-for-amateur-radio/blob/main/tools/build_sdr.sh"; } > "$OUT/SOURCES.txt"
case "$OS" in
  Darwin) for f in rtl_test rtl_fm rtl_sdr dump1090; do lipo -archs "$OUT/$f"; done; otool -L "$OUT/rtl_fm" "$OUT/dump1090" ;;
  Windows) ldd "$OUT/rtl_fm.exe" "$OUT/dump1090.exe" | grep -vi "/c/windows" || true ;;
  *) ldd "$OUT/rtl_fm" "$OUT/dump1090" || true ;;
esac
ls -la "$OUT"
echo "== valmis: $OUT"
