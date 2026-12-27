"""Signaalin reitti: aseman osat ja niiden väliset yhteydet elävänä kaaviona (Ohjelma → Signaalin reitti).

Kokoaa ohjelman osien nykyisen tilan yhteen kevyeen vastaukseen (/api/signal), jota käyttöliittymä kysyy parin sekunnin
välein vain, kun kaavio on näkyvissä. Mitään uutta ei mitata eikä lähetetä. Vain käytössä olevat osat ovat mukana.

Solmu: {"id", "kind", "side": "in" (radiot ja laitteet) | "out" (verkot ja palvelut), "name" (käyttäjän antama nimi),
        "st", "code", "err", "rx", "tx", "last_rx", "last_tx", "can_tx", "go" (asetuksen paikka), "items" (ryhmän jäsenet), "d"}
st: ok = toimii, bad = poikki, warn = toimii mutta vaatii huomiota, wait = käynnistyy tai odottaa.
code on lyhyt syy (esim. "quiet", "loud", "passcode"), jonka käyttöliittymä kirjoittaa auki käyttäjän kielellä.
"""
from __future__ import annotations

import time

GRACE = 60                    # käynnistyksen jälkeen yhteyksien annetaan rauhassa avautua
QUIET_AFTER = 900             # näin kauan ilman yhtään pakettia → huomio
LEVEL_MIN, LEVEL_MAX = 15, 90
LOG_SERVICES = ("qrz", "eqsl", "hamqth", "wavelog", "clublog", "hrdlog")
SERVICES = ("lightning", "warnings", "space", "aurora", "radiation", "traffic", "satellites")


def _node(id_: str, kind: str, side: str, st: str, *, name: str = "", code: str = "", err=None, rx=0, tx=0, last_rx=None,
          last_tx=None, can_tx=False, go: str = "", items=None, **d) -> dict:
    return {"id": id_, "kind": kind, "side": side, "name": name or "", "st": st, "code": code, "err": str(err) if err else "",
            "rx": int(rx or 0), "tx": int(tx or 0), "last_rx": last_rx, "last_tx": last_tx, "can_tx": bool(can_tx), "go": go,
            "items": items or [], "d": d}


def link_state(connected: bool, up: float) -> str:
    """Yhteys poikki vasta, kun ohjelma on ehtinyt yrittää."""
    return "ok" if connected else "bad" if up > GRACE else "wait"


def group_state(items: list[dict]) -> str:
    """Ryhmän tila huonoimman jäsenen mukaan: yksikin vika näkyy, mutta muut toimivat (warn)."""
    sts = [i["st"] for i in items]
    if sts and all(s == "bad" for s in sts):
        return "bad"
    if "bad" in sts or "warn" in sts:
        return "warn"
    return "ok" if "ok" in sts else "wait"


def radio_nodes(rx: dict, cfg: dict, up: float) -> list[dict]:
    if not cfg.get("enabled"):
        return []
    conf = {r.get("id"): r for r in cfg.get("radios") or []}
    out = []
    for r in rx.get("radios") or []:
        if not r.get("active"):
            continue
        c, lvl = conf.get(r["id"]) or {}, r.get("level") or {}
        st, code = link_state(r.get("connected"), up), ""
        if st == "ok":
            if (lvl.get("n") or 0) >= 3 and (lvl.get("avg") or 0) > LEVEL_MAX:
                st, code = "warn", "loud"
            elif (lvl.get("n") or 0) >= 3 and (lvl.get("avg") or 0) < LEVEL_MIN:
                st, code = "warn", "low"
            elif not r.get("count") and up > QUIET_AFTER:
                st, code = "warn", "quiet"
        out.append(_node("radio:" + str(r["id"]), "radio", "in", st, name=r.get("name"), code=code, err=r.get("error"),
                         rx=r.get("count"), tx=r.get("tx"), last_rx=r.get("last"),
                         can_tx=bool(c.get("tx")) and r.get("type") not in ("yaesu_rx", "sdr"), go="cfg-sdr" if r.get("type") == "sdr" else "#radioList",
                         type=r.get("type"), level=lvl.get("avg") if lvl.get("n") else None,
                         hz=(r.get("rig") or {}).get("hz")))
    return out


def kiss_node(k: dict, cfg: dict) -> list[dict]:
    if not (cfg.get("enabled") and (cfg.get("kiss_server") or {}).get("enabled")):
        return []
    st = "bad" if k.get("error") else "ok" if k.get("clients") else "wait"
    return [_node("kiss", "kiss", "in", st, code="" if st != "wait" else "noclient", err=k.get("error"), rx=k.get("rx"), tx=k.get("tx"),
                  can_tx=True, go="#ksEnabled", clients=k.get("clients") or 0, port=(cfg.get("kiss_server") or {}).get("port"))]


def aprsis_node(m: dict, a: dict, up: float) -> list[dict]:
    if not (m.get("enabled") or m.get("login")):
        return []
    if not m.get("login"):
        return [_node("aprsis", "aprsis", "out", "bad", code="nologin", go="#mLogin")]
    st, code, go = link_state(a.get("connected"), up), "", "#mServer"
    if a.get("connected") and a.get("verified") is False:
        st, code, go = "bad", "passcode", "#mPass"
    return [_node("aprsis", "aprsis", "out", st, code=code, err=None if code else a.get("error"), can_tx=True,
                  go=go if st == "bad" else "#mLogin", login=m.get("login"), server=a.get("server") or "",
                  rx=a.get("rx"), tx=a.get("tx"), last_rx=a.get("last_rx"), last_tx=a.get("last_tx"))]


def log_node(log: dict) -> list[dict]:
    items = []
    for k in (*LOG_SERVICES, "pskr"):
        x = log.get(k) or {}
        if x.get("enabled"):
            items.append({"id": k, "st": "bad" if x.get("ok") is False else "ok" if x.get("ok") else "wait",
                          "err": str(x.get("error") or ""), "n": x.get("pending") or x.get("queued") or 0})
    if not items:
        return []
    bad = next((i for i in items if i["st"] == "bad"), None)
    last = max([x for x in [(log.get(i["id"]) or {}).get("checked") or (log.get(i["id"]) or {}).get("last") for i in items] if x], default=None)
    return [_node("log", "log", "out", group_state(items), items=items, can_tx=True, last_tx=last, rx=0,
                  tx=(log.get("pskr") or {}).get("sent"), go="log-" + bad["id"] if bad else "log-cfg")]


def service_node(cfg: dict, status: dict) -> list[dict]:
    items = []
    for k in SERVICES:
        if (cfg.get(k) or {}).get("enabled"):
            s = status.get(k) or {}
            items.append({"id": k, "st": "bad" if s.get("error") else "ok" if s.get("checked") else "wait", "err": str(s.get("error") or ""), "n": 0})
    if not items:
        return []
    last = max([x for x in ((status.get(i["id"]) or {}).get("checked") for i in items) if x], default=None)
    return [_node("services", "services", "out", group_state(items), items=items, last_rx=last, go="tab:palvelut")]


def gps_node(cfg: dict, g: dict, up: float, now: float) -> list[dict]:
    if not cfg.get("enabled"):
        return []
    go = "#gpsPort" if cfg.get("source") == "serial" else "#gpsHost"
    if not g.get("connected"):
        return [_node("gps", "gps", "in", link_state(False, up) if not g.get("error") else "bad", err=g.get("error"), go=go)]
    st, code = ("ok", "") if (g.get("fix") or 0) >= 2 else ("warn", "nofix") if g.get("data") else ("bad" if up > GRACE else "wait", "nodata")
    return [_node("gps", "gps", "in", st, code=code, rx=g.get("lines"), last_rx=now - g["age"] if g.get("age") is not None else None, go=go,
                  locator=g.get("locator") or "", view=g.get("view"), sats=g.get("sats"))]


def app_node(rx: dict, cfg: dict, st: dict, call: str) -> dict:
    """Ohjelma kaavion keskellä: mitä se tekee radion ja verkon välissä."""
    ig, dg, bc, c24 = cfg.get("igate") or {}, cfg.get("digi") or {}, cfg.get("beacon") or {}, st.get("c24") or {}
    on, radio = bool(cfg.get("enabled")), any(r.get("active") for r in rx.get("radios") or [])

    def row(id_, enabled, n, err, go, **d):
        return {"id": id_, "on": bool(enabled), "n": n or 0, "err": str(err) if err else "", "go": go, **d}
    rows = []
    if on and radio:
        rows += [row("rf_is", ig.get("enabled"), c24.get("rf_is"), st.get("gate_error"), "#igEnabled"),
                 row("is_rf", ig.get("is_rf"), c24.get("is_rf"), st.get("is_rf_error"), "#igIsRf"),
                 row("digi", dg.get("enabled"), c24.get("digi"), (st.get("digi") or {}).get("error"), "#dgEnabled")]
    if (on and radio) or bc.get("enabled"):
        rows.append(row("beacon", bc.get("enabled"), 0, st.get("beacon_error"), "#bcEnabled", at=st.get("beacon_at"), next=st.get("beacon_next"),
                        wait=bool(st.get("beacon_wait"))))
    return {"call": call, "rows": rows}


def build(mon) -> dict:
    now, cfg = time.time(), mon.cfg
    up = now - (mon.started or now)
    rx, st, hub = mon.aprsrx.snapshot(), mon.station.snapshot(), mon.hub
    acfg, m = cfg.get("aprsrx") or {}, cfg.get("messaging") or {}
    a = hub.aprs
    nodes = radio_nodes(rx, acfg, up) + kiss_node(rx.get("kiss") or {}, acfg)
    for d in mon.openspot.snapshot()["devices"]:
        calls = d.get("calls") or []
        nodes.append(_node("osp:" + str(d["id"]), "openspot", "in", link_state(d.get("online"), up), name=d.get("name") or d.get("host"),
                           err=d.get("error"), last_rx=(calls[0] or {}).get("t") if calls else None, go="tool-osp",
                           net=d.get("connected_to") or "", mode=d.get("modem_mode") or "", batt=(d.get("batt") or {}).get("percent"),
                           model=d.get("model") or ""))
    nodes += gps_node(cfg.get("gps") or {}, mon.gps.snapshot(), up, now)
    if (cfg.get("wsjtx") or {}).get("enabled"):
        w = mon.wsjtx.snapshot()
        nodes.append(_node("wsjtx", "wsjtx", "in", "bad" if w.get("error") else "ok" if w.get("active") else "wait",
                           code="" if w.get("error") or w.get("active") else "nodata", err=w.get("error"), last_rx=w.get("last"), go="#wsjtxPort",
                           client=w.get("client") or "WSJT-X", mode=w.get("mode") or "", band=w.get("band") or ""))
    if (cfg.get("acars") or {}).get("enabled"):
        for x in mon.acars.snapshot()["sources"]:
            nodes.append(_node("acars:" + str(x["src"]), "acars", "in", "bad" if x.get("error") else "ok" if x.get("n") else "wait",
                               code="" if x.get("error") or x.get("n") else "nodata", err=x.get("error"), rx=x.get("n"), last_rx=x.get("last"),
                               go="#acCfgLink", src=x["src"]))
    # verkot ja palvelut
    s = mon.status
    dev = [d for d in mon.devmon.snapshot() if d.get("online") is not None]
    nodes.append(_node("bm", "bm", "out", link_state(s.get("connected"), up), err=s.get("error"), rx=s.get("events"), last_rx=s.get("last_event"),
                       go="cfg-monitor", dev_on=sum(1 for d in dev if d["online"]), dev_off=sum(1 for d in dev if not d["online"])))
    nodes += aprsis_node(m, {"connected": a.connected, "verified": a.verified, "server": a.server_name, "error": a.error,
                             "rx": a.n_rx, "tx": a.n_tx, "last_rx": a.last_rx, "last_tx": a.last_tx}, up)
    if (cfg.get("winlink") or {}).get("enabled"):
        w = mon.winlink
        nodes.append(_node("winlink", "winlink", "out", "ok" if w.running and not w.error else "bad" if w.error or up > GRACE else "wait",
                           code="" if w.running or w.error else "nopat", err=w.error, last_rx=w.last_fetch or None, can_tx=True, go="wl-cfg",
                           unread=sum(1 for x in w.boxes["in"] if x["unread"])))
    nodes += log_node({**mon.qso.service_states(), "pskr": mon.pskr.snapshot()})
    seen = []
    for k, part, go in (("ais", mon.ais, "#aisSource"), ("adsb", mon.adsb, "#adsbSource")):
        if (cfg.get(k) or {}).get("enabled"):
            z = part.snapshot()
            seen.append({"id": k, "st": "bad" if z.get("ok") is False else "ok" if z.get("ok") else "wait", "err": str(z.get("error") or ""),
                         "n": z.get("count") or 0, "at": z.get("updated"), "go": go})
    if seen:
        nodes.append(_node("traffic", "track", "out", group_state(seen), items=seen, last_rx=max([i["at"] for i in seen if i["at"]], default=None),
                           go=next((i["go"] for i in seen if i["st"] == "bad"), seen[0]["go"])))
    if (cfg.get("propagation") or {}).get("enabled"):
        p = mon.prop.snapshot()
        nodes.append(_node("prop", "prop", "out", link_state(p.get("connected") or p.get("ok"), up), err=p.get("error"), rx=p.get("count"),
                           last_rx=p.get("updated"), go="prop-cfg"))
    if (cfg.get("hf") or {}).get("enabled"):
        h = mon.hf.snapshot()
        nodes.append(_node("hf", "hf", "out", link_state(h.get("connected"), up), name=h.get("node") or "", err=h.get("error"), last_rx=h.get("last"), go="hf-cfg"))
    nodes += service_node(cfg.get("services") or {}, {n: x.status for n, x in mon.services.services.items()})
    call = (cfg.get("log") or {}).get("my_call") or m.get("login") or (acfg.get("beacon") or {}).get("call") or ""
    kinds = {n["kind"] for n in nodes}
    unused = [k for k in ("radio", "aprsis", "openspot", "log", "winlink", "services") if k not in kinds]
    return {"now": now, "up": up, "app": app_node(rx, acfg, st, call), "nodes": nodes, "unused": unused}
