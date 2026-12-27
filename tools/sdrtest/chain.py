"""Koko SDR-ketju ilman laitetta: simuloitu tikku → rtl_sdr → dump1090 ja simuloitu tikku → rtl_fm → Direwolf.

python tools/sdrtest/chain.py <kansio: build_sdr.sh … fake> <kansio: build_sdr.sh> <Direwolf-kansio>
Ajetaan jokaisella alustalla ennen julkaisua (.github/workflows/sdr.yml). Käyttää samoja komentorivejä kuin ohjelma.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE = ".exe" if sys.platform == "win32" else ""


def main(fake: Path, real: Path, dw: Path) -> int:
    tmp = Path(tempfile.mkdtemp())
    r = subprocess.run([str(real / f"rtl_test{EXE}"), "-d", "bmm-list"], capture_output=True, text=True, timeout=30)
    print("oikea rtl_test:", (r.stderr or r.stdout).strip())
    assert "No supported devices found" in r.stderr, r
    r = subprocess.run([str(real / f"airspyrx{EXE}"), "--list"], capture_output=True, text=True, timeout=30)
    print("oikea airspyrx:", r.stdout.strip())
    assert json.loads(r.stdout) == [], r
    iq, js = tmp / "adsb.iq", tmp / "json"
    js.mkdir()
    subprocess.run([sys.executable, str(HERE / "make_signals.py"), "adsb", str(iq), "3"], check=True)
    env = {**os.environ, "FAKE_SDR": str(tmp / "sdr.txt")}
    (tmp / "sdr.txt").write_text(f"stick Realtek|RTL2838UHIDIR|00000001\niq 1090000000 {iq}\n", "utf-8")
    a = subprocess.Popen([str(fake / f"rtl_sdr{EXE}"), "-d", "0", "-f", "1090000000", "-s", "2400000", "-g", "49.6", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    b = subprocess.Popen([str(real / f"dump1090{EXE}"), "--ifile", "-", "--iformat", "UC8", "--write-json", str(js), "--write-json-every", "2", "--quiet"],
                         stdin=a.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    a.stdout.close()
    planes = {}
    for _ in range(40):
        time.sleep(1)
        try:
            planes = {p["hex"]: p for p in json.loads((js / "aircraft.json").read_text("utf-8"))["aircraft"] if "lat" in p}
        except (OSError, ValueError):
            continue
        if len(planes) == 3:
            break
    a.kill()
    b.kill()
    print("lentokoneet:", {k: (v.get("flight"), v["lat"], v["lon"], v.get("alt_baro")) for k, v in planes.items()})
    if len(planes) != 3:
        print(b.stderr.read().decode("utf-8", "replace"))
        return 1

    msg, wav, raw = tmp / "m.txt", tmp / "t.wav", tmp / "aprs.raw"
    msg.write_bytes(b"OH2BEA-9>APDW18,WIDE1-1:!6010.00N/02456.00E>Testi\nOH0WX>APDW18:!6020.00N/02440.00E_090/005g010t040h80b10130\n")
    subprocess.run([str(dw / f"gen_packets{EXE}"), "-r", "48000", "-o", str(wav), str(msg)], check=True, cwd=str(dw), stdout=subprocess.DEVNULL)
    with wave.open(str(wav)) as w:
        raw.write_bytes(w.readframes(w.getnframes()) + b"\0" * 96000)
    (tmp / "sdr.txt").write_text(f"stick Realtek|RTL2838UHIDIR|00000001\nfm 144800000 {raw}\n", "utf-8")
    conf = tmp / "dw.conf"
    conf.write_text("ADEVICE stdin null\nARATE 24000\nACHANNELS 1\nCHANNEL 0\nMYCALL N0CALL\nMODEM 1200\nAGWPORT 0\nKISSPORT 0\n", "utf-8")
    a = subprocess.Popen([str(fake / f"rtl_fm{EXE}"), "-d", "0", "-f", "144800000", "-M", "fm", "-s", "24000", "-F", "9", "-E", "dc", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    out = open(tmp / "dw.out", "wb")
    b = subprocess.Popen([str(dw / f"direwolf{EXE}"), "-c", str(conf), "-t", "0"], stdin=a.stdout, stdout=out, stderr=subprocess.STDOUT, cwd=str(dw))
    a.stdout.close()
    text = ""
    for _ in range(40):
        time.sleep(1)
        text = (tmp / "dw.out").read_text("utf-8", "replace")
        if "OH2BEA-9>APDW18" in text and "OH0WX>APDW18" in text or b.poll() is not None:
            break
    a.kill()
    b.kill()
    ok = "OH2BEA-9>APDW18" in text and "OH0WX>APDW18" in text
    print("APRS:", "ok" if ok else text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*[Path(p).resolve() for p in sys.argv[1:4]]))
