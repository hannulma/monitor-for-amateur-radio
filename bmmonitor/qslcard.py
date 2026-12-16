"""Paperiset QSL-kortit: tulostettavat tarrat (PDF) lokin yhteyksistä.

Saman aseman yhteydet (sama kutsu ja QSL via) kootaan yhdelle tarralle tarran korkeuden mukaan; ylimenevät jatkuvat
seuraavalle tarralle. Tarra-arkit ovat yleisiä A4-arkkeja (millimetrit valmistajan mitoista). PDF tehdään ilman
lisäkirjastoja: Helvetica ja WinAnsi-merkistö (cp1252), joten kutsut, päivämäärät ja tavalliset eurooppalaiset kirjaimet
tulostuvat; muut merkit korvataan kysymysmerkillä.
"""
from __future__ import annotations

import time
import zlib

MM = 72 / 25.4
A4 = (595.28, 841.89)
# nimi → (sarakkeet, rivit, leveys, korkeus, vasen reuna, yläreuna, vaakaväli, pystyväli) millimetreinä
LAYOUTS = {
    "3x8-70x37": (3, 8, 70.0, 37.0, 0.0, 0.5, 0.0, 0.0),
    "3x7-70x42": (3, 7, 70.0, 42.3, 0.0, 0.0, 0.0, 0.0),
    "L7160": (3, 7, 63.5, 38.1, 7.2, 15.15, 2.5, 0.0),
    "L7159": (3, 8, 63.5, 33.9, 7.2, 12.9, 2.5, 0.0),
    "L7163": (2, 7, 99.1, 38.1, 4.65, 15.15, 2.5, 0.0),
    "L7165": (2, 4, 99.1, 67.7, 4.65, 13.1, 2.5, 0.0),
}
DEFAULT_LAYOUT = "3x8-70x37"
PSE = {"pse": "PSE QSL", "tnx": "TNX QSL", "": ""}


def _pdf_text(s: str) -> bytes:
    b = str(s).encode("cp1252", "replace")
    return b"(" + b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _freq(q: dict) -> str:
    f = q.get("freq")
    if f:
        s = f"{float(f):.3f}".rstrip("0").rstrip(".")
        return s if "." in s else s + ".0"
    return q.get("band") or ""


def _mode(q: dict) -> str:
    m, sm = (q.get("mode") or "").upper(), (q.get("submode") or "").upper()
    if m == "DIGITALVOICE":
        return sm or "DV"
    if m in ("MFSK",) and sm:
        return sm
    if m == "SSB" and sm in ("USB", "LSB"):
        return "SSB"
    return m or sm or ""


def group_labels(rows: list[dict], per_label: int) -> list[dict]:
    """Yhteydet tarroiksi: sama kutsu + QSL via samalle tarralle (aikajärjestyksessä), enintään per_label riviä."""
    groups: dict[tuple, list] = {}
    for q in sorted(rows, key=lambda r: r["start"]):
        groups.setdefault((q["call"].upper(), (q.get("qsl_via") or "").upper()), []).append(q)
    out = []
    for (call, via), qs in sorted(groups.items(), key=lambda kv: kv[0][0]):
        for i in range(0, len(qs), max(1, per_label)):
            out.append({"call": call, "via": via, "qsos": qs[i:i + per_label]})
    return out


def rows_per_label(layout: str) -> int:
    h = LAYOUTS.get(layout, LAYOUTS[DEFAULT_LAYOUT])[3] * MM
    return max(1, int((h - 44) // 9.5))          # otsikko, sarakeotsikot ja alarivi vievät noin 44 pt


def labels_pdf(rows: list[dict], layout: str = DEFAULT_LAYOUT, skip: int = 0, pse: str = "pse",
               footer: str = "", date_fmt: str = "iso") -> tuple[bytes, int]:
    """→ (PDF, tarrojen määrä). skip = ensimmäiseltä arkilta jo käytetyt tarrat."""
    cols, nrows, w, h, left, top, hg, vg = LAYOUTS.get(layout, LAYOUTS[DEFAULT_LAYOUT])
    per_page = cols * nrows
    labels = group_labels(rows, rows_per_label(layout))
    slots = [None] * max(0, min(int(skip), per_page - 1)) + labels
    pages = [slots[i:i + per_page] for i in range(0, len(slots), per_page)] or [[]]
    W, H = A4
    streams = []
    for page in pages:
        c: list[bytes] = [b"0.2 w 0.6 G"]
        for k, lab in enumerate(page):
            if lab is None:
                continue
            col, row = k % cols, k // cols
            x0 = (left + col * (w + hg)) * MM
            y1 = H - (top + row * (h + vg)) * MM          # tarran yläreuna (PDF:n y kasvaa ylöspäin)
            lw = w * MM
            pad = 2.8 * MM
            x = x0 + pad
            y = y1 - pad - 11

            def text(px, py, s, size, bold=False):
                c.append(b"BT /F%d %.1f Tf %.2f %.2f Td " % (2 if bold else 1, size, px, py) + _pdf_text(s) + b" Tj ET")
            text(x, y, "To Radio " + lab["call"], 11.5, True)
            if lab["via"]:
                text(x + lw - 2 * pad - 5.0 * (len(lab["via"]) + 4), y, "via " + lab["via"], 9, True)
            y -= 13
            cw = (lw - 2 * pad)
            xs = [x, x + cw * 0.30, x + cw * 0.47, x + cw * 0.70, x + cw * 0.86]
            for xx, t in zip(xs, ("Date" if date_fmt == "iso" else "Day Mon Year", "UTC", "MHz", "Mode", "RST")):
                text(xx, y, t, 6.5)
            c.append(b"%.2f %.2f m %.2f %.2f l S" % (x, y - 2, x + cw, y - 2))
            y -= 10
            for q in lab["qsos"]:
                t = time.gmtime(q["start"])
                d = time.strftime("%Y-%m-%d", t) if date_fmt == "iso" else time.strftime("%d %b %Y", t).upper()
                vals = (d, time.strftime("%H%M", t), _freq(q), _mode(q), q.get("rst_sent") or "")
                for xx, v in zip(xs, vals):
                    text(xx, y, v, 8)
                y -= 9.5
            bottom = y1 - h * MM + pad
            foot = " · ".join(x for x in (PSE.get(pse, ""), footer) if x)
            if foot:
                text(x, bottom, foot, 6.5)
        streams.append(b"\n".join(c))
    # PDF-objektit
    objs: list[bytes] = [b"", b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
    objs += [font % b"Helvetica", font % b"Helvetica-Bold"]          # 3, 4
    kids = []
    for s in streams:
        z = zlib.compress(s)
        objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(z) + z + b"\nendstream")
        cid = len(objs) - 1
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                    b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % (W, H, cid))
        kids.append(len(objs) - 1)
    objs[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, o in enumerate(objs[1:], start=1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % len(objs)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info << /Producer (Monitor for Amateur Radio) >> >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs), xref)
    return bytes(out), len(labels)


DATE_FMTS = ("iso", "dmy")
DEFAULT_CARDS = {"layout": DEFAULT_LAYOUT, "pse": "pse", "footer": "", "date_fmt": "iso", "direct": True}


def normalize_cards(new: dict, old: dict) -> dict:
    out = {**DEFAULT_CARDS, **(old or {})}
    if not isinstance(new, dict):
        return out
    if "layout" in new:
        out["layout"] = new["layout"] if new["layout"] in LAYOUTS else DEFAULT_LAYOUT
    if "pse" in new:
        out["pse"] = new["pse"] if new["pse"] in PSE else "pse"
    if "date_fmt" in new:
        out["date_fmt"] = new["date_fmt"] if new["date_fmt"] in DATE_FMTS else "iso"
    if "footer" in new:
        out["footer"] = " ".join(str(new["footer"] or "").split())[:60]
    if "direct" in new:
        out["direct"] = bool(new["direct"])
    return out


def select(db, sent: str = "unsent", t0: float = 0, t1: float = 9e12, call: str = "", direct: bool = True) -> list[dict]:
    """Tarroihin tulevat yhteydet: oletuksena kortti lähettämättä, vain suorat radioyhteydet (ei BrandMeister/toistin)."""
    where = ["start>=?", "start<=?"]
    args: list = [t0, t1]
    if sent == "unsent":
        where.append("COALESCE(card_sent,'')=''")
    if call:
        where.append("call LIKE ?")
        args.append(call.upper().replace("*", "%") + ("" if "*" in call else "%"))
    if direct:
        where.append("COALESCE(prop_mode,'') NOT IN ('INTERNET','RPT','ECH')")
    return [dict(r) for r in db.execute(f"SELECT * FROM qsos WHERE {' AND '.join(where)} ORDER BY call, start", args)]
