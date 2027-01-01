"""0.58.0b4: tikku kuulee myös HF-kuuntelun jälkeen, ja tikun testi huomaa mykän tikun."""
import random
import re
import sys
from pathlib import Path

import pytest

from bmmonitor import sdr

ROOT = Path(__file__).resolve().parents[1]
posix = pytest.mark.skipif(sys.platform == "win32", reason="simuloitu ohjelma on Python-skripti")


def samples(i: float, q: float, n: int = 40_000) -> bytes:
    r = random.Random(1)
    return bytes(min(255, max(0, round(127.5 + r.gauss(0, s)))) for _ in range(n) for s in (i, q))


def test_levels_tell_a_dead_branch():
    good, half, none = (sdr.iq_levels(x) for x in (samples(12, 11), samples(12, 0), b"\x80" * 80_000))
    assert 11 < good[0] < 13 and 10 < good[1] < 12 and not sdr.dead(*good)
    assert half[1] == 0 and sdr.dead(*half) and none == (0, 0) and sdr.dead(*none)
    assert not sdr.dead(*sdr.iq_levels(samples(0.6, 0.6))) and not sdr.dead(0.3, 0.1)          # hiljainen mutta ehjä tikku: ei väärää hälytystä
    assert sdr.iq_levels(b"") == (0, 0)


@posix
@pytest.mark.parametrize("out,want", [("bytes(range(100, 150)) * 20000", True), ("bytes([90, 128, 160, 128]) * 200000", False), ("b'x' * 100", None)])
def test_stick_test_reads_samples(tmp_path, monkeypatch, out, want):
    exe = tmp_path / "rtl_sdr"
    exe.write_text(f"#!{sys.executable}\nimport sys\nopen({str(tmp_path / 'args')!r}, 'w').write(' '.join(sys.argv[1:]))\ntry:\n    sys.stdout.buffer.write({out}); sys.stdout.buffer.flush()\nexcept BrokenPipeError:\n    pass\n")
    exe.chmod(0o755)
    monkeypatch.setattr(sdr, "find_tool", lambda n: str(exe) if n == "rtl_sdr" else "")
    lv = sdr.run_levels(1)
    assert (lv is None) if want is None else (sdr.dead(*lv) is not want)
    assert (tmp_path / "args").read_text().startswith("-d 1 -f 162000000 ") and (tmp_path / "args").read_text().endswith(" -")
    monkeypatch.setattr(sdr, "find_tool", lambda n: "")
    assert sdr.run_levels(0) is None


def test_driver_turns_both_inputs_on():
    """Suora näytteenotto sammuttaa toisen AD-muuntimen, eikä librtlsdr 2.0.3 kytke sitä takaisin kuin R820T:llä ja R828D:llä."""
    patch, build = ((ROOT / "tools" / f).read_text("utf-8") for f in ("rtl_sdr.patch", "build_sdr.sh"))
    lib = patch[patch.index("--- librtlsdr.c"):]
    added = [x for x in lib.splitlines() if x.startswith("+") and "0, 0x08, 0xcd, 1" in x]
    assert len(added) == 2 and "case RTLSDR_TUNER_UNKNOWN" not in lib and "default:" in lib and "if (dev->direct_sampling)" in lib
    assert "sdrtest/regs.c" in build and "librtlsdr.c: muutos puuttuu" in build and "librtlsdr.c – both ADC inputs on" in build
    regs = (ROOT / "tools" / "sdrtest" / "regs.c").read_text("utf-8")
    assert all(f'"{t}"' in regs for t in ("E4000", "FC0012", "FC0013", "FC2580", "R820T", "R828D"))


def test_report_and_translations():
    src = (ROOT / "bmmonitor" / "sdr.py").read_text("utf-8")
    assert 'f"samples at {AIS_HZ // 1_000_000} MHz: I ' in src
    fi, en = "Tikku lähettää näytteitä, mutta ei kuule mitään. Irrota tikku ja kytke se takaisin.", "The dongle sends samples but hears nothing. Unplug the dongle and plug it back in."
    assert f'"{fi}": "{en}"' in (ROOT / "bmmonitor" / "i18n.py").read_text("utf-8")
    for lang in ("de", "es", "fr", "it", "sv", "nb", "da", "is"):
        assert re.search(re.escape(f'"{en}": "') + r"[^\"]{40,}", (ROOT / "bmmonitor" / f"i18n_{lang}.py").read_text("utf-8")), lang
