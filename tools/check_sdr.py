"""Tarkistaa, että jokainen mukana tuleva SDR-ohjelma käynnistyy tällä alustalla: python tools/check_sdr.py build/sdr

Ohjelmat käynnistetään samalla tavalla kuin sovelluksessa (Pythonista, työkansiona ohjelman kansio). Windowsissa sitä ei voi tehdä
MSYS-komentotulkista, koska osalla ohjelmista on mukana oma msys-2.0.dll. Ajetaan julkaisussa ja alustatesteissä."""
import subprocess
import sys
from pathlib import Path

EXE = ".exe" if sys.platform == "win32" else ""
CHECKS = (("rtl_test", ["-d", "bmm-list"], "No supported devices found"), ("rtl_fm", ["-h"], "rtl_fm, "), ("rtl_sdr", ["-h"], "rtl_sdr, "),
          ("dump1090", ["--help"], "dump1090 ModeS Receiver"), ("dumpvdl2", ["--version"], "dumpvdl2 2."), ("acarsdec", ["-V"], "Acarsdec 4."), ("AIS-catcher", ["-h"], "AIS-catcher (build"),
          ("airspyrx", ["--list"], "["), ("hfdec", ["--list"], "["))


def main(d: Path) -> int:
    bad = 0
    for name, args, want in CHECKS:
        exe = d / (name + EXE)
        try:
            r = subprocess.run([str(exe), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, cwd=str(d))
            text, code = r.stdout.decode("utf-8", "replace"), r.returncode
        except (OSError, subprocess.SubprocessError) as e:
            text, code = str(e), None
        ok = want in text
        bad += not ok
        print(f"{'ok ' if ok else 'VIRHE'} {name}" + ("" if ok else f" (koodi {code}): {text[:800]!r}"), flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
