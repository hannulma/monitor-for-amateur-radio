"""Diplomiseuranta lokista: DXCC-maat, lokaattoriruudut (VUCC) ja kaista–tila-ruudukko.

Pidetty = yhteys lokissa; vahvistettu = vahvistus valituista palveluista (LoTW, eQSL, QRZ). ARRL:n DXCC- ja
VUCC-diplomeihin kelpaavat vain LoTW:n ja paperikorttien (card_rcvd) vahvistukset; eQSL ja QRZ näytetään omana tietonaan.
Oletuksena vain suorat radioyhteydet: internetin (BrandMeister), toistimen tai EchoLinkin kautta pidetyt eivät kelpaa
DXCC:hen eivätkä VUCC:hen. Satelliittiyhteydet lasketaan omana "kaistanaan" (SAT), kuten VUCC-satelliittidiplomissa.
"""
from __future__ import annotations

from . import dxcc
from .contest import mode_class
from .qsl import QSL_SERVICES

NET_PROP = ("INTERNET", "RPT", "ECH")
CLASSES = ("CW", "PH", "DG")
# VUCC: vahvistettuja ruutuja tarvitaan kaistan mukaan
VUCC_TARGET = {"6m": 100, "2m": 100, "1.25m": 50, "70cm": 50, "33cm": 25, "23cm": 25, "SAT": 100}
BAND_ORDER = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "4m", "2m", "1.25m",
              "70cm", "33cm", "23cm", "SAT"]


def _band_key(b: str) -> int:
    return BAND_ORDER.index(b) if b in BAND_ORDER else len(BAND_ORDER)


def summary(db, qsl: list[str] | None = None, direct_only: bool = True) -> dict:
    qsl = [s for s in (qsl or (*QSL_SERVICES, "card")) if s in QSL_SERVICES or s == "card"]
    cols = ", ".join(f"qsl_{s}" for s in QSL_SERVICES)
    rows = db.execute(f"SELECT call, start, band, mode, submode, grid, dxcc, prop_mode, card_rcvd AS qsl_card, {cols} FROM qsos").fetchall()
    ent: dict[int, dict] = {}
    grids_all: dict[str, int] = {}
    grids_band: dict[str, dict[str, int]] = {}
    mw: dict[str, dict[str, set]] = {}
    mc: dict[str, dict[str, set]] = {}
    excluded = unknown = used = 0
    for r in rows:
        prop = (r["prop_mode"] or "").upper()
        if direct_only and prop in NET_PROP:
            excluded += 1
            continue
        used += 1
        conf = any(r[f"qsl_{s}"] for s in qsl)
        band = "SAT" if prop == "SAT" else (r["band"] or "")
        cls = mode_class(r["mode"], r["submode"])
        code = r["dxcc"] or dxcc.lookup(r["call"])
        if code:
            e = ent.setdefault(code, {"w": set(), "c": set(), "wm": set(), "cm": set(), "n": 0, "first": r["start"]})
            e["n"] += 1
            e["first"] = min(e["first"], r["start"])
            if band:
                e["w"].add(band)
                mw.setdefault(band, {}).setdefault(cls, set()).add(code)
            e["wm"].add(cls)
            if conf:
                if band:
                    e["c"].add(band)
                    mc.setdefault(band, {}).setdefault(cls, set()).add(code)
                e["cm"].add(cls)
        else:
            unknown += 1
        g = (r["grid"] or "")[:4].upper()
        if len(g) == 4 and g[:2].isalpha() and g[2:].isdigit():
            v = 2 if conf else 1
            grids_all[g] = max(grids_all.get(g, 0), v)
            if band:
                gb = grids_band.setdefault(band, {})
                gb[g] = max(gb.get(g, 0), v)
    lst = []
    for code, e in ent.items():
        info = dxcc.entity(code) or {"code": code, "name": f"DXCC {code}", "cont": "", "flag": "", "deleted": False}
        lst.append({**info, "n": e["n"], "first": e["first"], "conf": bool(e["c"] or e["cm"]),
                    "w": sorted(e["w"], key=_band_key), "c": sorted(e["c"], key=_band_key),
                    "wm": [c for c in CLASSES if c in e["wm"]], "cm": [c for c in CLASSES if c in e["cm"]]})
    lst.sort(key=lambda x: x["name"])
    bands = sorted(set(mw) | set(grids_band), key=_band_key)
    cur = [x for x in lst if not x["deleted"]]
    return {
        "qsl": qsl, "direct_only": direct_only, "qsos": used, "excluded": excluded, "unknown": unknown,
        "dxcc": {"worked": len(cur), "confirmed": sum(1 for x in cur if x["conf"]), "total": dxcc.count_current(),
                 "deleted": len(lst) - len(cur), "list": lst},
        "grids": {"all": grids_all, "bands": grids_band,
                  "vucc": {b: {"worked": len(grids_band.get(b, {})),
                               "confirmed": sum(1 for v in grids_band.get(b, {}).values() if v == 2), "target": t}
                           for b, t in VUCC_TARGET.items() if b in grids_band}},
        "matrix": {"bands": bands, "classes": list(CLASSES),
                   "w": {b: {c: len(mw.get(b, {}).get(c, ())) for c in CLASSES} for b in bands},
                   "c": {b: {c: len(mc.get(b, {}).get(c, ())) for c in CLASSES} for b in bands},
                   "wt": {c: len({x for b in mw for x in mw[b].get(c, ())}) for c in CLASSES},
                   "ct": {c: len({x for b in mc for x in mc[b].get(c, ())}) for c in CLASSES}},
    }


def is_new(db, call: str, band: str, direct_only: bool = True) -> dict | None:
    """Kirjauslomakkeelle: kutsun maa ja onko se uusi (koko lokissa tai tällä kaistalla)."""
    code = dxcc.lookup(call)
    info = dxcc.entity(code) if code else None
    if not info:
        return None
    where = " AND COALESCE(prop_mode,'') NOT IN ('INTERNET','RPT','ECH')" if direct_only else ""
    rows = db.execute(f"SELECT band FROM qsos WHERE dxcc=?{where}", (code,)).fetchall()
    return {**info, "new": not rows, "new_band": bool(band) and bool(rows) and all((r[0] or "") != band for r in rows)}
