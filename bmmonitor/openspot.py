"""SharkRF openSPOT -hotspotit (Työkalut → openSPOT): tila, puheluloki, pikakutsu, profiilin vaihto, DMR-tekstiviestit
ja asetusprofiilin varmuuskopio. openSPOT3: lisäksi APRS-viestit (laitteen oma APRS-IS-yhteys), POCSAG-hakulaiteviestit
laitteen omalla lähettimellä, DAPNET-yhteyden tila ja varmuuskopion palautus muuhun kuin käytössä olevaan profiiliin
(käyttäjän erikseen vahvistama; laite ei käynnisty uudelleen).

Kaksi rajapintaa (laitteen malli tunnistetaan automaattisesti):
- openSPOT (1. sukupolvi), github.com/sharkrf/osp-http-api: HTTP + JSON (*.cgi). Tila kysytään 2 s välein
  (status.cgi), JWT on voimassa tunnin viimeisestä kyselystä.
- openSPOT3 (ja uudemmat), github.com/sharkrf/osb-http-api: kirjautuminen HTTP:llä (/gettok, /login), sitten
  WebSocket ws://laite/JWT (protokolla "openspot3"). Laite lähettää tilan, puheluloki- ja tekstiviestitapahtumat itse.
  Laite sulkee yhteyden koodilla 4000, jos sama tunnus avaa toisen istunnon (esim. selaimen web-liittymä); silloin
  ohjelma ei yhdistä itse uudelleen (ettei web-liittymä katkea), vaan odottaa käyttäjän Yhdistä uudelleen -painallusta.

Kirjautuminen: token (gettok) + salasana → SHA256 (pienet heksat) → login → JWT. Salasana on salasanavarastossa.
Ohjelma ei muuta laitteen salasanaa, verkko- tai modeemiasetuksia eikä lue BrandMeister-API-avainta (bmmsettings).
Poikkeus: profiilin palautus kirjoittaa käyttäjän valitsemaan, ei-aktiiviseen profiiliin koko varmuuskopion (myös sen
modeemiasetukset); aktiivisen profiilin asetuksiin se ei koske."""
from __future__ import annotations

import asyncio
import hashlib
import zlib
import json
import logging
import random
import re
import secrets
import time

import aiohttp

from . import secret_store
from .i18n import tr

log = logging.getLogger("bmmonitor.openspot")

MAX_DEVICES = 4
POLL_SECS = 2.0                  # openSPOT 1: status.cgi
SLOW_SECS = 60.0                 # openSPOT 1: profiilit ja modeemitila
SMS_POLL_SECS = 3.0              # openSPOT 1: status-dmrsms.cgi (vain DMR-tilassa)
CALLS_MAX = 40
SMS_MAX = 20
HTTP_TIMEOUT = 10
TO = aiohttp.ClientTimeout(total=HTTP_TIMEOUT)
SMS_MAX_OSP = 75                 # UTF-16-merkkejä
SMS_MAX_OSB = 256
APRS_MAX = 40                    # openSPOT3:n APRS-viestit muistissa
APRS_TEXT_MAX = 67
POCSAG_MAX = 20
POCSAG_TEXT_MAX = 80
CFG_MAX_BYTES = 64 * 1024        # varmuuskopion enimmäiskoko palautuksessa
CALL_RE = re.compile(r"^[A-Z0-9]{1,6}(?:-[A-Z0-9]{1,2})?$")
IMPORT_STATUS = {3: "Varmuuskopio on eri laiteohjelmistoversiosta (rakenne ei täsmää).", 4: "Tarkistussumma ei täsmää.",
                 5: "Tiedosto ei ole openSPOTin asetusprofiili.", 6: "Laite ei hyväksynyt palautusta."}
HOST_RE = re.compile(r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*"
                     r"|\[[0-9A-Fa-f:.]{2,45}\])(?::\d{1,5})?$")

# Yhteystavat (connector) mallin mukaan; 0 = ei asetettu
CONNECTORS_OSP = {1: "DMRplus", 2: "Homebrew/MMDVM", 3: "TS repeat", 4: "DCS/XLX", 5: "FCS", 6: "SharkRF IP Connector Client",
                  7: "SharkRF IP Connector Server", 8: "AutoCal", 9: "REF/XRF", 10: "YSFReflector"}
CONNECTORS_OSB = {1: "DMRplus", 2: "Homebrew/MMDVM", 3: "DCS/XLX", 4: "FCS", 5: "SharkRF IP Connector Client",
                  6: "SharkRF IP Connector Server", 7: "AutoCal", 8: "REF/XRF", 9: "YSFReflector", 10: "DAPNET",
                  11: "NXDNReflector", 12: "APRS", 13: "P25Reflector"}
MODES_OSP = {0: "idle", 1: "raw", 2: "DMR", 3: "D-STAR", 4: "C4FM", 5: "C4FM"}
MODES_OSB = {0: "idle", 1: "DMR", 2: "D-STAR", 3: "C4FM", 4: "C4FM", 5: "NXDN", 6: "P25", 7: "POCSAG"}
# Tila: openSPOT 1 status.cgi "status" ja openSPOT3 "state" -push → yhteinen avain (käyttöliittymä kääntää)
STATUS_OSP = {0: "standby", 1: "call", 2: "no_connector", 3: "connecting", 4: "modem_init", 5: "modem_off",
              6: "modem_mismatch", 7: "modem_fw"}
STATE_OSB = {1: "hw_error", 2: "tx", 3: "cwid", 4: "bclo", 5: "rx", 9: "ap", 11: "no_inet", 14: "special",
             15: "connecting", 16: "connected", 17: "rx_ignore"}


class AuthError(Exception):
    pass


class BusyError(Exception):
    """Toinen istunto (esim. selaimen web-liittymä) otti laitteen."""


def valid_host(host: str) -> str:
    h = str(host or "").strip()
    h = re.sub(r"^https?://", "", h, flags=re.I).rstrip("/")
    if not h or not HOST_RE.match(h):
        raise ValueError(tr("Virheellinen osoite: {x}", x=host))
    return h


def digest(token: str, password: str) -> str:
    """SharkRF:n kirjautumisprotokolla vaatii SHA256(token + salasana); salasanaa ei tallenneta tiivisteenä."""
    return hashlib.sha256((str(token) + password).encode("utf-8")).hexdigest()


def sms_hex(text: str) -> str:
    return str(text).encode("utf-16-be").hex()


def sms_text(hexmsg: str) -> str:
    try:
        return bytes.fromhex(str(hexmsg or "")).decode("utf-16-be", "replace").rstrip("\x00")
    except ValueError:
        return ""


def call_mode(t: int, osb: bool) -> str:
    if osb:
        for bit, name in ((11, "DMR"), (12, "C4FM"), (13, "D-STAR"), (14, "NXDN"), (15, "P25"), (16, "POCSAG")):
            if t >> bit & 1:
                return name
        return ""
    for bit, name in ((10, "DMR"), (11, "C4FM"), (12, "D-STAR")):
        if t >> bit & 1:
            return name
    return ""


def call_flags(t: int, osb: bool) -> dict:
    """Puhelutyypin bitit (molemmissa malleissa samat alimmat 7 bittiä)."""
    return {"data": bool(t & 1), "from_modem": bool(t >> 1 & 1), "private": bool(t >> 2 & 1), "start": bool(t >> 3 & 1),
            "late": bool(t >> 4 & 1), "timeout": bool(t >> 5 & 1), "ts": 2 if t >> 6 & 1 else 1,
            "mode": call_mode(t, osb)}


def normalize_cfg(new: dict | None) -> dict:
    devs = []
    for d in ((new or {}).get("devices") or [])[:MAX_DEVICES]:
        if not isinstance(d, dict) or not d.get("id") or not d.get("host"):
            continue
        devs.append({"id": str(d["id"])[:16], "name": str(d.get("name") or "")[:40], "host": str(d["host"])[:260],
                     "password": str(d.get("password") or ""), **({"password_store": "keyring"}
                                                                    if d.get("password_store") == "keyring" else {})})
    return {"devices": devs}


class Device:
    def __init__(self, mgr: "OpenSpot", cfg: dict):
        self.mgr = mgr
        self.cfg = cfg
        self.id = cfg["id"]
        self.task: asyncio.Task | None = None
        self.wake = asyncio.Event()
        self.session: aiohttp.ClientSession | None = None
        self.jwt = ""
        self.ws = None
        self.req_id = random.randint(1, 60000)
        self.pending: dict[int, asyncio.Future] = {}
        self.open_calls: dict[str, dict] = {}
        self.auth_fails: list[float] = []
        self.paused = False
        self.last_rx = None
        self.st = self._empty()

    def _empty(self) -> dict:
        return {"kind": "", "model": "", "fw": "", "online": False, "error": None, "paused": None, "connector": None,
                "connector_name": "", "connected_to": "", "server": "", "status": "", "modem_mode": "",
                "rssi": None, "ber": None, "batt": None, "wifi": None, "profiles": [], "active_cp": None, "slots": [],
                "talking": None, "calls": [], "sms": [], "sms_tx": None, "since": None,
                "aprs": [], "aprs_call": "", "pocsag": [], "pocsag_freq": None, "pocsag_state": None, "dapnet": None, "restore": None}

    # ---------- yhteiset ----------
    @property
    def host(self) -> str:
        return self.cfg["host"]

    def password(self) -> str:
        if self.cfg.get("password_store") == "keyring":
            return secret_store.get(f"openspot_{self.id}") or ""
        return self.cfg.get("password") or ""

    def changed(self):
        self.mgr.mon.dirty = True

    def set(self, **kw):
        if any(self.st.get(k) != v for k, v in kw.items()):
            self.st.update(kw)
            self.changed()

    def snapshot(self) -> dict:
        return {"id": self.id, "name": self.cfg.get("name") or "", "host": self.host, **self.st}

    def start(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.run())

    async def stop(self):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self.task = None

    def reconnect(self):
        self.paused = False
        self.auth_fails.clear()
        self.set(paused=None, error=None)
        self.wake.set()
        if self.ws is not None and not self.ws.closed:
            asyncio.create_task(self.ws.close())

    async def run(self):
        delay = 5.0
        while True:
            if self.paused:
                self.wake.clear()
                await self.wake.wait()
                continue
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=HTTP_TIMEOUT)) as s:
                    self.session = s
                    kind = await self.detect()
                    self.set(kind=kind)
                    await self.login()
                    delay = 5.0
                    if kind == "osb":
                        await self.run_osb()
                    else:
                        await self.run_osp()
            except asyncio.CancelledError:
                raise
            except BusyError:
                self.paused = True
                self.set(online=False, paused="busy", talking=None,
                         error=tr("Laitteen web-liittymä tai toinen ohjelma otti yhteyden. Yhdistä uudelleen, kun se on suljettu."))
                continue
            except AuthError as e:
                self.paused = True
                self.set(online=False, paused="auth", talking=None, error=str(e))
                continue
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, KeyError, TypeError) as e:
                msg = str(e) or e.__class__.__name__
                self.set(online=False, talking=None, error=tr("Ei yhteyttä laitteeseen {h}: {e}", h=self.host, e=msg))
            finally:
                self.session = None
                self.ws = None
                for f in self.pending.values():
                    if not f.done():
                        f.cancel()
                self.pending.clear()
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), delay)
            except asyncio.TimeoutError:
                pass
            delay = min(delay * 2, 300.0)

    async def detect(self) -> str:
        """openSPOT3 (ja uudemmat) vastaa /check-osoitteeseen, 1. sukupolvi gettok.cgi:hin."""
        try:
            async with self.session.get(f"http://{self.host}/check", timeout=TO) as r:
                if r.status == 200:
                    j = await r.json(content_type=None)
                    if isinstance(j, dict) and j.get("product"):
                        self.set(model=str(j["product"])[:40])
                        return "osb"
        except (aiohttp.ClientError, ValueError, json.JSONDecodeError):
            pass
        async with self.session.get(f"http://{self.host}/gettok.cgi", timeout=TO) as r:
            if r.status != 200:
                raise ValueError(tr("Laite ei vastaa kuin openSPOT (HTTP {s})", s=r.status))
            await r.json(content_type=None)
        self.set(model="openSPOT")
        return "osp"

    async def login(self):
        pw = self.password()
        osb = self.st["kind"] == "osb"
        base = f"http://{self.host}/"
        tok_url, login_url = (base + "gettok", base + "login") if osb else (base + "gettok.cgi", base + "login.cgi")
        async with self.session.get(tok_url, timeout=TO) as r:
            r.raise_for_status()
            token = (await r.json(content_type=None))["token"]
        async with self.session.post(login_url, timeout=TO, json={"token": token, "digest": digest(token, pw)}) as r:
            if r.status in (401, 403):
                raise AuthError(tr("Väärä salasana laitteelle {h}", h=self.host))
            r.raise_for_status()
            self.jwt = (await r.json(content_type=None))["jwt"]

    def _bad_auth(self):
        now = time.time()
        self.auth_fails = [t for t in self.auth_fails if now - t < 300] + [now]
        if len(self.auth_fails) >= 3:
            raise BusyError()

    def add_call(self, key: str, src: str, dst: str, t: int, osb: bool, ts: float | None = None):
        f = call_flags(t, osb)
        if f["start"]:
            c = {"t": ts or time.time(), "src": src, "dst": dst, "ts": f["ts"], "private": f["private"], "data": f["data"],
                 "from_modem": f["from_modem"], "mode": f["mode"], "dur": None, "ber": None, "rssi": None, "loss": None, "ta": ""}
            self.open_calls[key] = c
            if src.isdigit() and 6 <= len(src) <= 8:
                self.mgr.lookup(c)
            self.st["calls"].insert(0, c)
            del self.st["calls"][CALLS_MAX:]
            self.st["talking"] = c
        else:
            c = self.open_calls.pop(key, None)
            if c is not None:
                c["dur"] = round(time.time() - c["t"], 1)
                c["timeout"] = f["timeout"]
            if self.st["talking"] is c or c is None:
                self.st["talking"] = None
        self.changed()
        return self.open_calls.get(key) or c

    def add_sms(self, src, dst, text, from_modem, group=False):
        now = time.time()
        for m in self.st["sms"][:5]:
            if m["src"] == src and m["dst"] == dst and m["text"] == text and now - m["t"] < 15:
                return
        self.st["sms"].insert(0, {"t": now, "src": src, "dst": dst, "text": text[:256], "from_modem": bool(from_modem),
                                  "group": bool(group)})
        del self.st["sms"][SMS_MAX:]
        self.changed()

    # ---------- openSPOT 1 (HTTP) ----------
    async def osp(self, cgi: str, data: dict | None = None):
        url = f"http://{self.host}/{cgi}.cgi"
        hdr = {"Authorization": f"Bearer {self.jwt}"}
        req = self.session.get(url, headers=hdr, timeout=TO) if data is None else self.session.post(url, headers=hdr, json=data, timeout=TO)
        async with req as r:
            if r.status == 403:
                self._bad_auth()
                await self.login()
                return await self.osp(cgi, data)
            if r.status == 400:
                raise ValueError(tr("Laite hylkäsi pyynnön ({c}).", c=cgi))
            r.raise_for_status()
            return await r.json(content_type=None)

    async def run_osp(self):
        info = await self.osp("info")
        self.set(fw=f"{info.get('swver', '')}-{info.get('subver', '')}".strip("-"), online=True, error=None, since=time.time())
        last_slow = last_sms = 0.0
        while True:
            now = time.time()
            if now - last_slow >= SLOW_SECS:
                last_slow = now
                cp = await self.osp("cpsettings")
                mm = await self.osp("modemmode")
                self.set(profiles=[str(n) for n in cp.get("cp_names") or []], active_cp=cp.get("active_cp"),
                         modem_mode=MODES_OSP.get(mm.get("mode"), ""))
            s = await self.osp("status")
            self.osp_status(s)
            if self.st["modem_mode"] == "DMR" and now - last_sms >= SMS_POLL_SECS:
                last_sms = now
                try:
                    m = await self.osp("status-dmrsms")
                    key = (m.get("rx_msg_srcid"), m.get("rx_msg_dstid"), m.get("rx_msg"))
                    if m.get("rx_msg_valid") and key != self.last_rx:     # sama viesti pysyy voimassa → lisätään kerran
                        self.last_rx = key
                        self.add_sms(str(m.get("rx_msg_srcid", "")), str(m.get("rx_msg_dstid", "")), sms_text(m.get("rx_msg")),
                                     m.get("rx_msg_from_modem"), m.get("rx_msg_calltype") == 1)
                    tx = "sending" if m.get("send_ongoing") else "ok" if m.get("send_success") else "fail" if m.get("send_fail") else None
                    if self.st["sms_tx"] in ("sending",) and tx:
                        self.set(sms_tx=tx)
                except ValueError:
                    pass
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), POLL_SECS)
            except asyncio.TimeoutError:
                pass
            if self.paused:
                return

    def osp_status(self, s: dict):
        rssi = [v for v in (s.get("rssi_tc0_values_dbm") or []) + (s.get("rssi_tc1_values_dbm") or []) if v]
        bits = sum(s.get("ber_tc0_values") or []) + sum(s.get("ber_tc1_values") or [])
        conn = s.get("connector")
        upd = {"status": STATUS_OSP.get(s.get("status"), ""), "connector": conn, "connector_name": CONNECTORS_OSP.get(conn, ""),
               "connected_to": str(s.get("connected_to") or ""), "online": True, "error": None}
        if rssi:
            upd["rssi"] = round(sum(rssi) / len(rssi))
        if rssi or bits:
            upd["ber"] = bits
        self.set(**upd)
        for item in s.get("callinfo") or []:
            if isinstance(item, list) and len(item) >= 3:
                dst, src, t = str(item[0]), str(item[1]), int(item[2])
                c = self.add_call(f"{src}>{dst}", src, dst, t, False)
                if c is not None and rssi and c.get("from_modem"):
                    c["rssi"] = upd["rssi"]

    # ---------- openSPOT3 (WebSocket) ----------
    async def osb(self, typ: str, cgi: str, data: dict | None = None, timeout: float = 10.0):
        if self.ws is None or self.ws.closed:
            raise ConnectionError(tr("Ei yhteyttä laitteeseen {h}", h=self.host))
        self.req_id = self.req_id % 65535 + 1
        rid = self.req_id
        fut = asyncio.get_running_loop().create_future()
        self.pending[rid] = fut
        await self.ws.send_str(json.dumps({"type": typ, "cgi": cgi, "id": rid, "data": json.dumps(data or {})}))
        try:
            msg = await asyncio.wait_for(fut, timeout)
        finally:
            self.pending.pop(rid, None)
        if msg.get("code", 200) != 200:
            raise ValueError(tr("Laite hylkäsi pyynnön ({c}, {n}).", c=cgi, n=msg.get("code")))
        return msg.get("resp") or {}

    async def run_osb(self):
        async with self.session.ws_connect(f"ws://{self.host}/{self.jwt}", protocols=("openspot3", "openspot4", "openspot2"),
                                           heartbeat=30) as ws:
            self.ws = ws
            self.set(online=True, error=None, since=time.time())
            init = asyncio.create_task(self.osb_init())
            try:
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        try:
                            self.osb_msg(json.loads(msg.data))
                        except (ValueError, TypeError, KeyError, AttributeError) as e:
                            log.debug("openSPOT3-viesti: %s", e)
                    elif msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
            finally:
                init.cancel()
            if ws.close_code == 4000:
                raise BusyError()
            if self.paused:
                return
            raise ConnectionError(tr("Yhteys katkesi (koodi {c})", c=ws.close_code))

    async def osb_init(self):
        try:
            info = await self.osb("get", "info")
            self.set(fw=str(info.get("frwver") or ""))
            cp = await self.osb("get", "cpsettings")
            self.set(profiles=[str(n) for n in cp.get("cp_names") or []], active_cp=cp.get("active_cp"))
            c = await self.osb("get", "connector")
            self.osb_connector(c.get("connector"))
            try:
                a = await self.osb("get", "aprssettings")       # vain kutsu (ei salasanaa asetuksissa)
                self.set(aprs_call=str(a.get("callsign") or "").upper())
            except ValueError:
                pass
            try:
                pz = await self.osb("get", "pocsagsettings")     # vain taajuus näytettäväksi
                self.set(pocsag_freq=pz.get("freq"))
            except ValueError:
                pass
            try:
                q = await self.osb("post", "quickcall", {})
                self.set(slots=[s for s in q.get("slots") or [] if isinstance(s, list) and s and s[0]])
            except ValueError:
                self.set(slots=[])
        except (asyncio.TimeoutError, ValueError, ConnectionError, asyncio.CancelledError):
            pass

    def osb_connector(self, cid):
        self.set(connector=cid, connector_name=CONNECTORS_OSB.get(cid, ""))

    def osb_msg(self, m: dict):
        t = m.get("type")
        if t == "resp":
            f = self.pending.get(m.get("id"))
            if f is not None and not f.done():
                f.set_result(m)
        elif t == "status":
            s = m.get("status") or {}
            rssi = [v for v in s.get("rssi_values_dbm") or [] if v]
            if rssi:
                self.set(rssi=round(sum(rssi) / len(rssi)))
        elif t == "state":
            self.set(status=STATE_OSB.get(m.get("state"), ""))
        elif t == "connectedto":
            self.set(connected_to=str(m.get("to") or ""), server=str(m.get("server") or ""))
        elif t == "connector":
            self.osb_connector(m.get("id"))
        elif t == "modemmode":
            self.set(modem_mode=MODES_OSB.get(m.get("mode"), ""))
        elif t == "batt":
            self.set(batt={"percent": m.get("percent"), "state": m.get("state"), "mv": m.get("mv"),
                           "remaining_min": m.get("remaining_min")})
        elif t == "wifirssi":
            self.set(wifi=m.get("rssi"))
        elif t == "info":
            self.set(fw=str((m.get("info") or {}).get("frwver") or self.st["fw"]))
        elif t == "calllog":
            et = int(m.get("entrytype") or 0)
            if et >> 7 & 1 or et >> 8 & 1:              # puheilmoitukset ja kaikuvastaukset pois
                return
            c = self.add_call(str(m.get("id")), str(m.get("src") or ""), str(m.get("dst") or ""), et, True)
            if c is not None and not call_flags(et, True)["start"]:
                for k in ("ber", "loss"):
                    v = m.get(k)
                    c[k] = None if v is None or v < 0 else round(float(v), 1)
                c["rssi"] = m.get("rssi") or c.get("rssi")
                if m.get("duration") is not None:
                    c["dur"] = round(float(m["duration"]), 1)
        elif t == "callupdate":
            c = self.open_calls.get(str(m.get("id")))
            if c is not None and m.get("rssi"):
                c["rssi"] = m["rssi"]
                self.set(rssi=m["rssi"])
        elif t == "ta":
            c = self.open_calls.get(str(m.get("id")))
            if c is not None:
                c["ta"] = str(m.get("ta") or m.get("msg") or "")[:40]
                self.changed()
        elif t == "rxsms":
            self.add_sms(str(m.get("srcid", "")), str(m.get("dstid", "")), sms_text(m.get("msg")), m.get("frommodem"),
                         m.get("calltype") == 1)
        elif t == "txsms":
            self.set(sms_tx={0: "sending", 1: "ok", 2: "fail"}.get(m.get("status"), self.st["sms_tx"]))
        elif t == "aprsmsgqueue":
            for x in m.get("queue") or []:
                self.add_aprs(x)
        elif t == "aprsmsg":
            self.add_aprs(m.get("msg") or {})
        elif t == "aprstxmsgwaitack":
            self.add_aprs(m.get("msg") or {}, "wait")
        elif t in ("aprstxmsggotack", "aprstxmsgtimeout", "aprstxmsgcancel"):
            self.aprs_state(str(m.get("id")), {"aprstxmsggotack": "ack", "aprstxmsgtimeout": "timeout"}.get(t, "cancel"))
        elif t == "pocsagmsgqueue":
            for x in m.get("queue") or []:
                self.add_pocsag(x)
        elif t == "pocsagqueuedmsg":
            self.add_pocsag(m.get("msg") or {})
        elif t in ("pocsagmsgsent", "pocsagmsgtimeout"):
            for x in self.st["pocsag"]:
                if x["id"] == str(m.get("id")):
                    x["state"] = "sent" if t == "pocsagmsgsent" else "timeout"
            self.changed()
        elif t == "pocsagstate":
            self.set(pocsag_state={"state": m.get("state"), "sec": m.get("sec")})
        elif t == "dapnetbgstate":
            self.set(dapnet=m.get("state"))

    def add_aprs(self, x: dict, state: str | None = None):
        """openSPOT3:n APRS-jonon viesti (saapunut tai lähetetty)."""
        if not isinstance(x, dict) or not x.get("callsign"):
            return
        mid = str(x.get("id"))
        out = bool(x.get("is_outbound"))
        cur = next((a for a in self.st["aprs"] if a["id"] == mid and a["out"] == out), None)
        if cur is None:
            cur = {"id": mid, "t": float(x.get("ts") or time.time()), "call": str(x["callsign"]).upper()[:9],
                   "text": str(x.get("msg") or "")[:APRS_TEXT_MAX], "out": out, "unconfirmed": bool(x.get("is_unconfirmed")),
                   "state": "queued" if out else "rx"}
            self.st["aprs"].insert(0, cur)
            self.st["aprs"].sort(key=lambda a: -a["t"])
            del self.st["aprs"][APRS_MAX:]
        if state:
            cur["state"] = state
        self.changed()

    def aprs_state(self, mid: str, state: str):
        for a in self.st["aprs"]:
            if a["out"] and a["id"] == mid:
                a["state"] = state
        self.changed()

    def add_pocsag(self, x: dict):
        if not isinstance(x, dict):
            return
        mid = str(x.get("id"))
        if any(p["id"] == mid for p in self.st["pocsag"]):
            return
        self.st["pocsag"].insert(0, {"id": mid, "t": float(x.get("ts") or time.time()), "ric": x.get("ric"),
                                     "text": str(x.get("msg") or "")[:POCSAG_TEXT_MAX], "alert": bool(x.get("alert")),
                                     "state": "queued"})
        del self.st["pocsag"][POCSAG_MAX:]
        self.changed()

    # ---------- toiminnot ----------
    def _need_online(self):
        if not self.st["online"]:
            raise ValueError(tr("Laite {h} ei ole yhteydessä.", h=self.host))

    async def quickcall(self, tg: int, ts: int = 1, private: bool = False):
        self._need_online()
        if not 1 <= tg <= 16777215:
            raise ValueError(tr("Virheellinen puheryhmä: {x}", x=tg))
        ch = 1 if ts == 2 else 0
        if self.st["kind"] == "osb":
            await self.osb("post", "quickcall", {"dst_id": tg, "private_call": int(private), "tdma_channel": ch})
        else:
            await self.osp("quickcall", {"dst_id": tg, "call_type": int(private), "tdma_channel": ch})

    async def set_profile(self, n: int):
        self._need_online()
        if not 0 <= n < max(1, len(self.st["profiles"])):
            raise ValueError(tr("Virheellinen profiili: {x}", x=n))
        if self.st["kind"] == "osb":
            await self.osb("post", "cpsettings", {"active_cp": n})
        else:
            await self.osp("cpsettings", {"active_cp": n})
        self.set(active_cp=n, online=False, error=tr("Laite käynnistyy uudelleen profiililla {n}…", n=n + 1))

    async def send_sms(self, dst: int, text: str, group: bool = False, to_radio: bool = False):
        self._need_online()
        text = " ".join(str(text or "").split())
        limit = SMS_MAX_OSB if self.st["kind"] == "osb" else SMS_MAX_OSP
        if not text:
            raise ValueError(tr("Viesti on tyhjä."))
        if len(text.encode("utf-16-be")) // 2 > limit:
            raise ValueError(tr("Viesti on liian pitkä (enintään {n} merkkiä).", n=limit))
        if not 1 <= dst <= 16777215:
            raise ValueError(tr("Virheellinen DMR ID: {x}", x=dst))
        if self.st["modem_mode"] and self.st["modem_mode"] != "DMR":
            raise ValueError(tr("Tekstiviestit toimivat vain, kun laite on DMR-tilassa."))
        q = {"only_save": 0, "send_dstid": dst, "send_calltype": 1 if group else 0, "send_format": 0, "send_tdma_channel": 0,
             "send_to_modem": 1 if to_radio else 0, "send_msg": sms_hex(text)}
        self.set(sms_tx="sending")
        try:
            if self.st["kind"] == "osb":
                await self.osb("post", "dmrsms", q)
            else:
                await self.osp("status-dmrsms", q)
        except Exception:
            self.set(sms_tx=None)
            raise
        self.st["sms"].insert(0, {"t": time.time(), "src": "", "dst": str(dst), "text": text, "from_modem": False,
                                  "group": bool(group), "sent": True})
        del self.st["sms"][SMS_MAX:]
        self.changed()

    def _need_osb(self):
        self._need_online()
        if self.st["kind"] != "osb":
            raise ValueError(tr("Tämä toiminto on vain openSPOT3:ssa."))

    async def send_aprs(self, to: str, text: str):
        """APRS-viesti openSPOT3:n oman APRS-IS-yhteyden kautta (laite kuittaa ja uusii itse)."""
        self._need_osb()
        to = str(to or "").strip().upper()
        text = " ".join(str(text or "").split())
        if not CALL_RE.match(to):
            raise ValueError(tr("Virheellinen kutsu: {x}", x=to))
        if not text:
            raise ValueError(tr("Viesti on tyhjä."))
        if len(text) > APRS_TEXT_MAX:
            raise ValueError(tr("Viesti on liian pitkä (enintään {n} merkkiä).", n=APRS_TEXT_MAX))
        r = await self.osb("post", "aprsmsgsend", {"addressee": to, "msg": text, "send_unconfirmed": 0, "send_cancel": 0})
        if int(r.get("id", -1)) < 0:
            raise ValueError(tr("Laite ei lisännyt viestiä jonoon (onko APRS-yhteys käytössä?)."))
        self.add_aprs({"id": r.get("id"), "is_outbound": 1, "callsign": to, "msg": text, "ts": time.time()})

    async def send_pocsag(self, ric: int, text: str, alert: bool = False):
        """POCSAG-hakulaiteviesti openSPOT3:n omalla lähettimellä (laitteen POCSAG-taajuudella)."""
        self._need_osb()
        text = " ".join(str(text or "").split())
        if not 1 <= ric <= 2097151:
            raise ValueError(tr("Virheellinen RIC: {x}", x=ric))
        if not text and not alert:
            raise ValueError(tr("Viesti on tyhjä."))
        if len(text) > POCSAG_TEXT_MAX:
            raise ValueError(tr("Viesti on liian pitkä (enintään {n} merkkiä).", n=POCSAG_TEXT_MAX))
        r = await self.osb("post", "pocsagmsg", {"dst_ric": ric, "msg": text, "alert_type": (2 if text else 1) if alert else 0})
        if int(r.get("add_result") or 0) != 1:
            raise ValueError(tr("Laite ei lisännyt viestiä jonoon."))

    async def restore(self, profile: int, data: bytes):
        """Varmuuskopion palautus openSPOT3:n muuhun kuin aktiiviseen profiiliin (config-import paloina)."""
        self._need_osb()
        n_prof = len(self.st["profiles"])
        if not 0 <= profile < n_prof:
            raise ValueError(tr("Virheellinen profiili: {x}", x=profile + 1))
        if profile == self.st["active_cp"]:
            raise ValueError(tr("Käytössä olevaan profiiliin ei palauteta. Valitse toinen profiili."))
        if not data or len(data) > CFG_MAX_BYTES:
            raise ValueError(tr("Tiedosto ei ole openSPOTin asetusprofiili."))
        crc = f"{zlib.crc32(data) & 0xFFFFFFFF:08x}"
        info = await self.osb("post", "config-import", {})
        size = int(info.get("chunk_size") or 0)
        if size < 2:
            raise ValueError(tr("Laite ei hyväksynyt palautusta."))
        hx = data.hex()
        chunks = [hx[i:i + size] for i in range(0, len(hx), size)]
        self.set(restore={"profile": profile, "done": 0, "total": len(chunks)})
        try:
            st = None
            for i, ch in enumerate(chunks):
                r = await self.osb("post", "config-import", {"profile_nr": profile, "config_size": len(data), "config_crc": crc,
                                                              "chunk_nr": i, "chunk": ch}, timeout=20)
                st = int(r.get("status") or 0)
                self.set(restore={"profile": profile, "done": i + 1, "total": len(chunks)})
                if st >= 3:
                    raise ValueError(tr(IMPORT_STATUS.get(st, IMPORT_STATUS[6])))
            if st != 2:
                raise ValueError(tr(IMPORT_STATUS[6]))
        finally:
            self.set(restore=None)
        cp = await self.osb("get", "cpsettings")
        self.set(profiles=[str(n) for n in cp.get("cp_names") or []], active_cp=cp.get("active_cp"))

    async def backup(self) -> bytes:
        """Aktiivisen asetusprofiilin varmuuskopio (ilman salasanoja) laitteen omassa vientimuodossa."""
        self._need_online()
        osb = self.st["kind"] == "osb"
        q0 = {"profile_nr": self.st["active_cp"] or 0, "passinc": 0} if osb else {}
        first = await (self.osb("post", "config-export", {**q0, "chunk_nr": 0}) if osb else self.osp("config-export", {"chunk_nr": 0}))
        n = int(first.get("chunk_count") or 0)
        size = int(first.get("config_size") or 0)
        if not n or not size or n > 256:
            raise ValueError(tr("Laite ei palauttanut asetuksia."))
        parts = [first.get("chunk") or ""]
        for i in range(1, n):
            r = await (self.osb("post", "config-export", {**q0, "chunk_nr": i}) if osb else self.osp("config-export", {"chunk_nr": i}))
            parts.append(r.get("chunk") or "")
        data = bytes.fromhex("".join(parts))
        if len(data) < size:
            raise ValueError(tr("Varmuuskopio jäi vajaaksi."))
        return data[:size]


class DemoDevice(Device):
    """Demotila: kuviteltu openSPOT3, jossa puheluita ja viesti."""
    CALLS = [("OH2ABC", "91"), ("OH3XYZ", "244"), ("SM5DEF", "240"), ("OH7GHI", "2441"), ("DL1JKL", "262")]

    def __init__(self, mgr):
        super().__init__(mgr, {"id": "demo", "name": "openSPOT3 (demo)", "host": "openspot3.local"})
        self.st.update(kind="osb", model="SRF-OSB-1.0", fw="0068", online=True, connector=2, connector_name="Homebrew/MMDVM",
                       connected_to="TG 244", server="2442.master.brandmeister.network", status="connected", modem_mode="DMR",
                       rssi=-61, batt={"percent": 82, "state": 0, "mv": 3980, "remaining_min": 410}, wifi=-58,
                       profiles=["BrandMeister", "FCS", "YSF", "", ""], active_cp=0, slots=[[91, 0, 0], [244, 0, 0], [2441, 0, 0]],
                       since=time.time() - 3600, aprs_call="OH2ABC-5", dapnet=3, pocsag_freq=439987500, pocsag_state={"state": 0, "sec": 0})
        self.st["aprs"].append({"id": "41", "t": time.time() - 900, "call": "OH3XYZ-7", "text": "Moi, QRV 145.500?", "out": False,
                                "unconfirmed": False, "state": "rx"})
        self.st["sms"].append({"t": time.time() - 600, "src": "2440123", "dst": "2441234", "text": "Hei, kuuluu hyvin!",
                               "from_modem": False, "group": False})

    async def run(self):
        i = 0
        while True:
            src, tg = self.CALLS[i % len(self.CALLS)]
            i += 1
            key = f"d{i}"
            c = self.add_call(key, src, tg, (1 << 11) | (1 << 3) | (1 << 6 if i % 2 else 0), True)
            c["ta"] = f"{src} demo"
            await asyncio.sleep(random.uniform(4, 9))
            c = self.add_call(key, src, tg, 1 << 11, True)
            c.update(ber=round(random.uniform(0, 1.5), 1), rssi=random.randint(-90, -55), loss=0.0)
            await asyncio.sleep(random.uniform(6, 15))

    async def quickcall(self, tg, ts=1, private=False):
        self.set(connected_to=f"TG {tg}")

    async def set_profile(self, n):
        self.set(active_cp=n)

    async def send_sms(self, dst, text, group=False, to_radio=False):
        self.st["sms"].insert(0, {"t": time.time(), "src": "", "dst": str(dst), "text": text, "from_modem": False,
                                  "group": group, "sent": True})
        self.set(sms_tx="ok")

    async def backup(self) -> bytes:
        return b"DEMO"

    async def send_aprs(self, to, text):
        self._need_osb()
        self.add_aprs({"id": str(random.randint(100, 999)), "is_outbound": 1, "callsign": str(to).upper(), "msg": text, "ts": time.time()})
        mid = self.st["aprs"][0]["id"]

        async def ack():
            await asyncio.sleep(3)
            self.aprs_state(mid, "ack")
        asyncio.create_task(ack())

    async def send_pocsag(self, ric, text, alert=False):
        self._need_osb()
        self.add_pocsag({"id": secrets.token_hex(8), "ric": ric, "msg": text, "alert": int(alert), "ts": time.time()})
        mid = self.st["pocsag"][0]["id"]

        async def sent():
            await asyncio.sleep(4)
            self.osb_msg({"type": "pocsagmsgsent", "id": mid})
        asyncio.create_task(sent())

    async def restore(self, profile, data):
        self._need_osb()
        if profile == self.st["active_cp"] or not 0 <= profile < len(self.st["profiles"]):
            raise ValueError(tr("Käytössä olevaan profiiliin ei palauteta. Valitse toinen profiili."))
        self.st["profiles"][profile] = self.st["profiles"][profile] or "Palautettu"
        self.changed()


class OpenSpot:
    def __init__(self, mon, demo: bool = False):
        self.mon = mon
        self.demo = demo
        self.devices: dict[str, Device] = {}
        self.started = False
        self.names: dict[str, str] = {}          # DMR ID → kutsu (BrandMeisterin rekisteri, välimuisti)
        self.pending: dict[str, list[dict]] = {}

    def lookup(self, c: dict):
        """Puhelun lähettäjän DMR ID:lle kutsu BrandMeisterin rekisteristä (taustalla, kerran ID:tä kohden)."""
        did = str(c.get("src") or "")
        if did in self.names:
            c["call"] = self.names[did]
            return
        api = getattr(self.mon, "api", None)
        if api is None or self.demo:
            return
        if did in self.pending:
            self.pending[did].append(c)
            return
        self.pending[did] = [c]

        async def run():
            call = ""
            try:
                r = await api.registry(int(did))
                r = r[0] if isinstance(r, list) and r else r
                call = str((r or {}).get("Call") or "").upper()[:12] if isinstance(r, dict) else ""
            except Exception as e:  # noqa: BLE001
                log.debug("DMR ID %s: %s", did, e)
            if len(self.names) > 2000:
                self.names.clear()
            self.names[did] = call
            for x in self.pending.pop(did, []):
                x["call"] = call
            self.mon.dirty = True
        asyncio.create_task(run())

    @property
    def cfg(self) -> dict:
        c = self.mon.cfg.get("openspot")
        if not isinstance(c, dict):
            c = self.mon.cfg["openspot"] = {"devices": []}
        return c

    def snapshot(self) -> dict:
        return {"devices": [d.snapshot() for d in self.devices.values()], "max": MAX_DEVICES}

    async def run(self):
        self.started = True
        if self.demo and not self.cfg["devices"]:
            d = DemoDevice(self)
            self.devices[d.id] = d
            d.start()
        self.sync()
        while True:
            await asyncio.sleep(3600)

    def sync(self):
        """Käynnistää / pysäyttää laitteet asetusten mukaan."""
        if not self.started:
            return
        want = {d["id"]: d for d in self.cfg["devices"]}
        for did in list(self.devices):
            if did == "demo" and not want:
                continue
            dev = self.devices[did]
            if did not in want or want[did]["host"] != dev.cfg["host"]:
                asyncio.create_task(dev.stop())
                del self.devices[did]
        for did, c in want.items():
            if did in self.devices:
                self.devices[did].cfg = c
            else:
                dev = Device(self, c)
                self.devices[did] = dev
                dev.start()
        self.mon.dirty = True

    def get(self, did: str) -> Device:
        dev = self.devices.get(str(did or ""))
        if dev is None:
            raise ValueError(tr("Laitetta ei löydy."))
        return dev

    def save_device(self, body: dict) -> str:
        host = valid_host(body.get("host"))
        name = " ".join(str(body.get("name") or "").split())[:40]
        devs = self.cfg["devices"]
        did = str(body.get("id") or "")
        cur = next((d for d in devs if d["id"] == did), None) if did else None
        if cur is None:
            if len(devs) >= MAX_DEVICES:
                raise ValueError(tr("Enintään {n} laitetta.", n=MAX_DEVICES))
            did = secrets.token_hex(4)
            cur = {"id": did, "name": "", "host": host, "password": ""}
            devs.append(cur)
        cur.update(name=name, host=host)
        pw = str(body.get("password") or "")
        if pw or body.get("clear_password"):
            secret_store.save_field(cur, "password", f"openspot_{did}", pw)
        self.mon.save_config()
        dev = self.devices.get(did)
        if dev is not None and dev.cfg is not cur:
            dev.cfg = cur
        if dev is not None:
            dev.reconnect()
        self.sync()
        return did

    def remove_device(self, did: str):
        devs = self.cfg["devices"]
        self.cfg["devices"] = [d for d in devs if d["id"] != did]
        secret_store.delete(f"openspot_{did}")
        self.mon.save_config()
        self.sync()

    def public(self) -> dict:
        return {"devices": [{"id": d["id"], "name": d.get("name") or "", "host": d["host"],
                             "has_password": bool(d.get("password") or d.get("password_store") == "keyring")}
                            for d in self.cfg["devices"]]}
