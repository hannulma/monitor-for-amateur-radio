// ---------------- varmuuskopiot: asetukset ja yhteysloki kerran vuorokaudessa (Ohjelma → Varmuuskopiot) ----------------
let buItems = null, buSeen = "", buGo = null;
const buPost = async (body, url = "/api/backup") => {
  const r = await (await fetch(url, body instanceof Blob ? {method: "POST", body}
    : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)})).json();
  if (!r.ok) throw new Error(r.error || "?");
  return r;
};
const buTime = t => new Date(t * 1000).toLocaleString(LOC(), {dateStyle: "medium", timeStyle: "short"});
const buSize = b => b >= 1e6 ? T("{n} Mt", {n: dec((b / 1e6).toFixed(1))}) : T("{n} kt", {n: Math.max(1, Math.round(b / 1e3))});
function buMsg(text, ok) { $("buErr").innerHTML = text ? `<span class="${ok ? "ok" : ""}">${esc(text)}</span>` : ""; }
function fillBackup() {
  const c = S.config.backup || {};
  $("buOn").checked = c.on !== false;
  if (document.activeElement !== $("buDir")) $("buDir").value = c.dir || "";
}
function buAsk(text, go) { buGo = go; $("buAskTxt").textContent = text; $("buAsk").style.display = go ? "" : "none"; if (go) $("btnBuYes").focus(); }
async function buLoad() {
  try {
    const j = await (await fetch("/api/backup")).json(); if (!j.ok) return;
    buItems = j.items; $("buState").dataset.now = j.now;
    $("buTbl").style.display = j.items.length ? "" : "none";
    $("buList").innerHTML = j.items.map((i, n) => `<tr data-n="${n}"><td>${esc(buTime(i.t))}</td><td class="num">${i.qsos == null ? "–" : i.qsos.toLocaleString(LOC())}</td>`
      + `<td>${esc(i.version || "–")}</td><td class="num">${esc(buSize(i.size))}</td><td>`
      + (i.ok ? `<button data-do="settings">${esc(T("Palauta asetukset"))}</button><button data-do="log"${i.qsos ? "" : " disabled"}>${esc(T("Palauta loki"))}</button>`
        + `<a href="/api/backup/file?name=${encodeURIComponent(i.name)}" download>${esc(T("Lataa"))}</a>` : `<span class="bad">${esc(T("rikki"))}</span>`) + `</td></tr>`).join("");
  } catch (e) { /* seuraava päivitys yrittää uudelleen */ }
}
function renderBackup() {
  const b = S.backup; if (!b || LAN_REMOTE) return;
  const open = TAB === "asetukset" && $("buState").offsetParent !== null;
  const last = !b.last ? T("Varmuuskopiota ei ole vielä tehty.") : T("Viimeisin kopio: {t}", {t: buTime(b.last)}) + (b.checked && b.checked - b.last > 3600 ? " · " + T("sen jälkeen ei muutoksia ({t})", {t: buTime(b.checked)}) : "");
  const h = b.busy ? esc(T("Varmuuskopiota tehdään…")) : esc(last) + (b.error ? `<br><span class="bad">${esc(T("Varmuuskopio epäonnistui: {e}", {e: b.error}))}</span>` : "")
    + (b.dir_error ? `<br><span class="bad">${esc(T("Kopio omaan kansioon epäonnistui: {e}", {e: b.dir_error}))}</span>` : "");
  if ($("buState").dataset.h !== h) { $("buState").dataset.h = h; $("buState").innerHTML = h; }
  const key = [b.last, b.checked, b.busy].join();
  if (open && !b.busy && key !== buSeen) { buSeen = key; buLoad(); }
}
// Ohjelma löysi käynnistyessään rikkinäisen tiedoston: kerrotaan, mitä tehtiin, kunnes käyttäjä kuittaa
function renderRescue() {
  const r = (S.config || {}).rescued, out = [];
  if (r && !LAN_REMOTE) {
    const c = r.cfg, l = r.log;
    if (c) out.push(c.from === "bak" ? T("Asetustiedosto oli rikki. Ohjelma otti käyttöön edellisen tallennetun version, josta voi puuttua viimeisin muutos.")
      : c.from === "backup" ? T("Asetustiedosto oli rikki. Ohjelma palautti asetukset varmuuskopiosta. Tarkista viimeisimmät muutokset ja syötä tarvittaessa avaimet ja salasanat uudelleen.")
        : T("Asetustiedosto oli rikki, eikä siitä löytynyt ehjää kopiota. Ohjelma käyttää oletusasetuksia."));
    if (l) out.push(l.from ? T("Yhteysloki oli rikki. Ohjelma palautti sen varmuuskopiosta: {n} yhteyttä.", {n: l.qsos}) : T("Yhteysloki oli rikki, eikä siitä löytynyt varmuuskopiota. Uusi loki on tyhjä."));
    if (r.rx) out.push(T("APRS-vastaanoton historia oli rikki, ja ohjelma aloitti uuden."));
    const f = [c, l, r.rx].map(x => x && x.broken).filter(Boolean);
    if (f.length) out.push(T("Rikkinäinen tiedosto on tallessa ohjelman tietokansiossa: {f}", {f: f.join(", ")}));
  }
  const h = out.length ? `<b>${esc(T("Ohjelma korjasi rikkinäisen tiedoston {t}", {t: buTime(r.t)}))}</b><br>${out.map(esc).join("<br>")}<br><button id="btnRecOk">${esc(T("Selvä"))}</button> <button id="btnRecGo">${esc(T("Varmuuskopiot"))}</button>` : "";
  const el = $("recBar"); if (el.dataset.h === h) return;
  el.dataset.h = h; el.innerHTML = h; el.hidden = !h;
  if (h) {
    $("btnRecOk").onclick = async () => { try { S.config = (await buPost({op: "seen"})).config; renderRescue(); } catch (e) { /* ilmoitus jää näkyviin */ } };
    $("btnRecGo").onclick = () => helpGoTarget("cfg-backup");
  }
}
async function buSave(part) {
  buMsg("");
  const j = await saveCfg({backup: part});
  if (j.ok) { S.config = j.config; fillBackup(); buMsg(T("Tallennettu"), true); setTimeout(() => buMsg(""), 2500); } else buMsg(j.error);
  return j.ok;
}
$("buOn").onchange = () => buSave({on: $("buOn").checked});
$("btnBuDir").onclick = async () => { if (await buSave({dir: $("buDir").value}) && $("buDir").value.trim() && buItems && buItems.length) buRun($("btnBuDir"), {op: "make"}); };
async function buRun(btn, body, done) {
  btn.disabled = true; buMsg("");
  try { const r = await buPost(body); buMsg(done ? done(r) : T("Varmuuskopio tallennettu"), true); buSeen = ""; await buLoad(); return r; }
  catch (e) { buMsg(e.message); return null; } finally { btn.disabled = false; }
}
$("btnBuNow").onclick = () => buRun($("btnBuNow"), {op: "make"});
$("btnBuAdd").onclick = () => { $("buFile").value = ""; $("buFile").click(); };
$("buFile").onchange = async () => {
  const f = $("buFile").files[0]; if (!f) return;
  buMsg("");
  try { await buPost(f, "/api/backup/import"); buMsg(T("Varmuuskopio on nyt luettelossa."), true); buSeen = ""; await buLoad(); } catch (e) { buMsg(e.message); }
};
$("btnBuNo").onclick = () => buAsk("", null);
$("btnBuYes").onclick = () => { const go = buGo; buAsk("", null); if (go) go(); };
$("buList").onclick = e => {
  const b = e.target.closest("button[data-do]"); if (!b) return;
  const i = buItems[+b.closest("tr").dataset.n], t = buTime(i.t);
  if (b.dataset.do === "log") {
    buAsk(T("Palautetaanko yhteysloki ajalta {t}? Kopiossa on {n} yhteyttä ja nykyisessä lokissa {m}. Ohjelma tallentaa nykyisen lokin ensin omaksi varmuuskopiokseen.", {t, n: i.qsos, m: $("buState").dataset.now}),
      () => buRun(b, {op: "log", name: i.name}, r => T("Yhteysloki palautettu: {n} yhteyttä.", {n: r.qsos})));
  } else {
    buAsk(T("Palautetaanko asetukset ajalta {t}? Nykyiset avaimet ja salasanat säilyvät. Sivu latautuu palautuksen jälkeen uudelleen.", {t}), async () => {
      const r = await buRun(b, {op: "settings", name: i.name}, x => T("Asetukset palautettu.") + ((x.failed || []).length ? " " + T("Osa asetuksista ohitettiin: {x}", {x: x.failed.map(f => `${f.key}: ${f.error}`).join("; ")}) : ""));
      if (r) setTimeout(() => location.reload(), (r.failed || []).length ? 6000 : 1200);
    });
  }
};
