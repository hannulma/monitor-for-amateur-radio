// ---------- Viestien apurit: lentoyhtiön nimi, viestit kartalla ja (väliaikainen) tallennus tiedostoon ----------
let tkAirl = {iata: {}, icao: {}};          // vendor/acars/airlines.json, ladataan tulkin mukana
function tkAirline(flight, reg) {          // lentotunnus (AY0123, BT4GL, FIN1AB) → yhtiön nimi tai "", kun tunnus on tuntematon tai epäselvä
  const f = String(flight || "").toUpperCase().replace(/\s/g, ""), m = f.match(/^(?:([A-Z]{3})|([A-Z\d]{2}))(\d[A-Z\d]{0,4})$/);
  if (!m || /^0+$/.test(m[3]) || f === String(reg || "").replace(/-/g, "").toUpperCase()) return "";          // GS0000: liikelentokoneen täyte; tunnus = rekisteri: yksityiskone
  return (m[1] ? tkAirl.icao[m[1]] : tkAirl.iata[m[2]]) || "";
}
function tkFlightCell(m) {
  const a = tkAirline(m.flight, m.reg);
  return esc(m.flight || "") + (a ? `<div class="muted acal" title="${esc(T("Yhtiö lentotunnuksen mukaan. Kone voi olla vuokrattu toiselta yhtiöltä."))}">${esc(a)}</div>` : "");
}
// --- Viimeisimmät viestit APRS-kartan alareunassa (myös koko ruudulla): lentokoneet näkyvissä ja käyttäjä on valinnut 1–3 riviä ---
function acBarRows(list, n) {          // n uusinta viestiä valituista lajeista; sama viesti kerran, vajaa vain jos se osattiin tulkita
  const out = [], seen = new Set(); for (const m of list) {
    if (out.length >= n) break; if (m.link || m.ack || !m.atc && !String(m.text || "").trim() || m.part && !tulkkaa(m) || !acKindOk("map", m)) continue;
    const k = acSame(m); if (k && seen.has(k)) continue; seen.add(k); out.push(m);
  }
  return out;
}
function acBar() {
  const el = $("covMsgs"), box = $("covMsgRows"), n = +adsbCfg().msg_rows || 0, on = n > 0 && !!(S.acars && S.acars.enabled) && !!covMap && covMap.hasLayer(covAdsb);
  const html = !on ? "" : acBarRows(ACARS, n).map(m => {
    const x = tulkkaa(m), id = m.reg || m.hex || "", al = tkAirline(m.flight, m.reg), txt = x ? x.sum.join(" · ") : String(m.text || "").replace(/\s+/g, " ").slice(0, 300);
    return `<button type="button" class="acrow" data-hex="${esc(m.hex || "")}" data-reg="${esc(m.reg || "")}" data-kind="${tkKind(m)}"><span class="muted">${esc(fmtTime(m.t))}</span><b>${esc(id)}</b>${m.flight ? `<span>${esc(m.flight)}${al ? ` <span class="muted">${esc(al)}</span>` : ""}</span>` : ""}`
      + `<span class="tx">${x ? `<b>${esc(x.title)}</b>${txt ? " · " + esc(txt) : ""}` : `<span class="muted">${esc(txt)}</span>`}</span></button>`;
  }).join("") || `<div class="hint">${esc(T(ACARS.length ? "Ei viestejä valituista lajeista." : "Ei viestejä."))}</div>`;
  acKindButtons(); if (box.dataset.h === html) return;
  if (on && el.parentElement !== covMap.getContainer()) {          // kartan sisään: napsautus ja vieritys eivät siirrä karttaa
    covMap.getContainer().appendChild(el); L.DomEvent.disableClickPropagation(el); L.DomEvent.disableScrollPropagation(el);
    new ResizeObserver(() => el.closest(".covwrap").style.setProperty("--acbar", el.offsetHeight + "px")).observe(el);          // lähdemerkintä ja koko ruudun tietoruutu nousevat kentän yläpuolelle
  }
  box.innerHTML = html; box.dataset.h = html; el.hidden = !on;
}
$("covMsgs").addEventListener("click", async e => {          // kone kartalla: kortti auki; muuten viesti löytyy Valvonta-välilehden luettelosta
  const b = e.target.closest(".acrow"); if (!b) return;
  const hx = b.dataset.hex, reg = b.dataset.reg, k = [...adsbMarkers.entries()].find(([h, m]) => (hx && h.toUpperCase() === hx) || (reg && (m._ac.reg || "") === reg));
  if (k) { covMap.panTo(k[1].getLatLng()); k[1].openPopup(); return; }
  if (fsSec) await fsToggle(fsSec);
  if (acHidden("list").includes(b.dataset.kind)) acHideOwn.list = acHidden("list").filter(x => x !== b.dataset.kind);          // napsautettu viesti näkyviin, vaikka sen laji on luettelosta piilossa
  showTab("valvonta"); $("acFind").value = reg || hx; renderAcars(); unfold("valv-acars");
});
$("adsbMsgRows").onchange = async () => {
  const j = await saveCfg({adsb: {msg_rows: +$("adsbMsgRows").value}}); if (!j.ok) return;
  S.config = j.config; acBar(); acLoad(true);
};
// --- Väliaikainen: viestit tiedostoon tulkin kehittämistä varten. Poistetaan, kun tulkki on valmis (myös /api/acars/dump ja AcarsFeed.old) ---
// Nimet peitetään niistä viestimuodoista, joissa niiden paikka tunnetaan. Vapaassa tekstissä voi silti olla nimiä, mistä käyttäjää varoitetaan.
function acMask(t) {
  const x = s => s.replace(/\p{L}/gu, "X"), nine = s => s.replace(/\d/g, "9");
  t = String(t || "").replace(/,([^,\n]{1,40}),([ \d]{0,10},)?(PF|PM|ARA|DUA|MMA|NNA)(?=,)/g, (a, name, no, role) => "," + x(name) + "," + nine(no || "") + role)
    .replace(/\b(CPT|CAPT|CAPTAIN|CMDR|CDR|F\/O|PIC|SIC|PURSER|SCCM|CREW|NAME)( ?[:=] ?)([^\n:,/]{2,40})/gi, (a, k, s, name) => k + s + x(name))
    .replace(/[\w.+-]{1,64}@[\w-]{1,63}\.[\w.-]{1,60}/g, "x@x");
  return tkReadable(t) ? t.replace(/\+\d[\d -]{7,16}\d/g, nine) : t;
}
function acDumpLevel(m, x) {          // mitä tulkki sai viestistä irti
  if (m.part && !(x && (x.sum.length || x.rows.length || x.eng.length))) return "part";
  if (!x) return tkReadable(m.text || "") ? "text" : "no";
  return !x.sum.length && !x.rows.length && !x.eng.length ? "title" : x.maybe ? "probable" : "yes";
}
function acDumpRow(m) {
  const x = tulkkaa(m), op = tkOpened(m), text = acMask(m.text), open = acMask(op), hid = open !== (op || ""), iso = t => new Date(t * 1000).toISOString().slice(0, 19) + "Z";
  const r = {t: iso(m.t), n: 1, first: iso(m.t), ok: acDumpLevel(m, x), reg: m.reg, hex: m.hex, flight: m.flight, airline: tkAirline(m.flight, m.reg), kind: m.kind, freq: m.freq, label: m.label, part: m.part ? (m.blk || []).join("") || "?" : undefined, up: m.up || undefined, msgno: m.msgno,
    title: x ? x.title : undefined, sum: x && x.sum.length ? acMask(x.sum.join(" · ")) : undefined, text: hid ? "(packed text left out: names were masked in the opened text)" : text, open: open || undefined};
  for (const k of Object.keys(r)) if (r[k] === "" || r[k] == null) delete r[k];
  return r;
}
async function acDump(msgs, only, hours) {          // → {text, n, rows, no}; samanlaiset viestit samalta koneelta yhdeksi riviksi
  const by = new Map(), rows = [], labels = {}; let i = 0;
  for (const m of msgs) {
    if (++i % 100 === 0) await new Promise(r => setTimeout(r, 0));          // pitkä luettelo: käyttöliittymä ei jumiudu
    const k = acSame(m), o = k && by.get(k); if (o) { o.n++; o.first = new Date(m.t * 1000).toISOString().slice(0, 19) + "Z"; continue; }
    const r = acDumpRow(m); if (k) by.set(k, r); rows.push(r);
  }
  const no = rows.filter(r => r.ok === "no" || r.ok === "title"); no.forEach(r => { const l = r.label || "-"; labels[l] = (labels[l] || 0) + 1; });
  const out = only ? rows.filter(r => r.ok !== "yes" && r.ok !== "probable") : rows;
  out.forEach(r => { if (r.n === 1) { delete r.n; delete r.first; } });
  const head = {about: "ACARS/VDL2 messages for improving the interpreter. ok: yes/probable = interpreted, title = only a title, text = readable text, part = incomplete message, no = not interpreted. Free text may contain names of people: do not publish this file.",
    app: S.version, created: new Date().toISOString().slice(0, 19) + "Z", hours, messages: msgs.length, rows: out.length, not_interpreted: no.length, not_interpreted_labels: labels};
  return {text: JSON.stringify(head, null, 1).replace(/\n}$/, "") + ',\n "msgs": [\n' + out.map(r => JSON.stringify(r)).join(",\n") + "\n]}\n", n: msgs.length, rows: out.length, no: no.length};
}
$("acDumpBtn").onclick = () => { $("acDump").hidden = !$("acDump").hidden; $("acDumpBtn").setAttribute("aria-expanded", String(!$("acDump").hidden)); $("acDumpMsg").textContent = ""; };
$("acDumpGo").onclick = async () => {
  const say = t => { $("acDumpMsg").textContent = t; }, hours = +$("acDumpHours").value; $("acDumpGo").disabled = true; say(T("Kootaan viestejä…"));
  try {
    tkLoad(); for (let i = 0; i < 40 && tkState === 1; i++) await new Promise(r => setTimeout(r, 250));
    const j = await api("/api/acars/dump?hours=" + hours); if (!j.ok) { say(j.error || "?"); return; }
    if (!j.msgs.length) { say(T("Ei viestejä valitulta ajalta.")); return; }
    const d = await acDump(j.msgs, $("acDumpOnly").checked, hours); let name = "";
    if (desk()) {          // oma ikkuna: tallennusikkuna hakee tiedoston palvelimelta
      const p = await api("/api/acars/dump", {text: d.text}); if (!p.ok) { say(p.error || "?"); return; }
      const r = await desk().save_file("/api/acars/dump/file"); if (!r || !r.ok) { say((r && r.error) || ""); return; }
      name = r.path;
    } else {
      const a = document.createElement("a"), t = new Date(), z = v => String(v).padStart(2, "0"); name = `acars-vdl2-${t.getFullYear()}${z(t.getMonth() + 1)}${z(t.getDate())}-${z(t.getHours())}${z(t.getMinutes())}.json`;
      a.href = URL.createObjectURL(new Blob([d.text], {type: "application/json"})); a.download = name; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
    }
    say(T("Tallennettu {f}: {n} viestiä, tulkitsematta jäi {k} erilaista. Vanhin viesti {t}.", {f: name, n: d.n, k: d.no, t: fmtTime(j.msgs[j.msgs.length - 1].t)}));
  } catch (e) { say(String(e)); } finally { $("acDumpGo").disabled = false; }
};
