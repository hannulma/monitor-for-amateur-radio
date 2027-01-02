"""AIS NMEA (!AIVDM / !AIVDO) -viestien purku: oma vastaanotin (Direwolf MODEM AIS tai muu NMEA-lähde).

Tuetut viestityypit:
  1, 2, 3   luokan A sijainti
  4         tukiasema: kello ja sijainti
  5         luokan A alustiedot (2 lausetta)
  6, 8      binääriviestit: kansainväliset tekstiviestit (DAC 1, FI 0, 29 ja 30), muiden sisältö: aisasm.py
  9         pelastusilma-aluksen sijainti
  12, 14    turvallisuusviestit (teksti)
  18, 19    luokan B sijainti (19: myös nimi ja tyyppi)
  21        turvalaite: nimi, tyyppi, sijainti ja tila
  24        luokan B alustiedot (osa A: nimi, osa B: tyyppi, kutsu, mitat)
  27        pitkän kantaman sijainti
Muut ehjät viestit (kyselyt, kuittaukset, aikavaraukset …) palautetaan lajilla "other", ja what kertoo, mistä on kyse.
Monilauseiset viestit kootaan (sama viestitunnus ja kanava, enintään 10 s väli).
"""
from __future__ import annotations

import time

from .aisasm import describe

SIXBIT = "@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_ !\"#$%&'()*+,-./0123456789:;<=>?"


def _checksum_ok(s: str) -> bool:
    if "*" not in s:
        return True          # osa lähteistä jättää tarkisteen pois
    body, cs = s[1:].rsplit("*", 1)
    try:
        want = int(cs[:2], 16)
    except ValueError:
        return False
    x = 0
    for ch in body:
        x ^= ord(ch)
    return x == want


def _bits(payload: str, fill: int = 0) -> str:
    out = []
    for c in payload:
        v = ord(c) - 48
        if v > 40:
            v -= 8
        if not 0 <= v < 64:
            raise ValueError("payload")
        out.append(format(v, "06b"))
    b = "".join(out)
    return b[:len(b) - fill] if fill else b


class _B:
    def __init__(self, bits: str):
        self.b = bits

    def u(self, start: int, n: int) -> int | None:
        if start + n > len(self.b):
            return None
        return int(self.b[start:start + n], 2)

    def s(self, start: int, n: int) -> int | None:
        v = self.u(start, n)
        if v is None:
            return None
        return v - (1 << n) if v & (1 << (n - 1)) else v

    def t(self, start: int, n: int) -> str:
        n = min(n, (len(self.b) - start) // 6 * 6)
        chars = [SIXBIT[int(self.b[i:i + 6], 2)] for i in range(start, start + n, 6)]
        return "".join(chars).split("@")[0].strip()


def _pos(lat_raw, lon_raw, div):
    if lat_raw is None or lon_raw is None:
        return None, None
    lat, lon = lat_raw / div, lon_raw / div
    if abs(lat) > 90 or abs(lon) > 180:      # 91 / 181 = ei saatavilla
        return None, None
    return round(lat, 5), round(lon, 5)


def _na(v, scale, bad):
    return None if v is None or v >= bad else round(v / scale, 1)


def _aton(b: _B) -> dict:
    """Turvalaite (viesti 21). Tila-bitit: IALA R0126 (sivu 7). Paikaltaan poissa -tieto koskee vain kelluvia (ITU-R M.1371)."""
    lat, lon = _pos(b.s(192, 27), b.s(164, 28), 600000)
    aid, st, sec, virtual = b.u(38, 5) or 0, b.u(260, 8) or 0, b.u(253, 6), bool(b.u(269, 1))
    page7 = st >> 5 == 7
    off = bool(b.u(259, 1)) if sec is not None and sec <= 59 and not virtual and (aid >= 20 or aid == 4) else None      # None = ei tietoa
    return {"name": _B(b.b[43:163] + b.b[272:]).t(0, 204), "aid": aid,      # nimen jatko-osa on viestin lopussa
            "lat": lat, "lon": lon,
            "virtual": virtual, "off": off,
            "racon": st >> 3 & 3 if page7 else 0, "light": st >> 1 & 3 if page7 else 0, "alarm": page7 and bool(st & 1)}


def _misc(b: _B, t: int) -> dict:
    """Verkon ylläpidon viestit: laji (what) ja vastaanottaja tai määrät."""
    what = {7: "ack", 13: "ack", 10: "time_q", 11: "time_a", 15: "query", 16: "assign", 17: "dgnss", 20: "slots", 22: "channel", 23: "assign"}.get(t, "binary")
    out: dict = {"what": what}
    if t in (7, 13, 10, 15, 16):
        out["dest_mmsi"] = b.u(40, 30) or None
    elif t == 17:
        lat, lon = _pos(b.s(58, 17), b.s(40, 18), 600)
        out.update(lat=lat, lon=lon)
    elif t == 20:
        rows = [(b.u(at + 12, 4), b.u(at + 16, 3)) for at in range(40, len(b.b) - 29, 30)]
        out.update(count=sum(n for n, _ in rows), minutes=max((m for n, m in rows if n), default=0))
    return out


def _telegram(b: _B, t: int) -> str:
    """Kansainvälinen tekstiviesti binääriviestissä (ITU-R M.1371 FI 0, IMO Circ. 289 FI 29 ja 30) tai ""."""
    at = 72 if t == 6 else 40
    if b.u(at, 10) != 1:                     # DAC 1 = kansainvälinen
        return ""
    skip = {0: 12, 29: 10, 30: 10}.get(b.u(at + 10, 6))      # kuittauspyyntö ja järjestysnumero / linkitystunnus
    return b.t(at + 16 + skip, len(b.b)) if skip else ""


def decode_bits(bits: str) -> dict | None:
    b = _B(bits)
    t = b.u(0, 6)
    mmsi = b.u(8, 30)
    if not t or not mmsi:
        return None
    m = {"type": t, "mmsi": mmsi}
    if t in (1, 2, 3):
        lat, lon = _pos(b.s(89, 27), b.s(61, 28), 600000)
        m.update(kind="pos", lat=lat, lon=lon, nav=b.u(38, 4), sog=_na(b.u(50, 10), 10, 1023),
                 cog=_na(b.u(116, 12), 10, 3600), heading=_na(b.u(128, 9), 1, 511), sec=b.u(137, 6))
    elif t in (18, 19):
        lat, lon = _pos(b.s(85, 27), b.s(57, 28), 600000)
        m.update(kind="pos", lat=lat, lon=lon, sog=_na(b.u(46, 10), 10, 1023), cog=_na(b.u(112, 12), 10, 3600),
                 heading=_na(b.u(124, 9), 1, 511), sec=b.u(133, 6))
        if t == 19:
            m.update(name=b.t(143, 120), ship_type=b.u(263, 8), length=(b.u(271, 9) or 0) + (b.u(280, 9) or 0) or None)
    elif t == 9:
        lat, lon = _pos(b.s(89, 27), b.s(61, 28), 600000)
        m.update(kind="sar", lat=lat, lon=lon, alt=_na(b.u(38, 12), 1, 4095), sog=_na(b.u(50, 10), 1, 1023), cog=_na(b.u(116, 12), 10, 3600))
    elif t == 4:
        lat, lon = _pos(b.s(107, 27), b.s(79, 28), 600000)
        h, mi, s = b.u(61, 5), b.u(66, 6), b.u(72, 6)
        m.update(kind="base", what="base", lat=lat, lon=lon, **({"at": f"{h:02d}:{mi:02d}:{s:02d}"} if s is not None and h < 24 and mi < 60 and s < 60 else {}))
    elif t == 21:
        m.update(kind="aton", **_aton(b))
    elif t == 27:
        lat, lon = _pos(b.s(62, 17), b.s(44, 18), 600)
        m.update(kind="pos", lat=lat, lon=lon, nav=b.u(40, 4), sog=_na(b.u(79, 6), 1, 63), cog=_na(b.u(85, 9), 1, 511))
    elif t == 5:
        dr = b.u(294, 8)
        m.update(kind="static", imo=b.u(40, 30) or None, call=b.t(70, 42), name=b.t(112, 120), ship_type=b.u(232, 8),
                 length=(b.u(240, 9) or 0) + (b.u(249, 9) or 0) or None, draught=round(dr / 10, 1) if dr else None,
                 dest=b.t(302, 120))
    elif t == 24:
        part = b.u(38, 2)
        if part == 0:
            m.update(kind="static", name=b.t(40, 120))
        elif part == 1:
            m.update(kind="static", ship_type=b.u(40, 8), call=b.t(90, 42),
                     length=(b.u(132, 9) or 0) + (b.u(141, 9) or 0) or None)
        else:
            m.update(kind="other", what="binary")
    elif t == 12:
        m.update(kind="text", dest_mmsi=b.u(40, 30), text=b.t(72, len(bits) - 72))
    elif t == 14:
        m.update(kind="text", text=b.t(40, len(bits) - 40))
    elif t in (6, 8) and (text := _telegram(b, t)):
        m.update(kind="text", text=text, **({"dest_mmsi": b.u(40, 30)} if t == 6 else {}))
    elif t in (6, 8):
        first, *more = describe(b, t)
        m.update(kind="other", **({"dest_mmsi": b.u(40, 30)} if t == 6 else {}), **first)
        if more:
            m["more"] = more
    elif t <= 27:
        m.update(kind="other", **_misc(b, t))
    else:
        return None
    if m["kind"] == "text" and not m["text"]:
        m.update(kind="other", what="binary")
    if m.get("kind") == "static":           # tyhjät kentät pois, ettei aiempi tieto pyyhkiydy
        m = {k: v for k, v in m.items() if v not in (None, "", 0) or k in ("type", "mmsi", "kind")}
    return m


class Assembler:
    """Kokoaa monilauseiset viestit ja purkaa ne. feed(lause) → purettu viesti tai None."""

    def __init__(self):
        self.parts: dict[tuple, tuple[float, list]] = {}

    def feed(self, sentence: str, now: float | None = None) -> dict | None:
        s = (sentence or "").strip()
        i = s.find("!AIVD")
        if i < 0:
            return None
        s = s[i:]
        if not _checksum_ok(s):
            return None
        f = s.split("*")[0].split(",")
        if len(f) < 7:
            return None
        try:
            total, num = int(f[1]), int(f[2])
            fill = int(f[6] or 0)
        except ValueError:
            return None
        payload = f[5]
        now = now or time.time()
        try:
            if total == 1:
                return decode_bits(_bits(payload, fill))
            key = (f[3], f[4], total)
            ts, got = self.parts.get(key, (now, []))
            if num == 1 or now - ts > 10:
                got = []
            got.append((num, payload, fill))
            self.parts[key] = (now, got)
            if len(self.parts) > 50:
                self.parts = {k: v for k, v in self.parts.items() if now - v[0] < 10}
            if len(got) < total:
                return None
            self.parts.pop(key, None)
            got.sort()
            if [n for n, _, _ in got] != list(range(1, total + 1)):
                return None
            bits = "".join(_bits(p, fl if n == total else 0) for n, p, fl in got)
            return decode_bits(bits)
        except (ValueError, IndexError):
            return None
