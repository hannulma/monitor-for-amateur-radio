"""Loki, vaihe 2: ADIF-tuonti sekä vahvistukset (QSL) ja lokitiedot palveluista.

- ADIF-tiedoston tuonti: uudet yhteydet lokiin, kaksoiskappaleet ohitetaan (sama kutsu, kaista ja aika ±15 min).
- QRZ Logbook: FETCH-toiminto (vaatii QRZ:n XML-tilauksen) – vahvistetut (STATUS:CONFIRMED) ja koko loki tuontia varten.
  Sivutus MAX:250 + AFTERLOGID (QRZ:n ohje). Vahvistettu = app_qrzlog_status C, päivä app_qrzlog_qsldate.
- eQSL: DownloadInBox.cfm (ConfirmedOnly, RcvdSince) → vastaussivulla linkki .adi-tiedostoon, joka haetaan heti.
- LoTW: lotwreport.adi (login, password, qso_query=1, qso_qsl=yes, qso_qslsince) → QSL_RCVD/QSLRDATE;
  seuraavan haun alku APP_LoTW_LASTQSL. Lähetys LoTW:hen vaatii TQSL:n eikä kuulu tähän.
- HamQTH:n rajapinnassa ei ole lokin hakua eikä vahvistuksia.

Täsmäys: sama kutsu (perusosa), sama kaista (jos molemmissa) ja aika ±30 min (eQSL:n oma sääntö); lähin voittaa.
"""
from __future__ import annotations

import calendar
import logging
import re
import time
from urllib.parse import urljoin

from .i18n import tr

log = logging.getLogger("bmmonitor.qsl")

QSL_SERVICES = ("qrz", "eqsl", "lotw")
MATCH_WINDOW = 1800        # s: vahvistuksen ja oman yhteyden suurin aikaero
DUP_WINDOW = 900           # s: tuonnissa kaksoiskappaleeksi tulkittava aikaero
AUTO_EVERY = 12 * 3600     # s: automaattinen vahvistusten haku
QRZ_PAGE = 250
EQSL_INBOX = "https://www.eqsl.cc/qslcard/DownloadInBox.cfm"
LOTW_REPORT = "https://lotw.arrl.org/lotwuser/lotwreport.adi"
BAND_RE = re.compile(r"^\d+(\.\d+)?(m|cm|mm)$")

_FIELD = re.compile(r"<([A-Za-z0-9_]+):(\d+)(?::[A-Za-z])?>", re.S)


# ---------------- ADIF ----------------
def parse_adif(text: str) -> tuple[dict, list[dict]]:
    """ADIF-teksti → (otsake, tietueet). Kenttänimet isoilla kirjaimilla."""
    text = text or ""
    head: dict = {}
    recs: list[dict] = []
    m = re.search(r"<eoh>", text, re.I)
    body = text
    if m:
        head = _fields(text[:m.start()])
        body = text[m.end():]
    elif not text.lstrip().startswith("<"):
        # otsake ilman <eoh>-merkkiä ei ole sallittu; yritetään silti tietueita
        pass
    for chunk in re.split(r"<eor>", body, flags=re.I):
        f = _fields(chunk)
        if f:
            recs.append(f)
    return head, recs


def _fields(s: str) -> dict:
    out = {}
    pos = 0
    while True:
        m = _FIELD.search(s, pos)
        if not m:
            break
        name, n = m.group(1).upper(), int(m.group(2))
        start = m.end()
        val = s[start:start + n]
        # pituus on merkkeinä (ADIF 3) tai tavuina (UTF-8, mm. tämä ohjelma): jos merkkimäärä valuu seuraavaan
        # kenttään, käytetään tavupituutta
        if "<" in val:
            vb = s[start:start + n].encode("utf-8")[:n].decode("utf-8", "ignore")
            if "<" not in vb:
                val = vb
        out[name] = val.strip()
        pos = start + len(val)
    return out


def _epoch(date: str, tm: str) -> float | None:
    date = re.sub(r"\D", "", date or "")
    tm = re.sub(r"\D", "", tm or "")
    if len(date) != 8:
        return None
    tm = (tm + "000000")[:6] if tm else "000000"
    try:
        t = time.strptime(date + tm, "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return float(calendar.timegm(t))


def record_to_qso(r: dict) -> dict:
    """ADIF-tietue → lokin kentät (QsoLog._clean tarkistaa)."""
    start = _epoch(r.get("QSO_DATE", ""), r.get("TIME_ON", ""))
    if start is None:
        raise ValueError(tr("Virheellinen aika"))
    end = None
    if r.get("TIME_OFF"):
        end = _epoch(r.get("QSO_DATE_OFF") or r.get("QSO_DATE", ""), r.get("TIME_OFF"))
        if end is not None and end < start:          # yli vuorokauden vaihteen ilman QSO_DATE_OFF:ia
            end += 86400
    band = (r.get("BAND") or "").lower()
    mode, sub = (r.get("MODE") or "").upper(), (r.get("SUBMODE") or "").upper()
    grid = (r.get("GRIDSQUARE") or "")[:8]
    return {"call": (r.get("CALL") or "").upper(), "start": start, "end": end, "band": band,
            "freq": r.get("FREQ") or None, "freq_rx": r.get("FREQ_RX") or None, "adif_mode": mode, "adif_submode": sub,
            "rst_sent": r.get("RST_SENT", ""), "rst_rcvd": r.get("RST_RCVD", ""), "name": r.get("NAME", ""),
            "qth": r.get("QTH", ""), "grid": grid, "comment": r.get("COMMENT") or r.get("NOTES", ""),
            "prop_mode": (r.get("PROP_MODE") or "").upper(), "my_call": (r.get("STATION_CALLSIGN") or r.get("OPERATOR") or "").upper(),
            "my_grid": (r.get("MY_GRIDSQUARE") or "")[:8],
            "sota_ref": (r.get("SOTA_REF") or "").upper(), "pota_ref": (r.get("POTA_REF") or "").upper(),
            "wwff_ref": (r.get("WWFF_REF") or "").upper(), "contest_id": (r.get("CONTEST_ID") or "").upper()[:32],
            "stx": _exch(r.get("STX_STRING") or r.get("STX")), "srx": _exch(r.get("SRX_STRING") or r.get("SRX")),
            "dxcc": r.get("DXCC") or None,
            "my_sota_ref": (r.get("MY_SOTA_REF") or "").upper(), "my_pota_ref": (r.get("MY_POTA_REF") or "").upper(),
            "my_wwff_ref": (r.get("MY_WWFF_REF") or "").upper(), "qsl_via": _exch(r.get("QSL_VIA")),
            **_cards(r)}


def _cards(r: dict) -> dict:
    """Paperisen QSL-kortin merkinnät (QSL_SENT/QSL_SDATE, QSL_RCVD/QSL_RDATE). LoTW:n raportissa QSL_RCVD on
    LoTW-vahvistus (APP_LOTW_-kentät), ei kortti."""
    out = {}
    if any(k.startswith("APP_LOTW_") for k in r):
        return out
    for flag, date, key in (("QSL_SENT", "QSL_SDATE", "card_sent"), ("QSL_RCVD", "QSL_RDATE", "card_rcvd")):
        d = re.sub(r"\D", "", r.get(date) or "")
        if (r.get(flag) or "").upper() == "Y" and re.match(r"^(19|20)\d{6}$", d):
            out[key] = d
    return out


def _exch(v) -> str:
    """Kilpailusanoma muista ohjelmista: vain sallitut merkit (virheellinen ei kaada tuontia)."""
    v = " ".join(str(v or "").upper().split())[:24]
    return v if re.match(r"^[A-Z0-9/ \-]*$", v) else ""


def confirmed(svc: str, r: dict) -> str:
    """Palvelun tietueesta vahvistuksen päivä (YYYYMMDD) tai "Y"; "" jos ei vahvistettu."""
    if svc == "qrz":
        if (r.get("APP_QRZLOG_STATUS") or "").upper() == "C":
            return r.get("APP_QRZLOG_QSLDATE") or "Y"
        return ""
    if svc == "eqsl":
        if (r.get("EQSL_QSL_RCVD") or "Y").upper() == "Y":          # postilaatikon kortti = vahvistus
            return r.get("EQSL_QSLRDATE") or "Y"
        return ""
    if svc == "lotw":
        if (r.get("QSL_RCVD") or "").upper() == "Y":
            return r.get("QSLRDATE") or "Y"
        return ""
    return ""


# ---------------- täsmäys ----------------
def _same_band(a: str, b: str) -> bool:
    a, b = (a or "").lower(), (b or "").lower()
    return not a or not b or a == b


def find_match(rows: list[dict], call: str, start: float, band: str, window: float) -> dict | None:
    """rows: lokin rivit (call, start, band). Lähin samaan perusosaan, kaistaan ja aikaikkunaan osuva."""
    from .qso import base_call
    bc = base_call(call)
    best, bd = None, window + 1
    for row in rows:
        if base_call(row["call"]) != bc or not _same_band(row.get("band"), band):
            continue
        d = abs(float(row["start"]) - start)
        if d <= window and d < bd:
            best, bd = row, d
    return best


def apply_confirmations(qlog, svc: str, recs: list[dict]) -> dict:
    """Merkitsee vahvistukset lokiin. → {"matched": n, "new": n (ennen vahvistamattomat), "unmatched": n}."""
    rows = [dict(r) for r in qlog.db.execute(f"SELECT id, call, start, band, dxcc, qsl_{svc} FROM qsos")]
    by_call: dict[str, list[dict]] = {}
    from .qso import base_call
    for r in rows:
        by_call.setdefault(base_call(r["call"]), []).append(r)
    matched = new = unmatched = 0
    for rec in recs:
        when = confirmed(svc, rec)
        if not when:
            continue
        start = _epoch(rec.get("QSO_DATE", ""), rec.get("TIME_ON", ""))
        if start is None or not rec.get("CALL"):
            continue
        row = find_match(by_call.get(base_call(rec["CALL"]), []), rec["CALL"], start, (rec.get("BAND") or "").lower(),
                         MATCH_WINDOW)
        if not row:
            unmatched += 1
            continue
        matched += 1
        try:                                   # LoTW:n DXCC-maa on varmempi kuin etuliitteestä päätelty
            dx = int(rec.get("DXCC") or 0)
        except ValueError:
            dx = 0
        if svc == "lotw" and dx and dx != row.get("dxcc"):
            row["dxcc"] = dx
            qlog.db.execute("UPDATE qsos SET dxcc=? WHERE id=?", (dx, row["id"]))
        if not row.get(f"qsl_{svc}"):
            new += 1
            row[f"qsl_{svc}"] = when
            qlog.db.execute(f"UPDATE qsos SET qsl_{svc}=? WHERE id=?", (when, row["id"]))
    qlog.db.commit()
    return {"matched": matched, "new": new, "unmatched": unmatched}


def import_records(qlog, recs: list[dict], source: str, dry: bool = False, svc_ok: str | None = None) -> dict:
    """Tuo tietueet lokiin. Kaksoiskappaleet (kutsu, kaista, ±15 min) ohitetaan. svc_ok: palvelu, josta tuotiin
    (esim. QRZ) – sen tilaksi merkitään lähetetty, eikä yhteyttä lähetetä sinne uudelleen."""
    from .qso import base_call
    rows = [dict(r) for r in qlog.db.execute("SELECT id, call, start, band FROM qsos")]
    by_call: dict[str, list[dict]] = {}
    for r in rows:
        by_call.setdefault(base_call(r["call"]), []).append(r)
    res = {"total": len(recs), "new": 0, "dup": 0, "bad": 0, "errors": []}
    for rec in recs:
        try:
            q = record_to_qso(rec)
            clean = qlog.clean_import(q)
        except ValueError as e:
            res["bad"] += 1
            if len(res["errors"]) < 5:
                res["errors"].append(f"{rec.get('CALL') or '?'} {rec.get('QSO_DATE') or ''}: {e}")
            continue
        if find_match(by_call.get(base_call(clean["call"]), []), clean["call"], clean["start"], clean.get("band"), DUP_WINDOW):
            res["dup"] += 1
            continue
        res["new"] += 1
        if dry:
            by_call.setdefault(base_call(clean["call"]), []).append(
                {"id": 0, "call": clean["call"], "start": clean["start"], "band": clean.get("band")})
            continue
        extra = {}
        if svc_ok == "qrz":
            extra = {"qrz_status": "ok", "qrz_logid": rec.get("APP_QRZLOG_LOGID") or None}
            if confirmed("qrz", rec):
                extra["qsl_qrz"] = confirmed("qrz", rec)
        for s in ("eqsl", "lotw"):                    # ADIF-tiedoston omat vahvistusmerkinnät
            if rec.get(f"{s.upper()}_QSL_RCVD", "").upper() == "Y":
                extra[f"qsl_{s}"] = rec.get(f"{s.upper()}_QSLRDATE") or "Y"
        qid = qlog.insert_imported(clean, source, extra)
        by_call.setdefault(base_call(clean["call"]), []).append(
            {"id": qid, "call": clean["call"], "start": clean["start"], "band": clean.get("band")})
    if not dry and res["new"]:
        qlog.changed()
    return res


# ---------------- palvelut ----------------
async def fetch_qrz(qlog, confirmed_only: bool) -> list[dict]:
    """QRZ Logbookin tietueet sivuittain."""
    if not qlog.qrz_key:
        raise ValueError(tr("Aseta QRZ Logbookin API-avain"))
    out: list[dict] = []
    after = 0
    for _ in range(400):                              # enintään 100 000 yhteyttä
        opt = f"MAX:{QRZ_PAGE},AFTERLOGID:{after}" + (",STATUS:CONFIRMED" if confirmed_only else "")
        res = await qlog._qrz({"ACTION": "FETCH", "OPTION": opt})
        if res.get("RESULT") not in ("OK",):
            reason = res.get("REASON") or res.get("RESULT") or "?"
            if res.get("RESULT") == "FAIL" and "no" in reason.lower() and "found" in reason.lower():
                break                                # ei tietueita
            if res.get("COUNT") == "0":
                break
            raise ConnectionError("QRZ: " + reason)
        _, recs = parse_adif(res.get("ADIF") or "")
        out += recs
        ids = [int(r["APP_QRZLOG_LOGID"]) for r in recs if (r.get("APP_QRZLOG_LOGID") or "").isdigit()]
        if len(recs) < QRZ_PAGE or not ids:
            break
        after = max(ids)
    return out


async def fetch_eqsl(qlog, since: str = "") -> list[dict]:
    """eQSL:n postilaatikon vahvistetut kortit (RcvdSince = YYYYMMDDHHMM)."""
    from .messaging import http_session
    pw = qlog.secrets.get("eqsl") or ""
    if not pw:
        raise ValueError(tr("Aseta eQSL-salasana"))
    params = {"UserName": qlog.cfg.get("eqsl_user") or qlog.my_call(), "Password": pw, "ConfirmedOnly": "1"}
    if qlog.cfg.get("eqsl_qth"):
        params["QTHNickname"] = qlog.cfg["eqsl_qth"]
    if since:
        params["RcvdSince"] = since
    async with http_session(60) as s:
        async with s.get(EQSL_INBOX, params=params, headers={"User-Agent": qlog._ua()}) as r:
            page = await r.text(errors="replace")
            base = str(r.url)
            if r.status != 200:
                raise ConnectionError(f"eQSL: HTTP {r.status}")
        if "no qsos" in page.lower() or "no records" in page.lower():
            return []
        m = re.search(r'href="([^"]+\.adi)"', page, re.I)
        if not m:
            err = re.search(r"Error:\s*([^<\r\n]+)", page)
            raise PermissionError("eQSL: " + (err.group(1).strip() if err else tr("vastauksessa ei ollut ADIF-tiedostoa")))
        url = urljoin(base, m.group(1)).replace("http://", "https://", 1)
        if not re.match(r"^https://(www\.)?eqsl\.cc/", url, re.I):
            raise ConnectionError("eQSL: " + url)
        async with s.get(url, headers={"User-Agent": qlog._ua()}) as r:
            text = await r.text(errors="replace")
    return parse_adif(text)[1]


async def fetch_lotw(qlog, since: str = "") -> tuple[list[dict], str]:
    """LoTW:n vahvistukset (QSL) annetusta päivästä alkaen. → (tietueet, APP_LoTW_LASTQSL)."""
    from .messaging import http_session
    user, pw = qlog.cfg.get("lotw_user") or "", qlog.secrets.get("lotw") or ""
    if not user or not pw:
        raise ValueError(tr("Aseta LoTW-käyttäjätunnus ja salasana"))
    params = {"login": user, "password": pw, "qso_query": "1", "qso_qsl": "yes", "qso_qsldetail": "yes",
              "qso_qslsince": since or "1900-01-01"}
    async with http_session(120) as s:
        async with s.get(LOTW_REPORT, params=params, headers={"User-Agent": qlog._ua()}) as r:
            text = await r.text(errors="replace")
            if r.status != 200:
                raise ConnectionError(f"LoTW: HTTP {r.status}")
    if not re.search(r"<eoh>", text, re.I):
        msg = re.sub(r"<[^>]+>", " ", text)
        msg = re.sub(r"\s+", " ", msg).strip()[:160]
        raise PermissionError("LoTW: " + (msg or tr("käyttäjätunnus tai salasana ei kelpaa")))
    head, recs = parse_adif(text)
    return recs, head.get("APP_LOTW_LASTQSL", "")
