"""0.56.0b3: apua, kun tikku ei kuule lentokoneita, ja selkeä lähteen valinta."""
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bmmonitor import sdr

STATIC = Path(sdr.__file__).parent / "static"


def hub(path, use="adsb"):
    st = {"id": "a", "serial": "1", "vendor": "Realtek", "product": "RTL2838UHIDIR", "use": use, "gain": None, "ppm": 0, "bias": False}
    return sdr.SdrHub(SimpleNamespace(cfg={"sdr": {"sticks": [st]}, "adsb": {}, "services": {}}, dirty=False, adsb=None), path), st


def test_quiet_minutes(tmp_path):
    h, _ = hub(tmp_path)
    assert h.quiet() == 0                                   # ei ole vielä kuunneltu
    now = time.time()
    h.air.update(t0=now - 12 * 60 - 5)
    assert h.quiet() == 12
    h.air.update(heard=now - 7 * 60 - 5)
    assert h.quiet() == 7                                   # laskuri alkaa viimeisestä kuullusta koneesta
    h.air.update(n=2)
    assert h.quiet() == 0


def test_statistics_go_to_the_report(tmp_path):
    h, st = hub(tmp_path)
    assert h._air_report(st) == []
    h.air["t0"] = time.time() - 600
    h._air_stats(tmp_path)                                  # tilastoa ei vielä ole
    assert "no statistics" in h._air_report(st)[1]
    (tmp_path / "stats.json").write_text(json.dumps({"last1min": {"start": 100.0, "end": 160.0, "local": {
        "samples_processed": 144_000_000, "samples_dropped": 0, "accepted": [3, 1], "noise": -29.6}}}), "utf-8")
    h._air_stats(tmp_path)
    a, b = h._air_report(st)
    assert "listened 10 min, aircraft now 0" in a and b == "last minute: 2.4 MS/s, dropped 0, messages 4, noise -29.6 dBFS, signal -"
    assert h._air_report({**st, "use": "ais"}) == []


def test_receiver_address_is_required(tmp_path):
    from bmmonitor.app import Monitor
    mon = Monitor(tmp_path / "config.json")
    mon.cfg["adsb"].update(source="sdr", url="")
    for src in ("local", "radarcape"):
        with pytest.raises(ValueError):
            mon.update_config({"adsb": {"source": src, "url": ""}})
        assert mon.cfg["adsb"]["source"] == "sdr"           # toimiva lähde jää voimaan
    mon.update_config({"adsb": {"source": "local", "url": "http://192.168.1.20:8080/data/aircraft.json"}})
    assert mon.cfg["adsb"]["source"] == "local"
    mon.update_config({"adsb": {"km": 100}})


def test_guidance_in_the_page():
    html, m, s = ((STATIC / p).read_text("utf-8") for p in ("index.html", "js/10-kartat.js", "js/21-sdr.js"))
    assert "Toinen vastaanotin lähiverkossa (dump1090, readsb, tar1090)" in html and "adsbUseSdr" in m
    assert s.count("sdrQuiet(r)") == 2 and "r.quiet >= 5" in s
    assert "sdrLowGain" in s and 'r.family !== "airspy"' in s   # Airspyn vahvistus on eri asteikolla
