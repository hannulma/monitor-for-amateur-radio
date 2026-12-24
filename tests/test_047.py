"""0.47: ohjattu käyttöönotto käyttötavan mukaan."""
import re
from pathlib import Path

import pytest


def test_use_profiles_config(tmp_path):
    from bmmonitor.app import Monitor, USE_PROFILES
    mon = Monitor(tmp_path / "c.json", demo=True)
    assert mon.cfg["use_profiles"] == []
    mon.update_config({"use_profiles": ["car", "dmr"]})
    assert mon.cfg["use_profiles"] == ["dmr", "car"]                  # järjestys vakio
    with pytest.raises(ValueError):
        mon.update_config({"use_profiles": ["kaikki"]})
    with pytest.raises(ValueError):
        mon.update_config({"use_profiles": "dmr"})
    mon.update_config({"use_profiles": []})
    assert mon.cfg["use_profiles"] == []
    # käyttöliittymän valinnat ja välilehtikartta vastaavat palvelinta
    root = Path(__file__).resolve().parent.parent / "bmmonitor" / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    js = (root / "js" / "12-ohjeet-ja-tarkistus.js").read_text(encoding="utf-8")
    assert set(re.findall(r'data-use="([a-z]+)"', html)) == set(USE_PROFILES)
    m = re.search(r"const OB_USE = \{(.*?)\};", js, re.S).group(1)
    assert set(re.findall(r"(\w+): \[", m)) == set(USE_PROFILES)
    from bmmonitor.app import HIDEABLE_TABS
    assert set(re.findall(r'"([a-z]+)"', m)) <= set(HIDEABLE_TABS)
    assert len(re.findall(r'class="obstep" data-ob="(\d)"', html)) == 6
