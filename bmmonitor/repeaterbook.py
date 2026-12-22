"""RepeaterBook-haku CHIRP-tiedostoa varten (Työkalut → CHIRP – radion ohjelmointi).

Hyväksytty sovellus (RepeaterBook app ID 180, 21.12.2026) ja sen ehdot, joita tämä moduuli noudattaa:
- vain käyttäjän käsin tekemät haut hänen valitsemaltaan alueelta, ainoastaan kanavien valintaan ja CHIRP-tiedoston
  tekemiseen omaan radioon; ei automaattisia hakuja, karttoja, läheisyys- tai reittihakua, GPS-pohjaista valintaa,
  hakemiston selausta eikä autonäkymää;
- vain paikallinen välimuisti, enintään 24 h (tässä vain muistissa); valitut kanavat saa tallentaa käyttäjän omaan
  CHIRP-tiedostoon; ei jakamista, uudelleenjakelua eikä muita vientejä;
- jokainen käyttäjä käyttää omaa sovellukseen sidottua `rbuapp_`-tunnustaan (salasanavarastossa);
- tulosten vieressä "Data courtesy of RepeaterBook.com" ja klikattava linkki.
Lisäksi: yksi pyyntö kerrallaan, sama haku 24 h välimuistista, uusi haku aikaisintaan 10 s edellisestä, enintään 20 hakua
vuorokaudessa; 429 → Retry-After (oletus 1 min, kasvaa 6 h asti); tunnus- ja User-Agent-virheet pysäyttävät, kunnes
tunnusta vaihdetaan; uudelleenohjauksia ei seurata (3xx = pysähdy)."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import re
import time

import aiohttp

from . import __version__, secret_store
from .i18n import tr

log = logging.getLogger("bmmonitor.repeaterbook")

API_NA = "https://www.repeaterbook.com/api/export.php"
API_ROW = "https://www.repeaterbook.com/api/exportROW.php"
# RepeaterBookin hyväksymä User-Agent (match mode "prefix"): pyynnön User-Agentin pitää alkaa täsmälleen tällä.
# Ohjelman todellinen versio lisätään perään, jotta tunniste pysyy hyväksytyn alkuosan mukaisena.
UA_APPROVED = "MonitorForAmateurRadio/0.38 (OH2BEA; https://github.com/hannulma/monitor-for-amateur-radio)"
UA = f"{UA_APPROVED} app/{__version__}"
SECRET = "repeaterbook_token"
TOKEN_RE = re.compile(r"^rbuapp_[A-Za-z0-9_\-]{8,200}$")
CACHE_S = 24 * 3600
MIN_GAP = 10.0
DAY_MAX = 20
MAX_RESULTS = 3500                # sopimus: enintään 3500 listausta / haku
NA_COUNTRIES = ("United States", "Canada", "Mexico")
# Yhdysvaltain osavaltioiden FIPS-koodit (RepeaterBookin state_id)
US_STATES = {
    "01": "Alabama", "02": "Alaska", "04": "Arizona", "05": "Arkansas", "06": "California", "08": "Colorado",
    "09": "Connecticut", "10": "Delaware", "11": "District of Columbia", "12": "Florida", "13": "Georgia", "15": "Hawaii",
    "16": "Idaho", "17": "Illinois", "18": "Indiana", "19": "Iowa", "20": "Kansas", "21": "Kentucky", "22": "Louisiana",
    "23": "Maine", "24": "Maryland", "25": "Massachusetts", "26": "Michigan", "27": "Minnesota", "28": "Mississippi",
    "29": "Missouri", "30": "Montana", "31": "Nebraska", "32": "Nevada", "33": "New Hampshire", "34": "New Jersey",
    "35": "New Mexico", "36": "New York", "37": "North Carolina", "38": "North Dakota", "39": "Ohio", "40": "Oklahoma",
    "41": "Oregon", "42": "Pennsylvania", "44": "Rhode Island", "45": "South Carolina", "46": "South Dakota",
    "47": "Tennessee", "48": "Texas", "49": "Utah", "50": "Vermont", "51": "Virginia", "53": "Washington",
    "54": "West Virginia", "55": "Wisconsin", "56": "Wyoming", "72": "Puerto Rico"}
TOKEN_CODES = {"auth_missing", "auth_invalid", "auth_inactive", "auth_revoked"}


def classify(code: str, status: int) -> str:
    """RepeaterBookin virhekoodi → luokka: token, ua, agreement, scope, limit, other (tai '' = ei virhe)."""
    c = (code or "").lower()
    if c in TOKEN_CODES:
        return "token"
    if c == "ua_mismatch":
        return "ua"
    if c == "agreement_acceptance_required":
        return "agreement"
    if c == "auth_scope_denied" or any(w in c for w in ("outside", "geography", "scope", "not_permitted", "denied", "agreement")):
        return "scope"
    if any(w in c for w in ("limit", "quota", "exceed", "too_many")):
        return "limit"
    if status == 401:
        return "token"
    if status == 403:
        return "other"
    return ""


def explain(kind: str, code: str, msg: str, status: int) -> str:
    """Selkokielinen virheilmoitus; RepeaterBookin koodi ja oma selitys perään."""
    base = {
        "token": tr("RepeaterBook ei hyväksynyt tunnustasi. Tarkista tunnus tai luo uusi RepeaterBookin API Apps -sivulla ja tallenna se tähän."),
        "ua": tr("RepeaterBook ei tunnistanut tätä ohjelmaa. Päivitä ohjelma uusimpaan versioon tai ilmoita kehittäjälle."),
        "agreement": tr("RepeaterBook: ohjelman kehittäjän pitää hyväksyä RepeaterBookin voimassa oleva sopimus, ennen kuin haku toimii. Yritä myöhemmin uudelleen."),
        "scope": tr("RepeaterBook ei salli tätä hakua ohjelman käyttöehtojen puitteissa. Hae yhdeltä alueelta: Pohjois-Amerikan ulkopuolella maa (voit rajata paikkakunnalla), Yhdysvalloissa osavaltio. Tunnuksesi on kunnossa."),
        "limit": tr("RepeaterBookin käyttöraja täyttyi (esimerkiksi enintään 5 eri aluetta vuorokaudessa). Aiemmat haut ovat yhä käytettävissä; yritä uutta aluetta myöhemmin."),
        "other": tr("RepeaterBook ei sallinut hakua."),
    }[kind]
    detail = " · ".join(x for x in (code or f"HTTP {status}", msg) if x)
    return f"{base} ({detail})"
FIELD_RE = re.compile(r"^[\w .,'()\-%/&]{0,60}$", re.UNICODE)


def _yes(v) -> bool:
    return str(v or "").strip().lower() in ("yes", "y", "1", "true")


def _num(v) -> float | None:
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def parse_results(data: dict) -> list[dict]:
    """RepeaterBookin JSON → yhteinen muoto. Koordinaatteja ei oteta mukaan (ei karttaa eikä läheisyyttä)."""
    out = []
    for r in (data or {}).get("results") or []:
        if not isinstance(r, dict):
            continue
        f = _num(r.get("Frequency"))
        if not f:
            continue
        inp = _num(r.get("Input Freq") or r.get("Input Frequency"))
        modes = [m for m, k in (("FM", "FM Analog"), ("DMR", "DMR"), ("D-Star", "D-Star"), ("Fusion", "System Fusion"),
                                ("NXDN", "NXDN"), ("P25", "APCO P-25"), ("M17", "M17"), ("TETRA", "Tetra")) if _yes(r.get(k))]
        if not modes and r.get("FM Analog") is None and "analog" in str(r.get("Mode") or "").lower():
            modes = ["FM"]
        rid = f"{r.get('State ID') or ''}-{r.get('Rptr ID') or ''}".strip("-") or f"{f:.4f}-{r.get('Callsign') or ''}"
        pl = str(r.get("PL") or "").strip()
        tsq = str(r.get("TSQ") or "").strip()
        out.append({"id": rid[:40], "call": str(r.get("Callsign") or "").upper()[:12], "freq": round(f, 5),
                    "input": round(inp, 5) if inp else None,
                    "pl": pl if re.fullmatch(r"\d{2,3}(\.\d)?", pl) else "", "tsq": tsq if re.fullmatch(r"\d{2,3}(\.\d)?", tsq) else "",
                    "city": str(r.get("Nearest City") or "")[:60], "landmark": str(r.get("Landmark") or "")[:60],
                    "region": str(r.get("Region") or r.get("County") or r.get("State") or "")[:40],
                    "country": str(r.get("Country") or "")[:40], "use": str(r.get("Use") or "")[:20],
                    "status": str(r.get("Operational Status") or "")[:20], "modes": modes,
                    "bw": str(r.get("FM Bandwidth") or "")[:12], "cc": str(r.get("DMR Color Code") or "")[:4],
                    "updated": str(r.get("Last Update") or "")[:10]})
        if len(out) >= MAX_RESULTS:
            break
    return out


def chirp_rows(items: list[dict], start: int = 1) -> list[list]:
    """CHIRP-rivit RepeaterBookin analogisille (FM) toistimille."""
    rows = []
    loc = start
    for r in items:
        if "FM" not in r.get("modes", []) or not r.get("freq"):
            continue
        shift = round((r["input"] - r["freq"]), 6) if r.get("input") else 0.0
        duplex = "" if abs(shift) < 1e-6 else ("+" if shift > 0 else "-")
        if abs(shift) > 50:              # ristikaistainen: CHIRP split
            duplex, off = "split", f"{r['input']:.6f}"
        else:
            off = f"{abs(shift):.6f}"
        tone, rt, ct = "", r.get("pl") or "88.5", r.get("tsq") or r.get("pl") or "88.5"
        if r.get("pl") and r.get("tsq"):
            tone = "TSQL"
        elif r.get("pl"):
            tone = "Tone"
        nfm = "12.5" in (r.get("bw") or "")
        comment = " · ".join(x for x in (r.get("city"), r.get("landmark"), "RepeaterBook") if x)
        rows.append([loc, (r.get("call") or "")[:8], f"{r['freq']:.6f}", duplex, off, tone, rt, ct, "023", "NN",
                     "NFM" if nfm else "FM", "12.50", "", comment[:100], "", "", ""])
        loc += 1
    return rows


CHIRP_HEAD = ["Location", "Name", "Frequency", "Duplex", "Offset", "Tone", "rToneFreq", "cToneFreq", "DtcsCode",
              "DtcsPolarity", "Mode", "TStep", "Skip", "Comment", "URCALL", "RPT1CALL", "RPT2CALL"]


def chirp_csv(rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CHIRP_HEAD)
    for i, r in enumerate(rows, 1):
        w.writerow([i, *r[1:]])
    return buf.getvalue()


def clean_query(q: dict) -> dict:
    """Hakuehdot yhden alueen hakuun (RepeaterBook 22.12.2026): Pohjois-Amerikan ulkopuolella maa on yksi alue
    (region-parametria ei käytetä, RB ohittaa sen); Yhdysvalloissa alue on osavaltio (state_id pakollinen,
    county rajaa); Kanadassa ja Meksikossa maan lisäksi yksi rajaava ehto."""
    country = " ".join(w[:1].upper() + w[1:] for w in str(q.get("country") or "").strip().split())
    if not country or not FIELD_RE.match(country):
        raise ValueError(tr("Valitse maa."))
    na = country in NA_COUNTRIES
    out = {"country": country}
    keys = ("state_id", "county", "city", "callsign", "frequency") if na else ("city", "callsign", "frequency")
    for k in keys:
        v = str(q.get(k) or "").strip()
        if not v:
            continue
        if k == "state_id":
            if v not in US_STATES:
                raise ValueError(tr("Virheellinen osavaltio."))
        elif k == "frequency":
            if not re.fullmatch(r"\d{2,4}(\.\d{0,5})?%?", v):
                raise ValueError(tr("Taajuus muodossa 145.6 tai 145.%."))
        elif k == "callsign":
            v = v.upper()
            if not re.fullmatch(r"[A-Z0-9/%\-]{2,12}", v):
                raise ValueError(tr("Virheellinen kutsu: {x}", x=v))
        elif not FIELD_RE.match(v):
            raise ValueError(tr("Virheellinen hakuehto."))
        out[k] = v
    if country == "United States":
        if not out.get("state_id"):
            raise ValueError(tr("Valitse osavaltio: Yhdysvalloissa haku tehdään osavaltio kerrallaan."))
        del out["country"]                 # export.php: osavaltio riittää (RB:n esimerkit)
    elif na and not [k for k in out if k != "country" and out[k].strip("%")]:
        raise ValueError(tr("Rajaa haku omaan alueeseesi: anna maan lisäksi alue, osavaltio, kaupunki, kutsu tai taajuus."))
    return out


class RepeaterBook:
    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.cache: dict[str, tuple[float, list[dict]]] = {}
        self.lock = asyncio.Lock()
        self.last = 0.0
        self.day = ("", 0)
        self.block_until = 0.0
        self.backoff = 60.0
        self.stopped: str | None = None      # tunnus- tai User-Agent-virhe: pysähdy kunnes tunnus vaihtuu

    @property
    def cfg(self) -> dict:
        c = self.mon.cfg.get("repeaterbook")
        if not isinstance(c, dict):
            c = self.mon.cfg["repeaterbook"] = {"token": "", "last": {}}
        return c

    def token(self) -> str:
        c = self.cfg
        if c.get("token_store") == "keyring":
            return secret_store.get(SECRET) or ""
        return c.get("token") or ""

    def has_token(self) -> bool:
        c = self.cfg
        return bool(c.get("token") or c.get("token_store") == "keyring")

    def _prune(self):
        now = time.time()
        for k in [k for k, (t, _) in self.cache.items() if now - t > CACHE_S]:
            del self.cache[k]

    def public(self) -> dict:
        self._prune()
        day, n = self.day
        return {"has_token": self.has_token(), "stopped": self.stopped, "used_today": n if day == time.strftime("%Y-%m-%d") else 0,
                "day_max": DAY_MAX, "wait": max(0, round(self.block_until - time.time())), "last": self.cfg.get("last") or {},
                "na": list(NA_COUNTRIES), "states": US_STATES}

    def set_token(self, tok: str):
        tok = str(tok or "").strip()
        if tok and not TOKEN_RE.match(tok):
            raise ValueError(tr("RepeaterBook-tunnus alkaa rbuapp_ (luo se RepeaterBookin API Apps -sivulla)."))
        secret_store.save_field(self.cfg, "token", SECRET, tok)
        self.cache.clear()                   # tunnus poistettu tai vaihdettu → välimuisti pois
        self.stopped = None
        self.backoff = 60.0
        self.block_until = 0.0
        self.mon.save_config()

    def cached(self, key: str) -> list[dict] | None:
        self._prune()
        hit = self.cache.get(key)
        return hit[1] if hit else None

    def resolve(self, ids: list[str]) -> list[dict]:
        """Valitut kanavat välimuistista (enintään 24 h vanhoista hauista)."""
        self._prune()
        by = {}
        for _, (_, items) in self.cache.items():
            for r in items:
                by.setdefault(r["id"], r)
        return [by[i] for i in ids if i in by]

    async def search(self, q: dict) -> dict:
        q = clean_query(q)
        key = json.dumps(q, sort_keys=True)
        hit = self.cached(key)
        if hit is not None:
            return {"results": hit, "cached": True, "key": key}
        if self.stopped:
            raise ValueError(self.stopped)
        if not self.has_token():
            raise ValueError(tr("Anna ensin oma RepeaterBook-tunnuksesi (rbuapp_…)."))
        now = time.time()
        if now < self.block_until:
            raise ValueError(tr("RepeaterBook pyysi odottamaan. Yritä uudelleen {n} s kuluttua.", n=round(self.block_until - now)))
        if now - self.last < MIN_GAP:
            raise ValueError(tr("Odota hetki ennen seuraavaa hakua."))
        today = time.strftime("%Y-%m-%d")
        day, n = self.day
        if day == today and n >= DAY_MAX:
            raise ValueError(tr("Päivän hakuraja ({n}) on täynnä. Aiemmat haut ovat käytettävissä 24 tuntia.", n=DAY_MAX))
        if self.lock.locked():
            raise ValueError(tr("Edellinen haku on vielä käynnissä."))
        async with self.lock:
            self.last = time.time()
            self.day = (today, (n if day == today else 0) + 1)
            items = await (self._demo(q) if self.demo else self._fetch(q))
        if items:                          # tyhjää tulosta ei säilytetä: uusi haku heti mahdollinen
            self.cache[key] = (time.time(), items)
        self.cfg["last"] = q
        self.mon.save_config()
        return {"results": items, "cached": False, "key": key}

    async def _fetch(self, q: dict) -> list[dict]:
        url = API_NA if q.get("country", "United States") in NA_COUNTRIES else API_ROW
        hdr = {"User-Agent": UA, "X-RB-App-Token": self.token(), "Accept": "application/json",
               "Accept-Encoding": "gzip, deflate"}          # ei brotlia (aiohttp ei aina pura sitä)
        cap = 16 * 1024 * 1024
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as s:
                async with s.get(url, params=q, headers=hdr, allow_redirects=False) as r:
                    # luetaan koko vastaus: content.read(n) palauttaa vain kulloinkin saatavilla olevan palan,
                    # jolloin suuri vastaus (esim. Georgia, 518 listausta) jäi kesken ja näytti tyhjältä
                    chunks, size = [], 0
                    while size <= cap:
                        ch = await r.content.read(65536)
                        if not ch:
                            break
                        chunks.append(ch)
                        size += len(ch)
                    body = b"".join(chunks)
                    status, retry = r.status, r.headers.get("Retry-After")
                    ctype, cenc = r.headers.get("Content-Type", ""), r.headers.get("Content-Encoding", "")
                    clen = r.headers.get("Content-Length", "")
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise ValueError(tr("RepeaterBook ei vastannut: {e}", e=str(e) or e.__class__.__name__)) from e
        text = body.decode("utf-8", "replace")
        try:
            data = json.loads(text or "{}")
        except ValueError:
            data = {}
            # ei JSONia: tukipakettia varten tyyppi, pituus ja alku (HTML-sivu tai virheteksti, ei toistintietoja)
            log.warning("RepeaterBook %s: HTTP %s, ei JSON-vastausta (%s, Content-Encoding %s, Content-Length %s, %d tavua, UTC %s): %s",
                        url.rsplit("/", 1)[-1], status, ctype[:60], cenc or "-", clen or "-", len(body),
                        time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), re.sub(r"\s+", " ", text[:160]))
        if status == 200 and not text.strip():
            log.warning("RepeaterBook %s: HTTP 200, tyhjä vastaus (%s, Content-Encoding %s, Content-Length %s, UTC %s)",
                        url.rsplit("/", 1)[-1], ctype[:60], cenc or "-", clen or "-", time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()))
        code, msg = "", ""
        if isinstance(data, dict):        # RepeaterBook: {"ok": false, "error_code": "...", "message": "..."}
            err = data.get("error")
            code = str(data.get("error_code") or data.get("code") or (err.get("code") if isinstance(err, dict) else err) or "").lower()
            msg = str(data.get("message") or (err.get("message") if isinstance(err, dict) else "") or "")[:200]
        if status != 200:                 # tukipakettia varten: tila ja virhekoodi, ei tunnusta eikä hakuehtoja
            log.warning("RepeaterBook HTTP %s %s %s", status, code or "-", msg[:120])
        if 300 <= status < 400:
            self.stopped = tr("RepeaterBook ohjasi pyynnön muualle (HTTP {s}). Haku pysäytetty.", s=status)
            raise ValueError(self.stopped)
        if status == 429 or code == "rate_limited":
            try:
                wait = max(1.0, float(retry)) if retry else self.backoff
            except ValueError:
                wait = self.backoff
            self.block_until = time.time() + wait
            self.backoff = min(self.backoff * 2, 6 * 3600)
            raise ValueError(tr("RepeaterBook pyysi odottamaan. Yritä uudelleen {n} s kuluttua.", n=round(wait)))
        kind = classify(code, status)
        if kind in ("token", "ua"):        # tunnus- tai tunnistevirhe: pysähdy, kunnes tunnus tallennetaan uudelleen
            self.stopped = explain(kind, code, msg, status)
            raise ValueError(self.stopped)
        if kind:                           # hakukohtainen rajoitus: tunnus kunnossa, uusi (erilainen) haku sallittu
            raise ValueError(explain(kind, code, msg, status))
        if status != 200 or not isinstance(data, dict):
            raise ValueError(tr("RepeaterBook vastasi virheellä (HTTP {s}).", s=status) + (f" ({msg})" if msg else ""))
        self.backoff = 60.0
        if str(data.get("status") or "").lower() == "error" or data.get("ok") is False:
            raise ValueError((msg or tr("RepeaterBook vastasi virheellä (HTTP {s}).", s=status))[:200])
        items = parse_results(data)
        res = data.get("results")
        first = res[0] if isinstance(res, list) and res and isinstance(res[0], dict) else {}
        # tukipakettia varten vain rakenne (avainten nimet ja määrät), ei toistintietoja
        log.info("RepeaterBook %s: %d tavua (%s) count=%s results=%s parsed=%d keys=%s first=%s", url.rsplit("/", 1)[-1], len(body),
                 cenc or "-", data.get("count"),
                 len(res) if isinstance(res, list) else type(res).__name__, len(items), sorted(data)[:12], sorted(first)[:40])
        return items

    async def _demo(self, q: dict) -> list[dict]:
        await asyncio.sleep(0.3)
        demo = {"results": [
            {"State ID": "FI", "Rptr ID": "101", "Frequency": "145.6250", "Input Freq": "145.0250", "PL": "", "TSQ": "",
             "Nearest City": "Espoo", "Landmark": "Kolmperä", "Country": q.get("country", "United States"), "Callsign": "OH2RAA", "Use": "OPEN",
             "Operational Status": "On-air", "FM Analog": "Yes", "FM Bandwidth": "12.5 kHz", "DMR": "No"},
            {"State ID": "FI", "Rptr ID": "102", "Frequency": "434.6500", "Input Freq": "432.6500", "PL": "118.8", "TSQ": "",
             "Nearest City": "Helsinki", "Landmark": "Pasila", "Country": q.get("country", "United States"), "Callsign": "OH2RUA", "Use": "OPEN",
             "Operational Status": "On-air", "FM Analog": "Yes", "FM Bandwidth": "25 kHz", "DMR": "No"},
            {"State ID": "FI", "Rptr ID": "103", "Frequency": "434.5750", "Input Freq": "432.5750", "PL": "", "TSQ": "",
             "Nearest City": "Vantaa", "Country": q.get("country", "United States"), "Callsign": "OH2RDH", "Use": "OPEN",
             "Operational Status": "On-air", "FM Analog": "No", "DMR": "Yes", "DMR Color Code": "1"}]}
        return parse_results(demo)
