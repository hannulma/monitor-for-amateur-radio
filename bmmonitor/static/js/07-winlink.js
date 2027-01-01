// ---------- Winlink (Pat) ----------
let wlBox = "in", wlSel = null, wlSelBox = null, wlSig = "";
function wlBadge() {
  const W = S && S.winlink, n = W && S.config.winlink && S.config.winlink.enabled ? W.unread : 0;
  const b = $("wlBadge"); if (!b) return;
  b.style.display = n ? "" : "none"; b.textContent = n || "";
  secNew("wl-mail", secOpen("wl-mail") ? 0 : n);
  wlGwMark();
}
function wlGwMark() {      // gatewayn tila osion otsikossa (myös suljettuna) ja merkki välilehdessä, kun gateway ei raportoi
  const W = S && S.winlink, c = (S && S.config && S.config.winlink) || {}, calls = c.gw_calls || [];
  const items = calls.length && W && W.gw && W.gw.items || [], bad = items.filter(x => x.state !== "ok").map(x => x.call);
  const h = !calls.length ? "" : !c.enabled ? `<span class="bad">${esc(T("Winlink ei ole päällä."))}</span>`
    : !W || (!W.running && !W.demo) ? `<span class="bad">${esc(T("Pat ei ole käynnissä."))}</span>`
    : bad.length ? `<span class="bad">● ${esc(bad.join(", "))}: ${esc(T("ei raportoi"))}</span>`
    : items.length ? `<span class="ok">● ${esc(T("toiminnassa"))}</span>` : esc(T("ei vielä tarkistettu"));
  setCount("wlGwCount", h);
  const on = !!(c.enabled && bad.length), b = $("wlGwBadge"), t = on ? T("Gateway ei raportoi: {c}", {c: bad.join(", ")}) : "";
  b.style.display = on ? "" : "none";
  if (b.title !== t) { b.title = t; b.setAttribute("aria-label", t); }
}
function fillWinlink() {
  const c = S.config.winlink || {};
  $("wlEnabled").checked = !!c.enabled; $("wlEnabledTxt").textContent = T(c.enabled ? "Päällä" : "Pois");
  $("wlUrl").value = c.url || ""; $("wlPath").value = c.pat_path || ""; $("wlConnect").value = c.connect || "telnet";
  $("wlAuto").checked = !!c.auto; $("wlInterval").value = String(c.interval || 60); $("wlAutostart").checked = !!c.autostart;
  $("wlNotify").checked = c.notify !== false; $("wlSms").checked = !!c.sms; $("wlLogQso").checked = c.log_qso !== false;
  $("wlGwCalls").value = (c.gw_calls || []).join(", "); $("wlGwHours").value = String(c.gw_hours || 4);
  $("wlGwInterval").value = String(c.gw_interval || 60); $("wlGwNotify").checked = c.gw_notify !== false; $("wlGwSms").checked = !!c.gw_sms;
  $("wlPosPrec").value = c.pos_precision || "loc6"; $("wlPosComment").value = c.pos_comment || ""; $("wlPosAuto").checked = !!c.pos_auto;
  if (!wlRadDirty) { wlRad = JSON.parse(JSON.stringify(c.radio || {rigs: [], modems: {}, links: []})); renderWlRadio(); }
}
function wlWhen(iso) { const t = Date.parse(iso); return isNaN(t) ? "" : fmtShort(t / 1000); }
function renderWinlink() {
  const W = S.winlink, c = S.config.winlink || {};
  if (!W) return;
  const LG = W.logged || {};
  const lgs = c.log_qso === false ? "" : !LG.file ? T("Patin tapahtumalokia (eventlog.json) ei löytynyt tältä koneelta.")
    : LG.n ? T("Kirjattu tällä kerralla {n}, viimeisin {c} ({m}) {a}", {n: LG.n, c: LG.last.call, m: LG.last.mode, a: ago(LG.last.time)})
      : T("Odottaa radioyhteyksiä.");
  if ($("wlLogState").textContent !== lgs) $("wlLogState").textContent = lgs;
  const rows = [];
  const patLink = `<a href="https://getpat.io/" target="_blank" rel="noopener">getpat.io</a>`;
  if (W.found) rows.push([T("Pat"), `<span class="ok">● ${esc(T("asennettu"))}</span> ${esc(W.version || "")} <span class="muted">${esc(W.path || "")}</span>`]);
  else if (W.local) rows.push([T("Pat"), `<span class="bad">● ${esc(T("ei löydy tältä koneelta"))}</span> – ${esc(T("lataa ja asenna"))} ${patLink}`
      + `<div class="hint">${esc(T("Linux (Debian/Ubuntu):"))} <code>sudo apt install pat</code> · ${esc(T("Windows ja macOS: asennusohjelma getpat.io-sivulta."))}</div>`]);
  if (!c.enabled) rows.push([T("Tila"), `<span class="muted">${esc(T("Winlink ei ole päällä – kytke päälle otsikon kytkimestä."))}</span>`]);
  else if (W.running) rows.push([T("Tila"), `<span class="ok">● ${esc(T("Pat käynnissä"))}</span> <span class="muted">${esc(c.url)}</span>`
      + (W.connected || W.busy ? ` · <span class="warn">${esc(T("yhteys käynnissä…"))}</span>` : "")]);
  else rows.push([T("Tila"), `<span class="bad">● ${esc(T("Pat ei ole käynnissä"))}</span> <span class="muted">${esc(c.url)}</span>`]);
  if (c.enabled && W.running) rows.push([T("Kutsu"), W.mycall ? esc(W.mycall)
      : `<span class="bad">${esc(T("ei määritetty – aseta kutsu Patin asetuksissa"))}</span>`]);
  if (c.enabled && W.running && W.address) rows.push([T("Sähköpostiosoite"), `<span id="wlAddr">${esc(W.address)}</span>`
      + `<button class="wlcopy" id="btnWlCopy">${esc(T("Kopioi"))}</button>`
      + `<div class="hint">${esc(T("Internetistä tuleva posti menee perille, jos lähettäjä on Winlink-tilisi sallittujen lähettäjien listalla (osoitteet, joihin olet itse lähettänyt, lisätään automaattisesti) tai otsikko alkaa //WL2K. Listaa muokataan winlink.orgissa."))}</div>`]);
  if (c.enabled) {
    rows.push([T("Viimeisin haku"), W.last_fetch ? `${esc(fmtTime(W.last_fetch))} · ${esc(W.last_result || "")}` : `<span class="muted">${esc(T("ei vielä"))}</span>`]);
    if (W.next_fetch) rows.push([T("Seuraava haku"), esc(fmtTime(W.next_fetch))]);
    if (W.counts && W.counts.out) rows.push([T("Lähtevät"), `<span class="warn">${esc(T("{n} viestiä odottaa lähtöä", {n: W.counts.out}))}</span>`]);
  }
  if (c.enabled && W.pos && (W.pos.last || c.pos_auto)) rows.push([T("Sijaintiraportti"), W.pos.last
      ? esc(T("viimeksi {t}", {t: fmtShort(W.pos.last)})) + (c.pos_auto ? ` <span class="muted">· ${esc(T("automaattisesti kerran vuorokaudessa"))}</span>` : "")
      : `<span class="muted">${esc(T("automaattisesti kerran vuorokaudessa"))}</span>`]);
  if (c.enabled && W.radio && !W.radio.applied && ((c.radio || {}).links || []).length)
    rows.push([T("Radioyhteydet"), `<span class="warn">${esc(T("muutoksia ei ole vielä kirjoitettu Patiin"))}</span>`]);
  if (c.enabled && W.auto_radio) rows.push([T("Automaattinen haku"), `<span class="warn">⚠ ${esc(T("radiolla ({v}) – lähettää ilman valvontaa", {v: W.connect_via}))}</span>`]);
  if (W.demo) rows.push(["", `<span class="muted">${esc(T("Demotila: keksityt viestit"))}</span>`]);
  const h = rows.map(([k, v]) => `<span class="k">${esc(k)}</span><span>${v}</span>`).join("");
  if ($("wlState").dataset.h !== h) { $("wlState").innerHTML = h; $("wlState").dataset.h = h; }
  const live = c.enabled && W.running;
  $("btnWlFetch").disabled = !live || W.busy; $("btnWlFetch").textContent = T(W.busy ? "Haetaan…" : "Hae posti nyt");
  $("btnWlNew").disabled = !live; $("btnWlPos").disabled = !live || !(W.pos && W.pos.home);
  $("btnWlPos").title = T(W.pos && W.pos.home ? "Sijaintiraportti Winlinkiin (lähtee seuraavalla haulla)" : "Kotisijainti puuttuu (Palvelut → Asetukset → Sijainti)");
  wlRigStates();
  // yhteyden valinta: Patin aliakset; oletuksena asetusten yhteys
  const al = (W.aliases || []).slice();
  if (c.connect && !al.some(a => a.name === c.connect)) al.unshift({name: c.connect, via: W.connect_via || ""});
  const VIA = {"ax25+agwpe": "packet", "ax25-agwpe": "packet", "ax25+serial-tnc": "packet", "ax25": "packet", "ardop": "ARDOP",
    "varahf": "VARA HF", "varafm": "VARA FM", "pactor": "PACTOR"};
  const viaLabel = a => a.via === "telnet" || (!a.via && a.name === "telnet") ? `${a.name} (${T("internet")})`
    : a.via ? `${a.name} (${T("radio")}: ${VIA[a.via] || a.via})` : a.name;
  const oh = al.map(a => `<option value="${esc(a.name)}">${esc(viaLabel(a))}</option>`).join("");
  const vs = $("wlVia");
  if (vs.dataset.h !== oh) { const keep = vs.value; vs.innerHTML = oh; vs.dataset.h = oh; vs.value = al.some(a => a.name === keep) ? keep : (c.connect || "telnet"); }
  vs.style.display = live && al.length > 1 ? "" : "none"; vs.disabled = W.busy;
  wlAutoWarn();
  $("btnWlStart").style.display = c.enabled && !W.running && W.found && W.local ? "" : "none";
  // Avaa Pat: linkki kootaan kiinteistä osista (palvelin hyväksyy vain oman koneen osoitteen), portti numerona
  const patHost = {"localhost": "localhost", "127.0.0.1": "127.0.0.1", "::1": "[::1]"}[W.pat_host] || "";
  const patPort = Math.trunc(Number(W.pat_port)) || 0;
  const patOk = !!patHost && patPort > 0 && patPort < 65536;
  $("wlOpenPat").href = patOk ? (W.pat_https ? "https://" : "http://") + patHost + ":" + patPort + "/" : "#";
  $("wlOpenPat").style.display = W.running && W.local && patOk ? "" : "none";
  // lista
  document.querySelectorAll("#wlBoxes button").forEach(b => {
    const n = (W.counts || {})[b.dataset.box] || 0, u = b.dataset.box === "in" && W.unread ? ` (${W.unread})` : "";
    b.classList.toggle("active", b.dataset.box === wlBox);
    b.textContent = T({in: "Saapuneet", out: "Lähtevät", sent: "Lähetetyt", archive: "Arkisto"}[b.dataset.box]) + (u || (n && b.dataset.box !== "in" ? ` (${n})` : ""));
  });
  const list = (live ? W[wlBox] : []) || [];
  $("wlWhoHead").textContent = T(wlBox === "in" || wlBox === "archive" ? "Lähettäjä" : "Vastaanottaja");
  const sig = wlBox + "|" + list.map(m => m.mid + (m.unread ? "u" : "")).join(",") + "|" + wlSel;
  if (sig !== wlSig) {
    wlSig = sig;
    $("wlList").innerHTML = list.map(m => `<tr data-mid="${esc(m.mid)}" class="${m.unread ? "unread" : ""}${m.mid === wlSel ? " sel" : ""}">
      <td style="white-space:nowrap">${esc(wlWhen(m.date))}</td>
      <td>${esc(wlBox === "in" || wlBox === "archive" ? m.from : (m.to || []).join(", "))}</td>
      <td>${esc(m.subject)}</td><td>${m.files && m.files.length ? "📎" : ""}</td></tr>`).join("");
  }
  $("wlEmpty").style.display = list.length ? "none" : "";
  $("wlEmpty").textContent = T(live ? "Ei viestejä." : c.enabled ? "Pat ei ole käynnissä." : "Winlink ei ole päällä.");
  renderWlGw();
  if (wlSel && !list.some(m => m.mid === wlSel) && wlSelBox === wlBox) { wlSel = null; $("wlRead").innerHTML = `<div class="empty">${esc(T("Valitse viesti listasta."))}</div>`; }
}
function renderWlGw() {
  const W = S.winlink, c = S.config.winlink || {}, G = (W && W.gw) || {};
  const items = G.items || [], calls = c.gw_calls || [];
  const stTxt = it => it.state === "ok" ? `<span class="ok">● ${esc(T("toiminnassa"))}</span>`
    : it.state === "late" ? `<span class="bad">● ${esc(T("ei raportoi"))}</span>`
    : `<span class="bad">● ${esc(T("ei listalla"))}</span>`;
  const ago = t => { const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60)); return m < 90 ? T("{n} min sitten", {n: m}) : T("{n} h sitten", {n: Math.round(m / 60)}); };
  const ch = x => `${(x.hz / 1e6).toFixed(3)} MHz <span class="muted">${esc(x.modes)}${x.grid ? " · " + esc(x.grid) : ""}</span>`;
  const h = items.map(it => `<tr><td><b>${esc(it.call)}</b></td><td>${stTxt(it)}</td>
    <td>${it.last ? `${esc(fmtShort(it.last))} <span class="muted">(${esc(ago(it.last))})</span>` : it.state === "missing" ? `<span class="muted">${esc(T("yli 48 h sitten tai ei hyväksytty"))}</span>` : `<span class="muted">${esc(T("listalla (aika ei tiedossa)"))}</span>`}</td>
    <td>${(it.channels || []).map(ch).join("<br>")}</td></tr>`).join("");
  if ($("wlGwList").dataset.h !== h) { $("wlGwList").innerHTML = h; $("wlGwList").dataset.h = h; }
  $("wlGwWrap").style.display = items.length ? "" : "none";
  $("wlGwEmpty").style.display = calls.length ? "none" : "";
  const live = c.enabled && W && (W.running || W.demo);
  $("btnWlGwCheck").style.display = calls.length ? "" : "none";
  $("btnWlGwCheck").disabled = !live || G.busy; $("btnWlGwCheck").textContent = T(G.busy ? "Tarkistetaan…" : "Tarkista nyt");
  const info = !calls.length ? "" : !c.enabled ? T("Winlink ei ole päällä.") : W && !W.running && !W.demo ? T("Pat ei ole käynnissä.")
    : G.checked ? T("Tarkistettu {t}", {t: fmtTime(G.checked)}) + (G.next ? " · " + T("seuraava {t}", {t: fmtTime(G.next)}) : "") : T("ei vielä tarkistettu");
  $("wlGwInfo").textContent = info;
  if (G.error) $("wlGwErr").textContent = G.error; else if (!$("wlGwErr").dataset.manual) $("wlGwErr").textContent = "";
}
$("btnWlGwCheck").onclick = async () => {
  $("wlGwErr").textContent = ""; $("wlGwErr").dataset.manual = "1";
  const j = await api("/api/winlink/gwcheck", {});
  if (j.state) S.winlink = j.state;
  $("wlGwErr").textContent = j.ok ? "" : j.error; delete $("wlGwErr").dataset.manual;
  renderWinlink();
};
$("wlGwToCfg").onclick = e => { e.preventDefault(); $("wlGwCalls").scrollIntoView({block: "center"}); setTimeout(() => $("wlGwCalls").focus(), 300); };
$("btnWlGwSave").onclick = async () => {
  $("wlGwSaveErr").textContent = "";
  const j = await saveCfg({winlink: {gw_calls: $("wlGwCalls").value, gw_hours: +$("wlGwHours").value, gw_interval: +$("wlGwInterval").value,
    gw_notify: $("wlGwNotify").checked, gw_sms: $("wlGwSms").checked}});
  if (!j.ok) { $("wlGwSaveErr").textContent = j.error; return; }
  S.config = j.config; fillWinlink(); renderWinlink(); $("wlGwSaveErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
// ---- Winlinkin radioyhteydet (luonnos säilyy, kunnes tallennetaan) ----
const WL_TYPES = [["agwpe", "Packet: Direwolf tai soundmodem (AGWPE)"], ["kenwood", "Packet: Kenwoodin TNC (TH-D7x, TM-D7x0)"],
  ["ardop", "ARDOP (ardopcf)"], ["varahf", "VARA HF"], ["varafm", "VARA FM"], ["pactor", "PACTOR (SCS-modeemi)"]];
const WL_BW = {ardop: [200, 500, 1000, 2000], varahf: [500, 2300, 2750]};
const WL_MODEM_DEF = {agwpe: {addr: "localhost:8000", port: 0}, kenwood: {path: "", baud: 9600, hbaud: 1200}, ardop: {addr: "localhost:8515", bw: 500},
  varahf: {addr: "localhost:8300", bw: 2300}, varafm: {addr: "localhost:8300"}, pactor: {path: "", baud: 57600}};
let wlRad = {rigs: [], modems: {}, links: []}, wlRadDirty = false, wlModels = null, wlPickOpen = null;
const wlTypeName = t => T((WL_TYPES.find(x => x[0] === t) || [t, t])[1]);
function collectWlRadio() {
  const v = (el, k) => { const x = el.querySelector(`[data-k="${k}"]`); return x ? x.value : undefined; };
  wlRad.links = [...document.querySelectorAll("#wlLinkList .radio")].map(el => ({name: v(el, "name").trim().toLowerCase(), type: v(el, "type"),
    target: v(el, "target").trim().toUpperCase(), khz: v(el, "khz").trim()}));
  document.querySelectorAll("#wlModemList .radio").forEach(el => {
    const t = el.dataset.t, m = {...WL_MODEM_DEF[t], ...(wlRad.modems[t] || {})};
    ["addr", "path"].forEach(k => { if (v(el, k) !== undefined) m[k] = v(el, k).trim(); });
    ["port", "baud", "hbaud", "bw"].forEach(k => { if (v(el, k) !== undefined) m[k] = +v(el, k); });
    m.rig = v(el, "rig") || ""; wlRad.modems[t] = m;
  });
  wlRad.rigs = [...document.querySelectorAll("#wlRigList .radio")].map(el => {
    const prev = (wlRad.rigs || []).find(x => x.id === el.dataset.id) || {};
    const r = {...prev, id: el.dataset.id, name: (v(el, "name") || "").trim(), kind: v(el, "kind")};
    if (v(el, "addr") !== undefined) r.addr = v(el, "addr").trim();
    if (v(el, "model") !== undefined) { r.model = +v(el, "model") || 0; r.port = (v(el, "port") || "").trim(); r.speed = +v(el, "speed") || 0; }
    if (r.kind === "rigctld") { delete r.model; delete r.port; delete r.speed; r.addr = r.addr || "localhost:4532"; } else delete r.addr;
    return r;
  });
}
function renderWlRadio() {
  const L = wlRad.links || [], R = wlRad.rigs || [];
  $("wlLinkList").innerHTML = L.map((x, i) => `<div class="radio" data-i="${i}"><div class="frow">
      <div class="fld"><label>${esc(T("Nimi"))}</label><input type="text" data-k="name" value="${esc(x.name || "")}" maxlength="24" placeholder="rms-2m" style="width:120px"></div>
      <div class="fld"><label>${esc(T("Tyyppi"))}</label><select data-k="type">${WL_TYPES.map(([t, n]) => `<option value="${t}"${t === x.type ? " selected" : ""}>${esc(T(n))}</option>`).join("")}</select></div>
      <div class="fld"><label>${esc(T("Kohde (gateway tai asema)"))}</label><input type="text" data-k="target" value="${esc(x.target || "")}" placeholder="OH2ABC-10" style="width:150px"></div>
      <div class="fld" style="align-self:end"><button data-act="pick">${esc(T("Valitse gateway…"))}</button></div>
      <div class="fld"><label>${esc(T("Taajuus (kHz)"))}</label><input type="text" data-k="khz" value="${esc(x.khz == null ? "" : String(x.khz))}" placeholder="${esc(T("ei vaihdeta"))}" style="width:110px"></div>
      <div class="fld" style="align-self:end;margin-left:auto"><button data-act="del" title="${esc(T("Poista"))}">✕</button></div></div>
      <div class="wlpickbox"></div></div>`).join("") || `<div class="empty">${esc(T("Ei radioyhteyksiä. Postin voi hakea internetin kautta (telnet) ilman niitä."))}</div>`;
  const used = [...new Set(L.map(x => x.type))];
  const rigOpts = sel => `<option value="">${esc(T("ei ohjausta"))}</option>` + R.map(r => `<option value="${esc(r.id)}"${r.id === sel ? " selected" : ""}>${esc(r.name || r.id)}</option>`).join("");
  $("wlModemList").innerHTML = used.map(t => {
    const m = {...WL_MODEM_DEF[t], ...((wlRad.modems || {})[t] || {})};
    let f = "";
    if ("addr" in WL_MODEM_DEF[t]) f += `<div class="fld"><label>${esc(T("Osoite"))}</label><input type="text" class="addr" data-k="addr" value="${esc(m.addr)}" style="width:170px"></div>`;
    if (t === "agwpe") f += `<div class="fld"><label>${esc(T("Radioportti"))}</label><select data-k="port">${[0, 1, 2, 3].map(n => `<option${n === +m.port ? " selected" : ""}>${n}</option>`).join("")}</select></div>`;
    if ("path" in WL_MODEM_DEF[t]) f += `<div class="fld"><label>${esc(T("Sarjaportti"))}</label><input type="text" data-k="path" list="serialList" value="${esc(m.path)}" placeholder="COM5 / /dev/ttyUSB0" style="width:190px"></div>
      <div class="fld"><label>${esc(T("Nopeus"))}</label><select data-k="baud">${BAUDS.map(b => `<option${b === +m.baud ? " selected" : ""}>${b}</option>`).join("")}</select></div>`;
    if (t === "kenwood") f += `<div class="fld"><label>${esc(T("Packet-nopeus"))}</label><select data-k="hbaud">${[1200, 9600].map(b => `<option${b === +m.hbaud ? " selected" : ""}>${b}</option>`).join("")}</select></div>`;
    if (WL_BW[t]) f += `<div class="fld"><label>${esc(T("Kaistanleveys (Hz)"))}</label><select data-k="bw">${WL_BW[t].map(b => `<option${b === +m.bw ? " selected" : ""}>${b}</option>`).join("")}</select></div>`;
    f += `<div class="fld"><label>${esc(T("Radion ohjaus"))}</label><select data-k="rig">${rigOpts(m.rig)}</select></div>`;
    return `<div class="radio" data-t="${t}"><div class="muted" style="margin-bottom:4px">${esc(wlTypeName(t))}</div><div class="frow">${f}
      <div class="fld" style="align-self:end"><button data-act="mtest">${esc(T("Testaa"))}</button></div></div><div class="rstate" data-res></div></div>`;
  }).join("") || `<div class="muted">${esc(T("Modeemin asetukset näkyvät, kun lisäät yhteyden."))}</div>`;
  $("wlRigList").innerHTML = R.map(r => {
    let f;
    if (r.kind === "start") {
      const ms = wlModels || [];
      const groups = {}; ms.forEach(m => { (groups[m.mfg] = groups[m.mfg] || []).push(m); });
      const opts = wlModels === null ? `<option value="${esc(r.model || "")}">${esc(r.model ? "#" + r.model : T("Ladataan…"))}</option>`
        : `<option value="">${esc(T("Valitse radiomalli"))}</option>` + Object.keys(groups).map(g => `<optgroup label="${esc(g)}">${groups[g].map(m =>
          `<option value="${m.id}"${m.id === +r.model ? " selected" : ""}>${esc(g + " " + m.model)}${m.status && !/stable/i.test(m.status) ? " (" + esc(T("ei vielä kokeiltu")) + ")" : ""}</option>`).join("")}</optgroup>`).join("");
      f = `<div class="fld"><label>${esc(T("Radiomalli"))}</label><select data-k="model" style="max-width:260px">${opts}</select></div>
        <div class="fld"><label>${esc(T("CAT-portti"))}</label><input type="text" data-k="port" list="serialList" value="${esc(r.port || "")}" placeholder="COM4 / /dev/ttyUSB0" style="width:180px"></div>
        <div class="fld"><label>${esc(T("Nopeus"))}</label><select data-k="speed">${[0, ...BAUDS].map(b => `<option value="${b}"${b === +(r.speed || 0) ? " selected" : ""}>${b ? b : esc(T("(mallin oma)"))}</option>`).join("")}</select></div>`;
    } else f = `<div class="fld"><label>${esc(T("rigctld:n osoite"))}</label><input type="text" class="addr" data-k="addr" value="${esc(r.addr || "localhost:4532")}" style="width:170px"></div>`;
    return `<div class="radio" data-id="${esc(r.id)}"><div class="frow">
      <div class="fld"><label>${esc(T("Nimi"))}</label><input type="text" data-k="name" value="${esc(r.name || "")}" maxlength="20" placeholder="FTM-100" style="width:120px"></div>
      <div class="fld"><label>${esc(T("Ohjaus"))}</label><select data-k="kind"><option value="rigctld"${r.kind !== "start" ? " selected" : ""}>${esc(T("Oma rigctld (osoite)"))}</option>
        <option value="start"${r.kind === "start" ? " selected" : ""}>${esc(T("BM Monitor käynnistää rigctld:n"))}</option></select></div>
      ${f}
      <div class="fld" style="align-self:end"><button data-act="rtest">${esc(T("Testaa"))}</button></div>
      <div class="fld" style="align-self:end;margin-left:auto"><button data-act="del" title="${esc(T("Poista"))}">✕</button></div></div>
      <div class="rstate"><span data-res></span> <span data-st></span></div></div>`;
  }).join("");
  $("btnWlRigAdd").disabled = R.length >= 3; $("btnWlLinkAdd").disabled = L.length >= 12;
  if (R.some(r => r.kind === "start") && wlModels === null) wlLoadModels();
  if (used.some(t => WL_MODEM_DEF[t].path !== undefined) || R.some(r => r.kind === "start")) { if (serialPorts === null) loadSerialPorts(); }
  wlRigStates();
}
async function wlLoadModels() {
  wlModels = [];
  const j = await api("/api/winlink/radio/models");
  wlModels = (j && j.models) || [];
  $("wlRigctldInfo").textContent = j && j.found ? "" : T("rigctld-ohjelmaa (Hamlib) ei löydy: asenna Hamlib tai käytä omaa rigctld:tä.");
  if (wlRadDirty) collectWlRadio();
  renderWlRadio();
}
function wlRigStates() {
  const st = (S.winlink && S.winlink.radio && S.winlink.radio.rigs) || {};
  document.querySelectorAll("#wlRigList .radio").forEach(el => {
    const r = st[el.dataset.id], k = el.querySelector('[data-k="kind"]'), sp = el.querySelector("[data-st]");
    if (!sp) return;
    let h = "";
    if (k && k.value === "start" && r) h = r.error === "no-rigctld" ? `<span class="bad">${esc(T("rigctld-ohjelmaa (Hamlib) ei löydy"))}</span>`
      : r.error ? `<span class="bad">${esc(r.error)}</span>` : r.running ? `<span class="ok">● ${esc(T("rigctld käynnissä ({a})", {a: r.addr}))}</span>` : `<span class="muted">${esc(T("rigctld ei käynnissä"))}</span>`;
    if (sp.dataset.h !== h) { sp.innerHTML = h; sp.dataset.h = h; }
  });
}
["wlLinkList", "wlModemList", "wlRigList"].forEach(id => {
  $(id).addEventListener("input", () => { wlRadDirty = true; });
  $(id).addEventListener("change", e => {
    wlRadDirty = true;
    if (["type", "kind", "rig"].includes(e.target.dataset.k)) { collectWlRadio(); renderWlRadio(); }
  });
});
$("btnWlLinkAdd").onclick = () => {
  collectWlRadio(); wlRadDirty = true;
  const n = wlRad.links.length + 1;
  wlRad.links.push({name: n === 1 ? "rms-2m" : `radio${n}`, type: "agwpe", target: "", khz: ""}); renderWlRadio();
};
$("btnWlRigAdd").onclick = () => {
  collectWlRadio(); wlRadDirty = true;
  const id = ["r1", "r2", "r3"].find(x => !wlRad.rigs.some(r => r.id === x));
  wlRad.rigs.push({id, name: "", kind: "rigctld", addr: "localhost:4532"}); renderWlRadio();
};
$("wlLinkList").addEventListener("click", async e => {
  const b = e.target.closest("button[data-act]"); if (!b) return;
  e.preventDefault();
  const el = b.closest(".radio"), i = +el.dataset.i;
  if (b.dataset.act === "del") { collectWlRadio(); wlRad.links.splice(i, 1); wlRadDirty = true; renderWlRadio(); return; }
  if (b.dataset.act === "pick") {
    const box = el.querySelector(".wlpickbox"), t = el.querySelector('[data-k="type"]').value;
    if (box.innerHTML) { box.innerHTML = ""; return; }
    box.innerHTML = `<div class="muted">${esc(T("Haetaan Winlinkin gateway-listaa Patin kautta…"))}</div>`;
    const j = await api(`/api/winlink/rmslist?type=${encodeURIComponent(t)}`);
    if (!j.ok) { box.innerHTML = `<div class="err">${esc(j.error)}</div>`; return; }
    box.innerHTML = j.list.length ? `<div class="wlpick"><table><thead><tr><th>${esc(T("Gateway"))}</th><th>${esc(T("Etäisyys"))}</th><th>${esc(T("Taajuus (kHz)"))}</th><th>${esc(T("Moodi"))}</th><th>${esc(T("Lokaattori"))}</th></tr></thead><tbody>
      ${j.list.map(g => `<tr data-call="${esc(g.call)}" data-khz="${g.khz == null ? "" : g.khz}"><td><b>${esc(g.call)}</b></td><td>${g.km ? esc(D(g.km)) + " " + esc(DIRS8()[Math.round(g.az / 45) % 8]) : ""}</td>
        <td>${g.khz == null ? "" : esc(String(g.khz))}</td><td>${esc(g.modes)}</td><td>${esc(g.grid)}</td></tr>`).join("")}</tbody></table></div>
      <div class="hint">${esc(T("Etäisyys Patin asetusten lokaattorista. Lista on Patin välimuistista; Patin oma komento rmslist --force-download päivittää sen."))}</div>`
      : `<div class="muted">${esc(T("Listalla ei ole tämän tyyppisiä gatewayta."))}</div>`;
    return;
  }
});
$("wlLinkList").addEventListener("click", e => {
  const tr = e.target.closest(".wlpick tr[data-call]"); if (!tr) return;
  const el = tr.closest(".radio");
  el.querySelector('[data-k="target"]').value = tr.dataset.call;
  const hasRig = (() => { collectWlRadio(); const t = el.querySelector('[data-k="type"]').value; return !!((wlRad.modems[t] || {}).rig); })();
  el.querySelector('[data-k="khz"]').value = hasRig ? tr.dataset.khz : "";
  el.querySelector(".wlpickbox").innerHTML = hasRig ? "" : `<div class="hint">${esc(T("Taajuus {f} kHz – aseta radio itse tälle taajuudelle tai lisää radion ohjaus, niin Pat vaihtaa sen.", {f: tr.dataset.khz}))}</div>`;
  wlRadDirty = true;
});
$("wlModemList").addEventListener("click", async e => {
  const b = e.target.closest("button[data-act=mtest]"); if (!b) return;
  e.preventDefault();
  const el = b.closest(".radio"), res = el.querySelector("[data-res]");
  if (wlRadDirty) { res.innerHTML = `<span class="warn">${esc(T("Tallenna ensin muutokset"))}</span>`; return; }
  res.textContent = T("Testataan…");
  const j = await api("/api/winlink/radio/modemtest", {type: el.dataset.t});
  res.innerHTML = j.ok ? `<span class="ok">${esc(j.message)}</span>` : `<span class="bad">${esc(j.error)}</span>`;
});
$("wlRigList").addEventListener("click", async e => {
  const b = e.target.closest("button[data-act]"); if (!b) return;
  e.preventDefault();
  const el = b.closest(".radio");
  if (b.dataset.act === "del") { collectWlRadio(); wlRad.rigs = wlRad.rigs.filter(r => r.id !== el.dataset.id); wlRadDirty = true; renderWlRadio(); return; }
  const res = el.querySelector("[data-res]");
  if (wlRadDirty) { res.innerHTML = `<span class="warn">${esc(T("Tallenna ensin muutokset"))}</span>`; return; }
  res.textContent = T("Kysytään radiolta…");
  const j = await api("/api/winlink/radio/rigtest", {id: el.dataset.id});
  res.innerHTML = j.ok ? `<span class="ok">${esc(j.message)}</span>` : `<span class="bad">${esc(j.error)}</span>`;
});
$("btnWlRadioSave").onclick = async () => {
  $("wlRadioErr").textContent = ""; collectWlRadio();
  const j = await saveCfg({winlink: {radio: wlRad}});
  if (!j.ok) { $("wlRadioErr").textContent = j.error; return; }
  S.config = j.config; wlRadDirty = false; fillWinlink();
  const c = S.config.winlink;
  if (!c.enabled || !(S.winlink && (S.winlink.running || S.winlink.demo))) {
    $("wlRadioErr").innerHTML = `<span class="warn">${esc(T("Tallennettu. Pat ei ole käynnissä – asetukset kirjoitetaan Patiin, kun painat tätä uudelleen Patin ollessa käynnissä."))}</span>`; return;
  }
  $("wlRadioErr").textContent = T("Kirjoitetaan Patiin…");
  const a = await api("/api/winlink/radio/apply", {});
  if (a.state) S.winlink = a.state;
  $("wlRadioErr").innerHTML = a.ok ? `<span class="ok">${esc(a.message)}</span>` : esc(a.error);
  renderWinlink();
};
$("btnWlPosSave").onclick = async () => {
  $("wlPosSaveErr").textContent = "";
  const j = await saveCfg({winlink: {pos_precision: $("wlPosPrec").value, pos_comment: $("wlPosComment").value, pos_auto: $("wlPosAuto").checked}});
  if (!j.ok) { $("wlPosSaveErr").textContent = j.error; return; }
  S.config = j.config; fillWinlink(); renderWinlink(); $("wlPosSaveErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("btnWlPos").onclick = async () => {
  $("wlErr").textContent = "";
  const j = await api("/api/winlink/posreport", {});
  $("wlErr").innerHTML = j.ok ? `<span class="ok">${esc(j.message)}</span>` : esc(j.error);
};
$("wlState").addEventListener("click", async e => {
  if (e.target.id !== "btnWlCopy") return;
  const ok = await copyText($("wlAddr").textContent);
  e.target.textContent = T(ok ? "Kopioitu" : "Kopiointi ei onnistunut");
  setTimeout(() => { const b = $("btnWlCopy"); if (b) b.textContent = T("Kopioi"); }, 1500);
});
$("wlBoxes").addEventListener("click", e => {
  const b = e.target.closest("button[data-box]"); if (!b) return;
  wlBox = b.dataset.box; wlSel = null; wlSig = "";
  $("wlRead").innerHTML = `<div class="empty">${esc(T("Valitse viesti listasta."))}</div>`;
  renderWinlink();
});
$("wlList").addEventListener("click", async e => {
  const tr = e.target.closest("tr[data-mid]"); if (!tr) return;
  wlSel = tr.dataset.mid; wlSelBox = wlBox; wlSig = ""; renderWinlink();
  $("wlRead").innerHTML = `<div class="empty">${esc(T("Ladataan…"))}</div>`;
  const j = await api(`/api/winlink/msg/${encodeURIComponent(wlBox)}/${encodeURIComponent(wlSel)}`);
  if (!j.ok) { $("wlRead").innerHTML = `<div class="err">${esc(j.error)}</div>`; return; }
  const m = j.message, box = wlBox;
  const att = (m.files || []).map(f => `<a href="/api/winlink/att/${encodeURIComponent(box)}/${encodeURIComponent(m.mid)}/${encodeURIComponent(f.name)}" download="${esc(f.name)}">📎 ${esc(f.name)}</a> <span class="muted">${esc(fmtBytes(f.size))}</span>`).join("<br>");
  $("wlRead").innerHTML = `<h3>${esc(m.subject || T("(ei otsikkoa)"))}</h3>
    <div class="wlhead"><span class="k">${esc(T("Lähettäjä"))}</span><span>${esc(m.from)}</span>
      <span class="k">${esc(T("Vastaanottajat"))}</span><span>${esc((m.to || []).join(", "))}</span>
      ${(m.cc || []).length ? `<span class="k">${esc(T("Kopio"))}</span><span>${esc(m.cc.join(", "))}</span>` : ""}
      <span class="k">${esc(T("Aika"))}</span><span>${esc(wlWhen(m.date))}</span></div>
    ${att ? `<div>${att}</div>` : ""}
    <pre>${esc(m.body)}</pre>
    <div class="wlact">${box === "in" || box === "archive" ? `<button data-wlact="reply">${esc(T("Vastaa"))}</button>` : ""}
      ${box === "in" ? `<button data-wlact="archive">${esc(T("Arkistoi"))}</button>` : ""}
      <button data-wlact="delete">${esc(T("Poista"))}</button><span class="err" id="wlReadErr"></span></div>`;
  $("wlRead").dataset.mid = m.mid; $("wlRead").dataset.box = box;
  $("wlRead")._msg = m;
});
function fmtBytes(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : n >= 1024 ? Math.round(n / 1024) + " kB" : n + " B"; }
$("wlRead").addEventListener("click", async e => {
  const b = e.target.closest("button[data-wlact]"); if (!b) return;
  const el = $("wlRead"), mid = el.dataset.mid, box = el.dataset.box, m = el._msg;
  if (b.dataset.wlact === "reply") {
    const subj = /^re:/i.test(m.subject || "") ? m.subject : "Re: " + (m.subject || "");
    const quoted = (m.body || "").split("\n").map(l => "> " + l).join("\n");
    wlComposeOpen(m.from, subj, `\n\n${m.from} ${wlWhen(m.date)}:\n${quoted}`, T("Vastaa"));
    return;
  }
  if (b.dataset.wlact === "delete" && !confirm(T("Poistetaanko viesti? Poistoa ei voi perua."))) return;
  const j = await api(b.dataset.wlact === "delete" ? "/api/winlink/delete" : "/api/winlink/archive", {box, mid});
  if (!j.ok) { $("wlReadErr").textContent = j.error; return; }
  wlSel = null; wlSig = ""; el.innerHTML = `<div class="empty">${esc(T(b.dataset.wlact === "delete" ? "Viesti poistettu." : "Viesti arkistoitu."))}</div>`;
});
function wlComposeOpen(to, subject, body, title) {
  $("wlTo").value = to || ""; $("wlCc").value = ""; $("wlSubject").value = subject || ""; $("wlBody").value = body || "";
  $("wlComposeTitle").textContent = title || T("Uusi viesti"); $("wlComposeErr").textContent = "";
  $("wlCompose").classList.remove("wlhide"); unfold("wl-compose");
  setTimeout(() => { (to ? $("wlBody") : $("wlTo")).focus(); if (to) $("wlBody").setSelectionRange(0, 0); }, 200);
}
$("btnWlNew").onclick = () => wlComposeOpen("", "", "", T("Uusi viesti"));
$("btnWlCancel").onclick = () => $("wlCompose").classList.add("wlhide");
async function wlSend(now) {
  $("wlComposeErr").textContent = "";
  const j = await api("/api/winlink/compose", {to: $("wlTo").value, cc: $("wlCc").value, subject: $("wlSubject").value, body: $("wlBody").value});
  if (!j.ok) { $("wlComposeErr").textContent = j.error; return; }
  $("wlCompose").classList.add("wlhide");
  wlBox = "out"; wlSel = null; wlSig = ""; $("wlRead").innerHTML = `<div class="empty">${esc(T(now ? "Viesti tallennettu, lähetetään…" : "Viesti tallennettu lähteviin."))}</div>`;
  renderWinlink();
  if (now) await wlFetch();
}
$("btnWlSendNow").onclick = () => wlSend(true);
$("btnWlQueue").onclick = () => wlSend(false);
function wlAutoWarn() {
  const W = S.winlink || {}, name = ($("wlConnect").value || "telnet").trim();
  const a = (W.aliases || []).find(x => x.name === name);
  const via = a ? a.via : (name.includes("://") ? name.split(":")[0] : name === "telnet" ? "telnet" : "");
  $("wlAutoWarn").style.display = $("wlAuto").checked && via && via !== "telnet" ? "" : "none";
}
$("wlAuto").addEventListener("change", wlAutoWarn);
$("wlConnect").addEventListener("input", wlAutoWarn);
async function wlFetch() {
  $("wlErr").textContent = "";
  const vs = $("wlVia"), via = vs.style.display === "none" ? "" : vs.value;
  const j = await api("/api/winlink/fetch", via ? {connect: via} : {});
  if (!j.ok) $("wlErr").textContent = j.error;
}
$("btnWlFetch").onclick = wlFetch;
$("btnWlStart").onclick = async () => {
  $("wlErr").textContent = ""; $("btnWlStart").disabled = true;
  const j = await api("/api/winlink/start", {});
  $("btnWlStart").disabled = false;
  $("wlErr").innerHTML = j.ok ? `<span class="ok">${esc(j.message)}</span>` : esc(j.error);
};
$("btnWlDetect").onclick = async () => {
  $("wlErr").textContent = "";
  const j = await api("/api/winlink/detect", {});
  if (!j.ok) $("wlErr").textContent = j.error; else { S.winlink = j.state; renderWinlink(); }
};
$("wlEnabled").onchange = async () => {
  const on = $("wlEnabled").checked;
  $("wlEnabledTxt").textContent = T(on ? "Päällä" : "Pois");
  const j = await saveCfg({winlink: {enabled: on}});
  if (!j.ok) { $("wlEnabled").checked = !on; $("wlEnabledTxt").textContent = T(!on ? "Päällä" : "Pois"); $("wlErr").textContent = j.error; return; }
  S.config = j.config; renderWinlink(); wlBadge();
};
$("btnWlSave").onclick = async () => {
  $("wlSaveErr").textContent = "";
  const body = {auto: $("wlAuto").checked, interval: +$("wlInterval").value, notify: $("wlNotify").checked, sms: $("wlSms").checked};
  if (!LAN_REMOTE) Object.assign(body, {url: $("wlUrl").value, pat_path: $("wlPath").value, connect: $("wlConnect").value, autostart: $("wlAutostart").checked, log_qso: $("wlLogQso").checked});
  const j = await saveCfg({winlink: body});
  if (!j.ok) { $("wlSaveErr").textContent = j.error; return; }
  S.config = j.config; fillWinlink(); $("wlSaveErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
  api("/api/winlink/detect", {}).then(r => { if (r.ok) { S.winlink = r.state; renderWinlink(); } });
};
// linkit APRS-IS-lähetyksen kytkimeen (Syötteet, tilarivi, tekstiviestiohjeet)
document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("a[data-mencfg]");
  if (!a) return;
  e.preventDefault(); showTab("aprs"); unfold("aprs-g-conn");
  setTimeout(() => { const c = $("mEnabled"); if (c) { c.focus({preventScroll: true}); c.closest(".switch").classList.add("flash"); setTimeout(() => c.closest(".switch").classList.remove("flash"), 1600); } }, 400);
});
$("btnAprsSave").onclick = async () => {
  $("aprsErr").textContent = "";
  await $("btnMsgSave").onclick();
  $("aprsErr").innerHTML = $("msgErr").innerHTML;
};
$("toAprs").onclick = e => { e.preventDefault(); showTab("aprs"); unfold("aprs-g-msg"); };
$("toMsgLog").onclick = e => { e.preventDefault(); showTab("aprs"); unfold("msg-log"); };
$("toLogCfg").onclick = e => { e.preventDefault(); showTab("lokit"); unfold("log-cfg"); };
function openSheetHelp(e) {
  if (e) e.preventDefault();
  const g = document.querySelector("#shBg .guide"); const gl = g.querySelector(`[lang="${LANG}"]`) ? LANG : "en";   // ohje kielellä, jos sellainen on, muuten englanniksi
  for (const l of ["fi", "en", "de", "es", "fr", "it", "sv", "nb", "da", "is"]) g.classList.toggle(l, l === gl);
  $("shCopied").textContent = ""; $("shBg").classList.add("open"); $("shBg").scrollTop = 0;
}
$("ciSheetHelp").onclick = openSheetHelp; $("ciSheetHelp2").onclick = openSheetHelp;
const shClose = () => $("shBg").classList.remove("open");
$("shClose").onclick = shClose;
$("shBg").addEventListener("click", e => { if (e.target === $("shBg")) shClose(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") shClose(); });
document.querySelectorAll("#shBg [data-copy]").forEach(b => b.onclick = async () => {
  const name = b.dataset.copy; $("shCopied").textContent = "";
  try {
    const r = await fetchT("/static/sheets/" + name, 15000); if (!r.ok) throw new Error(r.status);
    const ok = await copyText(await r.text());
    $("shCopied").className = ok ? "ok" : "err";
    $("shCopied").textContent = T(ok ? "{f} kopioitu leikepöydälle – liitä se Apps Script -editoriin." : "Kopiointi ei onnistunut.", {f: name});
  } catch (err) { $("shCopied").className = "err"; $("shCopied").textContent = T("Kopiointi ei onnistunut."); }
});
$("toQrzCfg").onclick = e => { e.preventDefault(); showTab("lokit"); unfold("log-cfg"); };
$("toCmdCfg").onclick = e => { e.preventDefault(); showTab("aprs"); unfold("aprs-g-msg"); };
$("btnFeedCheck").onclick = () => fetch("/api/feeds/check", {method: "POST"});
$("btnTest").onclick = async () => {
  $("aprsErr").textContent = "";
  const r = await fetch("/api/test_message", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({text: $("mTest").value})});
  const j = await r.json(); if (!j.ok) $("aprsErr").textContent = j.error;
};
$("tgBody").addEventListener("pointerdown", e => { const b = e.target.closest(".listen"); if (b) listen(Number(b.dataset.tg)); });
$("dockClose").onclick = () => listen(null);
$("btnQuit").onclick = async () => {
  if (!confirm(T("Suljetaanko Monitor for Amateur Radio? Seuranta ja hälytykset loppuvat, kunnes käynnistät ohjelman uudelleen."))) return;
  quitting = true; await fetch("/api/shutdown", {method: "POST"});
};
$("btnClear").onclick = () => fetch("/api/clear", {method: "POST"});
$("langSel").onchange = async e => {
  const l = e.target.value; setLang(l); clockTick();
  const j = await saveCfg({language: l}); if (j.ok) S.config = j.config;
  render(); showTab(TAB);
};
function fillCarCfg() {
  const c = (S.config.car) || {};
  if (document.activeElement && document.activeElement.closest && document.activeElement.closest('[data-fold="cfg-car"]')) return;
  $("carRepl").value = (c.replies || []).join("\n"); $("carSpkMsg").checked = c.speak_msgs !== false; $("carSpkTalk").checked = !!c.speak_talkers;
  $("carTrf").checked = c.traffic !== false; $("carPlanes").checked = !!c.planes; $("carShips").checked = !!c.ships;
  $("carCq").checked = !!c.cq; $("carRepOn").checked = !!c.repeaters; $("carIsOn").checked = !!c.aprs_is;
  $("carTrains").checked = !!c.trains; $("carRoadWx").checked = !!c.roadwx; $("carCams").checked = !!c.cams;
  $("carOspOn").checked = c.hotspot !== false; $("carSize").value = ["xs", "s", "m", "l"].includes(c.size) ? c.size : "m";
}
$("carSave").onclick = async () => {
  $("carErr").textContent = "";
  const j = await saveCfg({car: {replies: $("carRepl").value.split("\n").map(x => x.trim()).filter(Boolean),
    speak_msgs: $("carSpkMsg").checked, speak_talkers: $("carSpkTalk").checked,
    traffic: $("carTrf").checked, planes: $("carPlanes").checked, ships: $("carShips").checked, cq: $("carCq").checked, repeaters: $("carRepOn").checked, aprs_is: $("carIsOn").checked,
    trains: $("carTrains").checked, roadwx: $("carRoadWx").checked, cams: $("carCams").checked, hotspot: $("carOspOn").checked, size: $("carSize").value}});
  if (!j.ok) { $("carErr").textContent = j.error; return; }
  S.config = j.config; fillCarCfg(); $("carErr").innerHTML = `<span class="ok">${esc(T("Tallennettu"))}</span>`;
};
$("unitSel").onchange = async e => {
  const j = await saveCfg({units: e.target.value}); if (j.ok) S.config = j.config;
  unitLabels(); render(); showTab(TAB);
};
$("updAuto").onchange = e => saveCfg({update_check: e.target.checked});
$("updBeta").onchange = async e => { const j = await saveCfg({update_beta: e.target.checked}); if (j.ok) { S.config = j.config; api("/api/update/check", {}); } };
$("themeSel").onchange = async e => { applyTheme(e.target.value); const j = await saveCfg({theme: e.target.value}); if (j.ok) S.config = j.config; };
$("uiSel").onchange = async e => { const j = await saveCfg({ui: e.target.value}); if (j.ok) S.config = j.config; fillUi(); };
$("btnOpenBrowser").onclick = () => { const d = desk(); if (d) d.open_url(location.origin + "/"); };
$("btnUpdCheck").onclick = async () => { $("btnUpdCheck").disabled = true; await api("/api/update/check", {}); $("btnUpdCheck").disabled = false; };
$("updPill").onclick = () => { showTab("asetukset"); unfold("cfg-update"); };
$("updBox").addEventListener("click", async e => {
  if (e.target.id !== "btnUpdInstall") return;
  if (!confirm(T("Päivitetäänkö ohjelma versioon {v}? Ohjelma käynnistyy uudelleen.", {v: S.update.latest}))) return;
  e.target.disabled = true;
  await api("/api/update/install", {});
});

$("callFilter").onchange = render;
$("callSkipNote").addEventListener("click", async e => {
  if (e.target.id !== "btnNoSkip") return;
  await fetch("/api/config", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({min_duration: 0})});
  if (S) S.config.min_duration = 0; render();
});
$("callLimit").onchange = async e => {
  const n = Number(e.target.value);
  if (S) S.config.calls_limit = n;
  render();
  await fetch("/api/config", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({calls_limit: n})});
};
