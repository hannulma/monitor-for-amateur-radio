"""Web Push -ilmoitukset kotiruudun sovellukseen ja selaimiin (iPad, iPhone, Android, työpöytä).

Toteutus ilman lisäriippuvuuksia (cryptography on jo mukana):
- VAPID (RFC 8292): oma EC P-256 -avainpari config-kansiossa, ES256-allekirjoitettu JWT jokaiseen lähetykseen.
- Sisällön salaus (RFC 8291, aes128gcm / RFC 8188): ilmoituksen teksti salataan laitteen avaimella, joten
  välittävä palvelu (Applen, Googlen tai Mozillan push-palvelu) ei näe sisältöä.

Lähetettävät ilmoitukset ovat samat kuin selaimen työpöytäilmoitukset: hälytykset (kaverit, laitteet, palvelut,
Winlink, radiosää …) ja saapuneet APRS-viestit. Tilaukset tallennetaan push_subs.json-tiedostoon.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import struct
import time
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger("bmmonitor.push")

KEY_FILE = "push_vapid.pem"
SUBS_FILE = "push_subs.json"
MAX_SUBS = 20
SUBJECT = "https://github.com/hannulma/monitor-for-amateur-radio"
# Sallitut push-palvelut (tilauksen osoite tulee selaimelta; ei lähetetä mihin tahansa osoitteeseen)
PUSH_HOSTS = ("web.push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def b64u_dec(s: str) -> bytes:
    s = str(s or "")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def endpoint_ok(url: str) -> bool:
    """Vain tunnettujen push-palvelujen https-osoitteet (estää ohjelman käyttämisen pyyntöjen lähettämiseen muualle)."""
    try:
        u = urlsplit(str(url))
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host:
        return False
    return any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def _pub_raw(pub: ec.EllipticCurvePublicKey) -> bytes:
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def load_key(d: Path) -> ec.EllipticCurvePrivateKey:
    p = Path(d) / KEY_FILE
    if p.exists():
        k = serialization.load_pem_private_key(p.read_bytes(), None)
        if isinstance(k, ec.EllipticCurvePrivateKey):
            return k
    k = ec.generate_private_key(ec.SECP256R1())
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return k


def vapid_header(key: ec.EllipticCurvePrivateKey, endpoint: str, now: float | None = None) -> str:
    u = urlsplit(endpoint)
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": SUBJECT}
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    der = key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={b64u(_pub_raw(key.public_key()))}"


def encrypt(payload: bytes, ua_public: bytes, auth_secret: bytes, salt: bytes | None = None,
            as_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """RFC 8291: viesti salataan laitteen julkisella avaimella (p256dh) ja auth-salaisuudella."""
    as_key = as_key or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    as_public = _pub_raw(as_key.public_key())
    shared = as_key.exchange(ec.ECDH(), ua_pub)
    ikm = HKDF(hashes.SHA256(), 32, auth_secret, b"WebPush: info\x00" + ua_public + as_public).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    ct = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", 4096, len(as_public)) + as_public + ct


def decrypt(body: bytes, ua_key: ec.EllipticCurvePrivateKey, auth_secret: bytes) -> bytes:
    """Vastaanottajan puoli (testejä varten)."""
    salt, rs, idlen = body[:16], struct.unpack("!I", body[16:20])[0], body[20]
    as_public = body[21:21 + idlen]
    ct = body[21 + idlen:]
    assert rs >= 18
    ua_public = _pub_raw(ua_key.public_key())
    shared = ua_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = HKDF(hashes.SHA256(), 32, auth_secret, b"WebPush: info\x00" + ua_public + as_public).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    pt = AESGCM(cek).decrypt(nonce, ct, None)
    return pt.rstrip(b"\x00")[:-1]


def device_name(ua: str) -> str:
    ua = ua or ""
    for k, n in (("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android"), ("Macintosh", "Mac"),
                 ("Windows", "Windows"), ("Linux", "Linux")):
        if k in ua:
            return n
    return "?"


def alert_target(a: dict) -> dict:
    """Ilmoituksen napautus avaa välilehden ja osion, jossa asia näkyy."""
    if a.get("service") == "winlink-gw":
        return {"tab": "winlink", "go": "dev-wlgw"}
    if a.get("service") == "aprswait":
        return {"tab": "aprs", "go": "aprs-msgs"}
    if a.get("service") in ("aprsfollow", "aprsemg"):
        return {"tab": "aprs", "go": "aprs-cov"}
    if a.get("service") == "hf":
        return {"tab": "hf", "go": "hf-list"}
    if a.get("service") in ("rx", "gps"):
        return {"tab": "valvonta", "go": "valv-range" if a["service"] == "rx" else "valv-gps"}
    go = {"kaveri": "bm-friends", "laite_ok": "bm-devices", "laite_pois": "bm-devices"}.get(a.get("kind"))
    return {"tab": "seuranta", "go": go} if go else {"tab": ""}


class PushHub:
    """Tilaukset, lähetys ja uusien hälytysten/viestien seuranta."""

    def __init__(self, mon, d: Path):
        self.mon = mon
        self.dir = Path(d)
        self.key = None
        self.subs: list[dict] = []
        self.last_seq = None
        self.last_msg = None
        self.status = ""
        self._load()

    # --- tallennus ---
    def _load(self):
        try:
            data = json.loads((self.dir / SUBS_FILE).read_text("utf-8"))
            self.subs = [s for s in data.get("subs", []) if endpoint_ok(s.get("endpoint", ""))][:MAX_SUBS]
        except (OSError, ValueError, AttributeError):
            self.subs = []

    def _save(self):
        p = self.dir / SUBS_FILE
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps({"subs": self.subs}, ensure_ascii=False, indent=1), "utf-8")
            os.replace(tmp, p)
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass
        except OSError as e:
            log.warning("Push-tilauksia ei voitu tallentaa: %s", e)

    def public_key(self) -> str:
        if self.key is None:
            self.key = load_key(self.dir)
        return b64u(_pub_raw(self.key.public_key()))

    # --- tilaukset ---
    def subscribe(self, sub: dict, name: str, alerts: bool = True, msgs: bool = True) -> dict:
        ep = str(sub.get("endpoint") or "")
        keys = sub.get("keys") or {}
        if not endpoint_ok(ep):
            raise ValueError("tuntematon push-palvelu")
        p256, auth = b64u_dec(keys.get("p256dh", "")), b64u_dec(keys.get("auth", ""))
        if len(p256) != 65 or p256[0] != 4 or len(auth) < 16:
            raise ValueError("virheellinen tilaus")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p256)   # tarkistaa pisteen
        self.subs = [s for s in self.subs if s["endpoint"] != ep]
        if len(self.subs) >= MAX_SUBS:
            self.subs.pop(0)
        s = {"id": b64u(os.urandom(6)), "endpoint": ep, "p256dh": keys["p256dh"], "auth": keys["auth"],
             "name": str(name or "?")[:40], "created": time.time(), "alerts": bool(alerts), "msgs": bool(msgs),
             "last_ok": 0, "last_err": ""}
        self.subs.append(s)
        self._save()
        log.info("Push-ilmoitukset: uusi laite %s (%s)", s["name"], urlsplit(ep).hostname)
        return s

    def update(self, sid: str, **kw) -> bool:
        for s in self.subs:
            if s["id"] == sid:
                for k in ("alerts", "msgs"):
                    if k in kw:
                        s[k] = bool(kw[k])
                if "name" in kw:
                    s["name"] = str(kw["name"] or "?")[:40]
                self._save()
                return True
        return False

    def remove(self, sid: str = "", endpoint: str = "") -> bool:
        n = len(self.subs)
        self.subs = [s for s in self.subs if s["id"] != sid and (not endpoint or s["endpoint"] != endpoint)]
        if len(self.subs) != n:
            self._save()
            return True
        return False

    def find(self, endpoint: str) -> dict | None:
        return next((s for s in self.subs if s["endpoint"] == endpoint), None)

    def public(self) -> list[dict]:
        return [{k: s.get(k) for k in ("id", "name", "created", "alerts", "msgs", "last_ok", "last_err")}
                | {"service": (urlsplit(s["endpoint"]).hostname or "")} for s in self.subs]

    # --- lähetys ---
    async def send_one(self, session: aiohttp.ClientSession, s: dict, data: dict, ttl: int = 3600,
                       urgency: str = "normal") -> bool:
        if self.key is None:
            self.key = load_key(self.dir)
        body = encrypt(json.dumps(data, ensure_ascii=False).encode("utf-8")[:3000],
                       b64u_dec(s["p256dh"]), b64u_dec(s["auth"]))
        headers = {"TTL": str(ttl), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                   "Urgency": urgency, "Authorization": vapid_header(self.key, s["endpoint"])}
        if data.get("tag"):
            headers["Topic"] = "".join(c for c in str(data["tag"]) if c.isalnum())[:32] or "bmm"
        try:
            async with session.post(s["endpoint"], data=body, headers=headers) as r:
                if r.status in (200, 201, 202, 204):
                    s["last_ok"], s["last_err"] = time.time(), ""
                    return True
                txt = (await r.text())[:200]
                if r.status in (404, 410):          # tilaus vanhentunut / peruttu laitteella
                    log.info("Push-ilmoitukset: laite %s poistettu (HTTP %s)", s["name"], r.status)
                    self.subs = [x for x in self.subs if x is not s]
                    self._save()
                    return False
                s["last_err"] = f"HTTP {r.status} {txt}".strip()
                log.warning("Push-ilmoitus laitteelle %s epäonnistui: %s", s["name"], s["last_err"])
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
            s["last_err"] = str(e) or e.__class__.__name__
            log.warning("Push-ilmoitus laitteelle %s epäonnistui: %s", s["name"], s["last_err"])
        return False

    async def send(self, data: dict, kind: str = "alerts", only: str = "", urgency: str = "normal") -> int:
        targets = [s for s in self.subs if (s["id"] == only if only else s.get(kind, True))]
        if not targets:
            return 0
        from .messaging import ssl_context
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20),
                                         connector=aiohttp.TCPConnector(ssl=ssl_context())) as session:
            res = await asyncio.gather(*(self.send_one(session, s, data, urgency=urgency) for s in targets))
        ok = sum(1 for r in res if r)
        self._save()
        return ok

    # --- seuranta: samat ilmoitukset kuin selaimen työpöytäilmoitukset ---
    def _new_alerts(self) -> list[dict]:
        w = self.mon.watcher
        cur = w.seq
        if self.last_seq is None:
            self.last_seq = cur
            return []
        fresh = [a for a in w.alerts if a.get("seq", 0) > self.last_seq and not a.get("quiet")]
        self.last_seq = cur
        desktop = bool(self.mon.cfg.get("watch", {}).get("desktop"))
        return sorted([a for a in fresh if a.get("kind") == "palvelu" or desktop or a.get("kind") == "testi"],
                      key=lambda a: a["seq"])[-3:]

    def _new_msgs(self) -> list[dict]:
        hub = self.mon.hub
        mcfg = self.mon.cfg.get("messaging", {})
        newest = max((m["time"] for m in hub.aprs_msgs if m.get("dir") == "in"), default=0)
        if self.last_msg is None:
            self.last_msg = newest
            return []
        if not mcfg.get("notify_msgs"):
            self.last_msg = max(self.last_msg, newest)
            return []
        login = (mcfg.get("login") or "").upper()
        bases = {c.upper().split("-")[0] for c in [login, *(mcfg.get("aprs_watch") or [])] if c}
        out = [m for m in hub.aprs_msgs if m.get("dir") == "in" and not m.get("cmd") and m["time"] > self.last_msg
               and (m.get("to") or "").upper().split("-")[0] in bases and (m.get("from") or "").upper() != login
               and (m.get("from") or "").upper() != (m.get("to") or "").upper()]
        self.last_msg = max(self.last_msg, newest)
        return sorted(out, key=lambda m: m["time"])[-3:]

    async def run(self, text_of):
        """Tarkistaa 2 s välein uudet hälytykset ja viestit. text_of(alert) → (otsikko, teksti)."""
        while True:
            await asyncio.sleep(2)
            try:
                alerts, msgs = self._new_alerts(), self._new_msgs()
                if not self.subs:
                    continue
                for a in alerts:
                    title, body = text_of(a)
                    bad = a.get("kind") == "laite_pois" or a.get("level") == "bad"
                    await self.send({"title": title, "body": body, "tag": f"bm-{a['seq']}",
                                     **alert_target(a)},
                                    "alerts", urgency="high" if bad else "normal")
                for m in msgs:
                    await self.send({"title": text_of({"kind": "aprs", "from": m.get("from")})[0],
                                     "body": str(m.get("text") or "")[:160], "tag": f"aprs-{int(m['time'])}",
                                     "tab": "aprs"}, "msgs", urgency="high")
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("Push-ilmoitusten tarkistus: %s", e)
