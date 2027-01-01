#!/usr/bin/env bash
# Kääntää SDR-tikun ohjelmat asennuspaketin mukaan (Linux x86_64/arm64, macOS universal2, Windows x86_64):
#   rtl_test, rtl_fm, rtl_sdr  – osmocom/rtl-sdr (GPL-2.0-or-later): tikun tunnistus, FM-ääni ja raakanäytteet
#   dump1090                   – flightaware/dump1090 (GPL-2.0-or-later): lentokoneiden ADS-B-purku näytteistä
#   dumpvdl2                   – szpajder/dumpvdl2 (GPL-3.0-or-later) ja libacars (MIT): lentokoneiden viestit (VDL2)
#   acarsdec                   – f00b4r0/acarsdec (GPL-2.0-only), libacars (MIT) ja cJSON (MIT): lentokoneiden viestit (perinteinen ACARS)
#   AIS-catcher                – jvde-github/AIS-catcher (GPL-3.0-only): laivojen AIS-viestien purku näytteistä, molemmat kanavat
#   airspyrx                   – oma apuohjelma tools/airspyrx (MIT): Airspy R2:n ja Minin näytteet, mukana libairspy (BSD ja MIT)
#   hfdec                      – oma apuohjelma tools/hfdec (MIT): HF-puhe ja FT8/FT4, mukana ft8_lib (MIT) ja miniaudio (public domain)
# Ne ovat erillisiä ohjelmia, jotka Monitor for Amateur Radio käynnistää (kuten Direwolfin). libusb (LGPL-2.1) ja
# librtlsdr käännetään staattisiksi, joten käyttäjän koneelle ei tarvitse asentaa kirjastoja.
#
# Käyttö: tools/build_sdr.sh <kohdekansio> [fake]
#   fake = laitteiden tilalle tools/sdrtest/fake_rtlsdr.c ja fake_airspy.c (simuloidut vastaanottimet testejä varten; ei koskaan julkaisuun).
#          Purkuohjelmat kopioidaan kansiosta build/sdr, jos ne on jo käännetty.
# Windows: rtl_*-ohjelmat UCRT64-kääntäjällä. dump1090, dumpvdl2 ja acarsdec tarvitsevat POSIX-rajapinnan, joten ne käännetään MSYS-
# ympäristön omilla työkaluilla (paketit "gcc" ja "cmake") ja niiden viereen kopioidaan msys-2.0.dll.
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
ACARS_REPO=https://github.com/szpajder/libacars
ACARS_REF=88402846bd0521627503e13c7c69e513f37979a0      # 2.2.3 (marraskuu 2026)
ZLIB_REPO=https://github.com/madler/zlib
ZLIB_REF=da607da739fa6047df13e66a2af6b8bec7c2a498       # 1.3.2 (zlib-lisenssi)
VDL2_REPO=https://github.com/szpajder/dumpvdl2
VDL2_REF=686e87f2294ef6275855ba7364bd4bb9a0f8f56a      # 2.7.0 (elokuu 2026)
ADEC_REPO=https://github.com/f00b4r0/acarsdec
ADEC_REF=4f0e5541240f930bc3b5d206e8a4033391120a5d       # 4.7 (marraskuu 2026)
CJSON_REPO=https://github.com/DaveGamble/cJSON
CJSON_REF=c859b25da02955fef659d658b8f324b5cde87be3      # 1.7.19
FT8_REPO=https://github.com/kgoba/ft8_lib
FT8_REF=9fec6ca39886edbf96f4f5e71edc76da5074e871        # MIT
MA_REPO=https://github.com/mackron/miniaudio
MA_REF=877ea4a7c2601c7b0f2a44e83dfac42e6470fea6         # 0.11.26, public domain tai MIT-0
AIRSPY_REPO=https://github.com/airspy/airspyone_host
AIRSPY_REF=fc61ab6be57ed61f0e2bdd9c6dfae74cacef57d0     # libairspy 1.0.12 (heinäkuu 2026)
AIS_REPO=https://github.com/jvde-github/AIS-catcher
AIS_REF=a3cb3bf8f30b462dff58c9b874dd9d932b45406a        # v0.71 (marraskuu 2026)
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
# 3) rtl_sdr: suora näytteenotto myös I-haarasta (-I) ja syöttöjännite antenniin (-T), joka kytketään pois lopetettaessa
# 4) librtlsdr: kumpikin AD-muunnin päälle avattaessa ja suoran näytteenoton jälkeen. Muuten FC0013-, FC0012-, E4000- ja FC2580-tikku ei kuule HF:n
#    jälkeen mitään, ennen kuin se irrotetaan (sdrtest/regs.c)
# 5) laitelistaan USB-portti (rtlsdr_get_device_port): monessa tikussa on sama sarjanumero 00000001
git apply -p0 --ignore-whitespace "$HERE/rtl_sdr.patch"
must "SDIT" rtl_sdr.c
must "USB port %s" convenience/convenience.c
[ "$(grep -c '0, 0x08, 0xcd, 1)' librtlsdr.c)" = 3 ] || { echo "librtlsdr.c: muutos puuttuu"; exit 1; }

DEFS="-DDETACH_KERNEL_DRIVER -Drtlsdr_STATIC -I../include -I."
LIBS="-lpthread -lm"
if [ "$FAKE" = "fake" ]; then
  if [ "$OS" != Windows ]; then                # oikea ajuri simuloitua piiriä vasten: HF-kuuntelusta ei saa jäädä mitään
    $CC -std=gnu11 -w -I"$HERE/sdrtest/regs" $DEFS -o "$WORK/regs" "$HERE/sdrtest/regs.c" librtlsdr.c tuner_*.c $LIBS
    "$WORK/regs" 2>/dev/null
  fi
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

echo "== airspyrx ja libairspy $AIRSPY_REF"
cd "$WORK"
fetch "$AIRSPY_REPO" "$AIRSPY_REF" airspy
AL=airspy/libairspy/src
ALIBS="-lpthread -lm"
if [ "$FAKE" = "fake" ]; then
  ASRC="$HERE/sdrtest/fake_airspy.c"
else
  ASRC="$HERE/airspyrx/usblist.c $AL/airspy.c $AL/iqconverter_float.c $AL/iqconverter_int16.c"
  ALIBS="$LIBS"
fi
# shellcheck disable=SC2086
$CC -std=gnu11 -O3 -w $ARCHS -DSTATIC_AIRSPY -I$AL -I"$HERE/airspyrx" -I"$HERE/sdrtest" -I"$PREFIX/include/libusb-1.0" -I"$PREFIX/include" -o "$OUT/airspyrx$EXE" "$HERE/airspyrx/airspyrx.c" $ASRC $LINK $ALIBS
{ echo "airspyrx: Monitor for Amateur Radio (MIT), tools/airspyrx"; echo; echo "== libairspy"; cat airspy/libairspy/LICENSE.md; } > "$OUT/LICENSE-airspyrx.txt"
if [ "$FAKE" = "fake" ]; then
  for f in dump1090 dumpvdl2 acarsdec hfdec AIS-catcher; do [ -f "$HERE/../build/sdr/$f$EXE" ] && cp "$HERE/../build/sdr/$f$EXE" "$OUT/"; done
  [ "$OS" = Windows ] && cp /usr/bin/msys-2.0.dll "$OUT/"
  echo "== valmis (simuloitu tikku): $OUT"; exit 0
fi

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
cp COPYING "$OUT/LICENSE-dump1090.txt"

echo "== libacars $ACARS_REF ja dumpvdl2 $VDL2_REF"
cd "$WORK"
fetch "$ACARS_REPO" "$ACARS_REF" libacars
fetch "$ZLIB_REPO" "$ZLIB_REF" zlib
fetch "$VDL2_REPO" "$VDL2_REF" dumpvdl2
echo "== acarsdec $ADEC_REF"
fetch "$ADEC_REPO" "$ADEC_REF" acarsdec
fetch "$CJSON_REPO" "$CJSON_REF" cjson
# tiedoston nimi "-" = vakiosyöte. Windowsissa putkea ei voi avata uudelleen nimellä /dev/stdin.
sed -i.orig 's/^\tiqfp = fopen(fname, "r");$/\tiqfp = strcmp(fname, "-") ? fopen(fname, "rb") : stdin;/' acarsdec/iqfile.c && rm -f acarsdec/iqfile.c.orig
must '"rb") : stdin;' acarsdec/iqfile.c
CM=(-DCMAKE_BUILD_TYPE=Release -DCMAKE_POLICY_VERSION_MINIMUM=3.6 -G "Unix Makefiles")
[ "$OS" = Darwin ] && CM+=(-DCMAKE_OSX_ARCHITECTURES="arm64;x86_64" -DCMAKE_OSX_DEPLOYMENT_TARGET=11.0)
# dumpvdl2 käyttää GLibistä vain jonoja ja tavutaulukkoa: ne ovat kansiossa tools/glib-shim, joten GLibiä ei tarvita käyttäjän koneella
mkdir -p "$WORK/pc" "$WORK/acars/lib"
quiet() { "$@" >"$WORK/log" 2>&1 || { grep -E "error|undefined|Error" "$WORK/log" | head -60; tail -20 "$WORK/log"; return 1; }; }
( # MSYS: C11-tila piilottaa muuten mm. funktion strsep, eikä alloca tule stdlib.h:sta
  [ "$OS" = Windows ] && { export PATH=/usr/bin CC=/usr/bin/gcc; CM+=("-DCMAKE_C_FLAGS=-D_GNU_SOURCE -include alloca.h"); }
  # zlib: libacars avaa pakatut MIAM-viestit ja kokoaa useaan osaan jaetut tiedostot. Vain purkupuoli, staattisena ja omalla nimellä,
  # jottei linkitys osu järjestelmän omaan kirjastoon. XML:n muotoilu ja OHMAn JSON jätetään pois: ne tehdään selaimessa.
  for f in adler32 crc32 inffast inflate inftrees zutil; do ${CC:-gcc} -std=gnu11 -O2 -w $ARCHS -Izlib -c "zlib/$f.c" -o "acars/lib/$f.o"; done
  if [ "$OS" = Darwin ]; then libtool -static -o acars/lib/libbmmz.a acars/lib/*.o; else ar rcs acars/lib/libbmmz.a acars/lib/*.o; fi
  quiet cmake -S libacars -B acars-build "${CM[@]}" -DZLIB=ON -DZLIB_LIBRARY="$WORK/acars/lib/libbmmz.a" -DZLIB_INCLUDE_DIR="$WORK/zlib" -DLIBXML2=OFF -DJANSSON=OFF
  grep -rq "define WITH_ZLIB" acars-build || { echo "libacars: zlib ei tullut mukaan"; exit 1; }
  quiet cmake --build acars-build -j"$JOBS" --target acars_static -- -k
  cp "$(find acars-build -name 'libacars-2.a' | head -1)" acars/lib/
  mkdir -p acars/include/libacars/asn1; cp libacars/libacars/*.h acars/include/libacars/; cp libacars/libacars/asn1/*.h acars/include/libacars/asn1/; find acars-build -name version.h -exec cp {} acars/include/libacars/ \;
  printf 'Name: glib-2.0\nDescription: shim\nVersion: 2.80.0\nCflags: -I%s\nLibs: -lpthread\n' "$HERE/glib-shim" > pc/glib-2.0.pc
  printf 'Name: libacars\nDescription: static\nVersion: 2.2.3\nCflags: -I%s\nLibs: -L%s -lacars-2 -lbmmz -lm\n' "$WORK/acars/include" "$WORK/acars/lib" > pc/libacars-2.pc
  PKG_CONFIG_PATH="$WORK/pc" PKG_CONFIG_LIBDIR="$WORK/pc" quiet cmake -S dumpvdl2 -B vdl2-build "${CM[@]}" -DRTLSDR=OFF -DMIRISDR=OFF -DSDRPLAY=OFF \
    -DSDRPLAY3=OFF -DSOAPYSDR=OFF -DETSY_STATSD=OFF -DSQLITE=OFF -DZMQ=OFF -DRAW_BINARY_FORMAT=OFF
  quiet cmake --build vdl2-build -j"$JOBS" -- -k
  # acarsdec: laitekirjastot, äänikortti, äänitiedostot ja MQTT jätetään pois; näytteet luetaan vakiosyötteestä
  ${CC:-gcc} -std=gnu11 -O2 -w $ARCHS -Icjson -c cjson/cJSON.c -o cjson/cJSON.o
  if [ "$OS" = Darwin ]; then libtool -static -o acars/lib/libbmmcjson.a cjson/cJSON.o; else ar rcs acars/lib/libbmmcjson.a cjson/cJSON.o; fi
  printf 'Name: libcjson\nDescription: static\nVersion: 1.7.19\nCflags: -I%s\nLibs: -L%s -lbmmcjson -lm\n' "$WORK/cjson" "$WORK/acars/lib" > pc/libcjson.pc
  PKG_CONFIG_PATH="$WORK/pc" PKG_CONFIG_LIBDIR="$WORK/pc" quiet cmake -S acarsdec -B adec-build "${CM[@]}" -DALSA=OFF -DSNDFILE=OFF -DRTLSDR=OFF -DAIRSPY=OFF -DSOAPYSDR=OFF -DSDRPLAY=OFF -DMQTT=OFF
  quiet cmake --build adec-build -j"$JOBS" -- -k )
cp "vdl2-build/src/dumpvdl2$EXE" "adec-build/acarsdec$EXE" "$OUT/"
for d in HAVE_CJSON HAVE_LIBACARS; do grep -rq "D$d" adec-build/CMakeFiles/acarsdec.dir/flags.make || { echo "acarsdec: $d puuttuu"; exit 1; }; done
cp acarsdec/LICENSE.md "$OUT/LICENSE-acarsdec.txt"; cp cjson/LICENSE "$OUT/LICENSE-cJSON.txt"
cp dumpvdl2/LICENSE "$OUT/LICENSE-dumpvdl2.txt"; cp libacars/LICENSE.md "$OUT/LICENSE-libacars.txt"; cp zlib/LICENSE "$OUT/LICENSE-zlib.txt"
echo "== AIS-catcher $AIS_REF"
fetch "$AIS_REPO" "$AIS_REF" aiscatcher
( # Vain purku vakiosyötteestä: laiteajurit, verkkosivu, rajapinnat, tietokannat ja salaus jätetään pois. Mitään ei lähetetä verkkoon.
  AC=(); for o in SOAPYSDR RTLSDR AIRSPY SDRPLAY AIRSPYHF HACKRF HYDRASDR SOXR ZLIB SAMPLERATE ZMQ PSQL SQLITE OPENSSL NMEA2000 WEBVIEWER API DELIVERY; do AC+=("-D$o=OFF"); done
  [ "$OS" = Darwin ] || AC+=("-DCMAKE_EXE_LINKER_FLAGS=-static-libstdc++ -static-libgcc")
  # MSYS: POSIX-rajapinta kuten dumpvdl2:lla; C++11-tila piilottaa muuten osan C-kirjaston funktioista, ja
  # SO_REUSEPORT puuttuu (sitä käyttää vain TCP-palvelin, jota ohjelma ei käynnistä)
  [ "$OS" = Windows ] && export PATH=/usr/bin CC=/usr/bin/gcc CXX="/usr/bin/g++ -D_GNU_SOURCE -DSO_REUSEPORT=SO_REUSEADDR"
  quiet cmake -S aiscatcher -B ais-build "${CM[@]}" "${AC[@]}"
  quiet cmake --build ais-build -j"$JOBS" -- -k )
cp "ais-build/AIS-catcher$EXE" "$OUT/"
cp aiscatcher/LICENSE "$OUT/LICENSE-AIS-catcher.txt"
echo "== hfdec, ft8_lib $FT8_REF ja miniaudio $MA_REF"
fetch "$FT8_REPO" "$FT8_REF" ft8_lib
fetch "$MA_REPO" "$MA_REF" miniaudio
HFL="-lpthread -lm"; HFD="-DHAVE_STPCPY"
case "$OS" in
  Linux) HFL="$HFL -ldl" ;;
  Darwin) HFL="$HFL -framework CoreFoundation -framework CoreAudio -framework AudioToolbox"; HFD="$HFD -DMA_NO_RUNTIME_LINKING" ;;
  Windows) HFL="$HFL -lole32 -lshell32"; HFD="-include $HERE/hfdec/compat.h" ;;
esac
# shellcheck disable=SC2086
$CC -std=gnu11 -O3 -w $ARCHS $HFD -Ift8_lib -Iminiaudio -o "$OUT/hfdec$EXE" "$HERE/hfdec/hfdec.c" ft8_lib/ft8/*.c ft8_lib/common/monitor.c ft8_lib/fft/*.c $LINK $HFL
{ echo "hfdec: Monitor for Amateur Radio (MIT), tools/hfdec/hfdec.c"; echo; echo "== ft8_lib"; cat ft8_lib/LICENSE; echo; echo "== KISS FFT (ft8_lib/fft)"; sed -n '1,/\*\//p' ft8_lib/fft/kiss_fft.c
  echo; echo "== miniaudio"; cat miniaudio/LICENSE; } > "$OUT/LICENSE-hfdec.txt"

[ "$OS" = Windows ] && strip "$OUT/hfdec.exe" "$OUT/airspyrx.exe"
[ "$OS" = Windows ] && /usr/bin/strip "$OUT/dump1090.exe" "$OUT/dumpvdl2.exe" "$OUT/acarsdec.exe" "$OUT/AIS-catcher.exe" || strip "$OUT/dump1090" "$OUT/dumpvdl2" "$OUT/acarsdec" "$OUT/AIS-catcher" "$OUT/hfdec" "$OUT/airspyrx" "$OUT"/rtl_* 2>/dev/null || true
{ echo "Separate programs started by Monitor for Amateur Radio / ohjelman käynnistämiä erillisiä ohjelmia"
  echo "rtl_test, rtl_fm, rtl_sdr – rtl-sdr (GPL-2.0-or-later): $RTL_REPO/tree/$RTL_REF"
  echo "  Modified / muutettu (tools/build_sdr.sh): convenience.c – empty strings for sticks that cannot be opened; rtl_fm.c – exits when the stick or the reader disappears; rtl_sdr.c – options -I (direct sampling, I branch) and -T (bias-T); librtlsdr.c and convenience.c – both ADC inputs on after direct sampling, USB port in the device list; tools/rtl_sdr.patch"
  echo "libusb $LIBUSB_VER (LGPL-2.1-or-later), static: https://github.com/libusb/libusb/releases/tag/v$LIBUSB_VER"
  echo "airspyrx (MIT), Monitor for Amateur Radio: tools/airspyrx; libairspy (BSD-3-Clause and MIT), static: $AIRSPY_REPO/tree/$AIRSPY_REF"
  echo "dump1090 $VER (GPL-2.0-or-later): $D1090_REPO/tree/$D1090_REF"
  echo "  Modified / muutettu (tools/build_sdr.sh): interactive.c – no ncurses table view; SDR libraries left out, samples are read from standard input"
  echo "dumpvdl2 2.7.0 (GPL-3.0-or-later), unmodified / muuttamaton: $VDL2_REPO/tree/$VDL2_REF"
  echo "  Built with / käännetty: tools/glib-shim (MIT) in place of GLib / GLibin sijasta; libacars 2.2.3 (MIT), static: $ACARS_REPO/tree/$ACARS_REF; zlib 1.3.2 (zlib license), static, decompression only: $ZLIB_REPO/tree/$ZLIB_REF"
  echo "acarsdec 4.7 (GPL-2.0-only): $ADEC_REPO/tree/$ADEC_REF"
  echo "  Modified / muutettu (tools/build_sdr.sh): iqfile.c – file name - reads samples from standard input"
  echo "  Built without / jätetty pois: device drivers, sound input and MQTT. cJSON 1.7.19 (MIT), static: $CJSON_REPO/tree/$CJSON_REF"
  echo "AIS-catcher 0.71 (GPL-3.0-only), unmodified / muuttamaton: $AIS_REPO/tree/$AIS_REF"
  echo "  Built without / jätetty pois: device drivers, web viewer, APIs, databases and TLS; samples are read from standard input"
  echo "hfdec (MIT), Monitor for Amateur Radio: tools/hfdec/hfdec.c; ft8_lib (MIT): $FT8_REPO/tree/$FT8_REF; miniaudio (public domain / MIT-0): $MA_REPO/tree/$MA_REF"
  [ "$OS" = Windows ] && echo "msys-2.0.dll – MSYS2/Cygwin runtime (LGPL-3.0-or-later with linking exception): https://github.com/msys2/msys2-runtime"
  echo "Build script / käännösskripti: https://github.com/hannulma/monitor-for-amateur-radio/blob/main/tools/build_sdr.sh"; } > "$OUT/SOURCES.txt"
case "$OS" in
  Darwin) for f in rtl_test rtl_fm rtl_sdr airspyrx dump1090 dumpvdl2 acarsdec AIS-catcher hfdec; do lipo -archs "$OUT/$f"; done; otool -L "$OUT/rtl_fm" "$OUT/airspyrx" "$OUT/dump1090" "$OUT/dumpvdl2" "$OUT/acarsdec" "$OUT/AIS-catcher" "$OUT/hfdec" ;;
  Windows) ldd "$OUT/rtl_fm.exe" "$OUT/airspyrx.exe" "$OUT/dump1090.exe" "$OUT/dumpvdl2.exe" "$OUT/acarsdec.exe" "$OUT/AIS-catcher.exe" "$OUT/hfdec.exe" | grep -vi "/c/windows" || true ;;
  *) ldd "$OUT/rtl_fm" "$OUT/airspyrx" "$OUT/dump1090" "$OUT/dumpvdl2" "$OUT/acarsdec" "$OUT/AIS-catcher" "$OUT/hfdec" || true ;;
esac
ls -la "$OUT"
echo "== valmis: $OUT"
