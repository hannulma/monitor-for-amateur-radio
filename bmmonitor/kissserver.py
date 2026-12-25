"""KISS TCP -palvelin muille ohjelmille (esim. NeoAPRS), kun BM Monitor omistaa radion.

Välittää kaikki radioilta kuullut kehykset (ja ohjelman omat lähetykset) yhdistetyille asiakkaille ja lähettää
asiakkaiden kehykset ohjelman lähetysradiolla. KISS:ssä ei ole tunnistautumista, joten oletuksena kuunnellaan vain
127.0.0.1; lähiverkon salliminen on erillinen valinta. Asiakkaiden lähetyksille on raja, ettei kanava tukkeudu.
"""
from __future__ import annotations

import asyncio
import logging
import time

from .i18n import tr
from .radios import KissDecoder, kiss_frame

log = logging.getLogger("bmmonitor.kissserver")

DEFAULT_KISS_SERVER = {"enabled": False, "port": 8002, "lan": False, "rx_only": False}
TX_GAP = 2.0                 # s: asiakkaiden kehysten väli radiolla
TX_BURST = 3
MAX_CLIENTS = 8


def normalize_kiss_server(new: dict, old: dict | None = None) -> dict:
    out = {**DEFAULT_KISS_SERVER, **(old or {})}
    for k in ("enabled", "lan", "rx_only"):
        if k in new:
            out[k] = bool(new[k])
    if "port" in new:
        try:
            p = int(new["port"])
        except (TypeError, ValueError):
            raise ValueError(tr("Virheellinen portti: {x}", x=new["port"])) from None
        if not 1024 <= p <= 65535:
            raise ValueError(tr("Arvon pitää olla {a}–{b}", a=1024, b=65535))
        out["port"] = p
    return out


class KissServer:
    def __init__(self, rx):
        self.rx = rx                       # AprsRx
        self.server: asyncio.base_events.Server | None = None
        self.clients: dict[asyncio.StreamWriter, str] = {}
        self.sig: tuple | None = None
        self.tokens = float(TX_BURST)
        self.tok_at = time.time()
        self.status = {"listening": False, "error": None, "rx": 0, "tx": 0, "dropped": 0, "clients": 0, "addr": ""}

    @property
    def cfg(self) -> dict:
        return self.rx.cfg.get("kiss_server") or DEFAULT_KISS_SERVER

    async def sync(self):
        """Käynnistää, pysäyttää tai vaihtaa porttia asetusten mukaan (kutsutaan aprsrx:n silmukasta)."""
        c = self.cfg
        want = (c.get("port"), bool(c.get("lan"))) if c.get("enabled") and self.rx.cfg.get("enabled") else None
        if want == self.sig:
            return
        await self.stop()
        self.sig = want
        if want is None:
            return
        host = "0.0.0.0" if want[1] else "127.0.0.1"
        try:
            self.server = await asyncio.start_server(self._client, host, want[0])
            self.status.update(listening=True, error=None, addr=f"{host}:{want[0]}")
            log.info("KISS-palvelin kuuntelee %s:%d", host, want[0])
        except OSError as e:
            self.status.update(listening=False, addr="",
                               error=tr("Portti {p} on varattu tai ei käytettävissä ({e})", p=want[0], e=e.strerror or e))
            log.warning("KISS-palvelin: %s", e)

    async def stop(self):
        for w in list(self.clients):
            w.close()
        self.clients.clear()
        if self.server:
            self.server.close()
            try:
                await self.server.wait_closed()
            except Exception:  # noqa: BLE001
                pass
            self.server = None
        self.status.update(listening=False, clients=0, addr="")

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        peer = writer.get_extra_info("peername")
        name = f"{peer[0]}:{peer[1]}" if peer else "?"
        if len(self.clients) >= MAX_CLIENTS:
            writer.close()
            return
        self.clients[writer] = name
        self.status["clients"] = len(self.clients)
        log.info("KISS-asiakas yhdisti: %s", name)
        dec = KissDecoder()
        try:
            while True:
                data = await reader.read(4096)
                if not data:
                    break
                for fr in dec.feed(data):
                    self._from_client(fr, writer)
        except (ConnectionError, OSError):
            pass
        finally:
            self.clients.pop(writer, None)
            self.status["clients"] = len(self.clients)
            writer.close()
            log.info("KISS-asiakas katkaisi: %s", name)

    def _from_client(self, frame: bytes, origin):
        self.status["rx"] += 1
        if self.cfg.get("rx_only"):
            self.status["dropped"] += 1
            return
        now = time.time()
        self.tokens = min(TX_BURST, self.tokens + (now - self.tok_at) / TX_GAP)
        self.tok_at = now
        ln = self.rx.tx_link()
        if ln is None or self.tokens < 1:
            self.status["dropped"] += 1
            return
        self.tokens -= 1
        try:
            ln.transmit(frame)
        except Exception as e:  # noqa: BLE001
            self.status["dropped"] += 1
            log.info("KISS-asiakkaan kehys: %s", e)
            return
        self.status["tx"] += 1
        note = getattr(self.rx, "note_tx", None)
        if note:
            note(frame)
        self.feed(frame, exclude=origin)            # muut asiakkaat näkevät lähetyksen kuten Direwolfin KISS:ssä

    def feed(self, frame: bytes, exclude=None):
        """Radiolta kuultu tai ohjelman lähettämä kehys kaikille asiakkaille."""
        if not self.clients:
            return
        data = kiss_frame(frame)
        for w in list(self.clients):
            if w is exclude:
                continue
            try:
                if w.transport.get_write_buffer_size() > 256 * 1024:     # hidas asiakas: ei puskuroida loputtomiin
                    continue
                w.write(data)
            except Exception:  # noqa: BLE001
                self.clients.pop(w, None)
        self.status["clients"] = len(self.clients)

    def snapshot(self) -> dict:
        return dict(self.status)
