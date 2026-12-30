"""Lennonjohdon tekstiviestit (CPDLC, ATN B1) dumpvdl2:n JSON-tulosteesta.

dumpvdl2 purkaa viestin osiin: {"cpdlc": {"atc_uplink_message": {"header": …, "msg_data": {"msg_elements": [{"msg_element":
{"choice_label": "CLIMB TO [level]", "choice": "uM20Level", "data": {…}}}]}}}}. messages() tekee siitä luettavan tekstin
("CLIMB TO FL350") ja säilyttää mallilauseen ja arvot erikseen, jotta käyttöliittymä voi kääntää yleisimmät lauseet."""
from __future__ import annotations

import re

ACK = "LOGICAL ACKNOWLEDGEMENT"          # pelkkä koneiden välinen kuittaus, ei ohjaajan viesti
UNITS = {"nm": "NM", "deg": "°", "min": "min"}


def _num(v) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def value(v, key: str = "") -> str:
    """Yksi arvo luettavaksi: lentopinta, korkeus, taajuus, reittipiste, kellonaika, paikka tai luettelo."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        return f"FL{v:03d}" if key == "flight_level" and isinstance(v, int) else _num(v)
    if isinstance(v, str):
        return v.strip().replace("_", " ")
    if isinstance(v, list):
        return " ".join(x for x in (value(i) for i in v) if x)
    if not isinstance(v, dict):
        return ""
    if "val" in v and "unit" in v:
        unit = str(v["unit"]).strip()
        n = f"{v['val']:.3f}" if unit == "MHz" and isinstance(v["val"], (int, float)) else _num(v["val"])
        return n + ("°" if unit == "deg" else " " + UNITS.get(unit, unit))
    if "hour" in v and "min" in v:
        return f"{int(v['hour']):02d}:{int(v['min']):02d}" + (f":{int(v['sec']):02d}" if "sec" in v else "") + "Z"
    if "deg" in v and "dir" in v:
        return _num(v["deg"]) + "°" + (_num(v["min"]) + "'" if v.get("min") else "") + str(v["dir"])[:1].upper()
    if "facility_designation" in v:          # lennonjohtoyksikkö: nimi, jos se on annettu
        return " ".join(x for x in (value(v.get("facility_name")) or value(v["facility_designation"]), value(v.get("facility_function")).upper()) if x)
    if "choice" in v:
        return value(v.get("data"), key)
    return " ".join(x for x in (value(x, k) for k, x in v.items()) if x)


def _values(data, n: int) -> list[str]:
    """Mallilauseen n paikan arvot. Kun määrä ei täsmää, kaikki yhtenä arvona."""
    d = data
    while isinstance(d, dict) and len(d) == 1 and "choice" not in d:
        inner = next(iter(d.values()))
        if n < 2 or not isinstance(inner, (dict, list)):
            break
        d = inner
    if n > 1:
        parts = [value(x, k) for k, x in d.items()] if isinstance(d, dict) else [value(x) for x in d] if isinstance(d, list) else []
        if len(parts) == n and all(parts):
            return parts
    one = value(data)
    return [one] if one else []


def element(e: dict) -> dict:
    """{"l": mallilause, "v": arvot, "t": valmis teksti}"""
    label = str(e.get("choice_label") or e.get("choice") or "").strip()
    slots = re.findall(r"\[[^\]]+\]", label)
    vals = _values(e.get("data"), len(slots))
    text = label
    if len(vals) == len(slots):
        for s, v in zip(slots, vals):
            text = text.replace(s, v, 1)
    elif label == "FREE TEXT":
        text = " ".join(vals)
    else:
        text = " ".join([re.sub(r"\s*\(?\[[^\]]+\]\)?", "", label), *vals]).strip()
        vals = []
    return {"l": label, "v": vals, "t": re.sub(r"\s+", " ", text)[:600]}


def message(cpdlc: dict) -> dict | None:
    """dumpvdl2:n "cpdlc"-osa → {"up", "id", "ref", "parts", "text", "ack"} tai None (esim. yhteyden avaus)."""
    if not isinstance(cpdlc, dict):
        return None
    for key, up in (("atc_uplink_message", True), ("atc_downlink_message", False)):
        m = cpdlc.get(key)
        if not isinstance(m, dict):
            continue
        rows = ((m.get("msg_data") or {}).get("msg_elements")) or []
        parts = [element(r["msg_element"]) for r in rows if isinstance(r, dict) and isinstance(r.get("msg_element"), dict)][:5]
        if not parts:
            return None
        h = m.get("header") or {}
        return {"up": up, "id": h.get("msg_id"), "ref": h.get("msg_ref"), "parts": parts, "text": "\n".join(p["t"] for p in parts),
                "ack": all(p["l"] == ACK for p in parts)}
    return None
