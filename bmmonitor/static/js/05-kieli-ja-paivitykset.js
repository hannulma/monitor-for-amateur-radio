// ---------------- kieli ja päivitykset ----------------
const DIRS = {fi: ["P", "KO", "I", "KA", "E", "LO", "L", "LU"], en: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
              de: ["N", "NO", "O", "SO", "S", "SW", "W", "NW"], es: ["N", "NE", "E", "SE", "S", "SO", "O", "NO"],
              fr: ["N", "NE", "E", "SE", "S", "SO", "O", "NO"], it: ["N", "NE", "E", "SE", "S", "SO", "O", "NO"],
              sv: ["N", "NO", "O", "SO", "S", "SV", "V", "NV"], nb: ["N", "NØ", "Ø", "SØ", "S", "SV", "V", "NV"],
              da: ["N", "NØ", "Ø", "SØ", "S", "SV", "V", "NV"], is: ["N", "NA", "A", "SA", "S", "SV", "V", "NV"]};
function DIRS8() { return DIRS[LANG] || DIRS.en; }   // ilmansuunnat pohjoisesta myötäpäivään
function initLang() {
  let l = S.config.language;
  if (!l) { l = sysLang(); saveCfg({language: l}); }
  setLang(l); clockTick();
}
const UPD_KIND = {"windows-setup": "Windows (asennettu)", "windows-portable": "Windows (ilman asennusta)", macos: "macOS", linux: "Linux", pip: "Python (pip)"};
function renderUpdate() {
  const u = S.update; if (!u) return;
  chgBadge();
  $("updPill").style.display = u.available ? "" : "none";
  if (u.available) $("updPill").textContent = T("Päivitys {v} saatavilla", {v: u.latest});
  if (TAB !== "asetukset") return;
  const chgUnseen = chgSeen() !== u.current;
  let h = `<div>${esc(T("Asennettu versio: {v}", {v: u.current}))} <span class="muted">· ${esc(T(UPD_KIND[u.kind] || u.kind))}</span>
    <a href="#" class="chglink" id="chgOpen">${esc(T("Mitä uutta?"))}</a>${chgUnseen ? `<span class="chgnew">${esc(T("uutta"))}</span>` : ""}</div>`;
  if (u.busy) {
    const msg = {download: T("Ladataan päivitystä…"), install: T("Asennetaan…"), restart: T("Käynnistetään uudelleen…")}[u.message] || "…";
    const pct = Math.round((u.progress || 0) * 100);
    h += `<div class="note" style="margin-top:8px">${esc(msg)}${u.message === "download" ? " " + pct + " %" : ""}<div class="prog"><div style="width:${pct}%"></div></div></div>`;
  } else if (u.available) {
    h += `<div class="note" style="margin-top:8px"><b>${esc(T("Uusi versio {v} on saatavilla.", {v: u.latest}))}</b>
      ${u.changes && u.changes.length ? `<a href="#" id="chgOpenNew">${esc(T("Mitä uutta?"))}</a> · ` : ""}<a href="${esc(u.url)}" target="_blank" rel="noopener">${esc(T("Julkaisusivu"))} ↗</a><div style="margin-top:8px">`;
    if (u.auto) {
      h += `<button class="primary" id="btnUpdInstall">${esc(T("Päivitä nyt"))}</button>
        <div class="hint">${esc(T(u.kind === "windows-setup"
          ? "Uusi versio ladataan ja sen tarkistussumma tarkistetaan. Sen jälkeen asennusohjelma avautuu: vahvista asennus, niin ohjelma käynnistyy uudelleen ja tämä sivu yhdistää automaattisesti."
          : "Uusi versio ladataan, sen tarkistussumma tarkistetaan ja ohjelma käynnistyy uudelleen. Tämä sivu yhdistää automaattisesti."))}</div>`;
    } else if (u.kind === "pip" && u.asset) {
      h += `<div class="hint">${esc(T("Päivitä komennolla:"))}</div><code style="user-select:all">pip install --upgrade ${esc(u.asset.url)}</code>`;
    } else if (u.asset) {
      const hint = u.kind === "windows-portable" ? "Pura zip-tiedosto ja korvaa vanha ohjelmakansio, kun ohjelma on suljettu."
        : u.kind === "macos" ? "Sulje ohjelma, avaa levykuva ja vedä ohjelma Ohjelmat-kansioon (Korvaa)." : "Korvaa vanha ohjelmatiedosto uudella, kun ohjelma on suljettu.";
      h += `<a href="${esc(u.asset.url)}"><button class="primary">${esc(T("Lataa {name}", {name: u.asset.name}))}</button></a><div class="hint">${esc(T(hint))}</div>`;
    } else {
      h += `<a href="${esc(u.url)}" target="_blank" rel="noopener">${esc(T("Avaa julkaisusivu"))} ↗</a>`;
    }
    h += `</div></div>`;
  } else if (u.checked && !u.error) {
    h += `<div class="ok" style="margin-top:6px">${esc(T("Ohjelma on ajan tasalla (tarkistettu {ago}).", {ago: ago(u.checked)}))}</div>`;
  } else if (!u.checked) {
    h += `<div class="muted" style="margin-top:6px">${esc(T("Päivityksiä ei ole vielä tarkistettu."))}</div>`;
  }
  if (u.error && !u.busy) h += `<div class="bad" style="margin-top:6px">${esc(u.error)}</div>`;
  if ($("updBox").dataset.html !== h) { $("updBox").innerHTML = h; $("updBox").dataset.html = h; }
}
// Mitä uutta? – asennetun version muutokset ohjelman mukana tulevasta changes.json:sta,
// saatavilla olevan päivityksen muutokset palvelimen hakemina (S.update.changes)
const chgSeen = () => { try { return localStorage.getItem("bmm.chgSeen") || ""; } catch (e) { return ""; } };
let chgData = null;
function chgBadge() {
  const u = S.update; if (!u) return;
  $("chgBadge").style.display = chgSeen() !== u.current ? "" : "none";
}
const chgCmp = (a, b) => {   // versiovertailu kuten updater.parse_version
  const p = v => { const m = /^(\d+)\.(\d+)(?:\.(\d+))?(?:(a|b|rc)(\d+))?$/.exec(v || ""); if (!m) return null;
    return [+m[1], +m[2], +(m[3] || 0), {a: 0, b: 1, rc: 2}[m[4]] ?? 3, +(m[5] || 0)]; };
  const x = p(a), y = p(b); if (!x || !y) return 0;
  for (let i = 0; i < 5; i++) if (x[i] !== y[i]) return x[i] - y[i];
  return 0;
};
const chgIsBeta = v => /(a|b|rc)\d+$/.test(v || "");
function chgInstalled(list, cur) {
  // Vakaa: sen koonti. Testiversio: betat edellisen vakaan jälkeen nykyiseen asti, uusin ensin.
  list = list.filter(e => chgCmp(e.v, cur) <= 0);
  if (!chgIsBeta(cur)) { const e = list.find(e => e.v === cur && e.stable); return e ? [e] : list.slice(0, 1); }
  const st = list.find(e => e.stable && !chgIsBeta(e.v));
  return list.filter(e => !st || chgCmp(e.v, st.v) > 0);
}
function chgHtml(list) {
  const txt = x => x[LANG] || x.en || x.fi || "";
  if (!list || !list.length) return `<p class="muted">${esc(T("Tälle versiolle ei ole muutosluetteloa."))}</p>`;
  return list.map(e => {
    let h = `<h3>${esc(e.v)}${e.stable ? " · " + esc(T("vakaa")) : ""}${e.date ? ` <span class="muted" style="font-weight:normal">${esc(new Date(e.date + "T12:00:00Z").toLocaleDateString(LOC()))}</span>` : ""}</h3>`;
    if (e.stable) h += `<div class="hint">${esc(T("Koonti edellisen vakaan version jälkeen"))}</div>`;
    for (const [k, title] of [["new", "Uutta"], ["fixed", "Korjattu"]]) {
      if (e[k] && e[k].length) h += `<h4>${esc(T(title))}</h4><ul>${e[k].map(x => `<li>${esc(txt(x))}</li>`).join("")}</ul>`;
    }
    return h;
  }).join("");
}
async function chgOpen(which) {
  const u = S.update || {};
  let list, title;
  if (which === "new") { list = u.changes || []; title = T("Mitä uutta versiossa {v}?", {v: u.latest}); }
  else {
    if (!chgData) {
      try { chgData = await (await fetchT(`/static/changes.json?v=${encodeURIComponent(u.current || "")}`, 15000)).json(); }
      catch (e) { chgData = {versions: []}; }
    }
    list = chgInstalled((chgData.versions || []).slice().sort((a, b) => chgCmp(b.v, a.v)), u.current);
    title = chgIsBeta(u.current) ? T("Mitä uutta? (testiversiot edellisen vakaan jälkeen)") : T("Mitä uutta versiossa {v}?", {v: u.current});
    try { localStorage.setItem("bmm.chgSeen", u.current); } catch (e) {}
    chgBadge(); $("updBox").dataset.html = ""; renderUpdate();
  }
  $("chgTitle").textContent = title;
  $("chgBody").innerHTML = chgHtml(list);
  $("chgBg").classList.add("open"); $("chgBg").scrollTop = 0;
}
const chgClose = () => $("chgBg").classList.remove("open");
$("chgClose").onclick = chgClose;
$("chgBg").addEventListener("click", e => { if (e.target === $("chgBg")) chgClose(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") chgClose(); });
$("updBox").addEventListener("click", e => {
  const a = e.target.closest("#chgOpen, #chgOpenNew"); if (!a) return;
  e.preventDefault(); chgOpen(a.id === "chgOpenNew" ? "new" : "installed");
});
window.bmmStarted = true; window.bmmStage = "yhteys";
if (window.bmmSplash) bmmSplash.set(bmmSplash.texts[1]);
let firstSnapshot = true, quitting = false, bootVersion = null;
// Selaimen virheet ja yhteystapahtumat ohjelman lokiin (vianetsintä esim. tabletilla)
function clientLog(msg) {
  try { fetch("/api/clientlog", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({msg: String(msg).slice(0, 500)})}); } catch (e) { /* ei lokia */ }
}
window.addEventListener("error", e => clientLog("JS: " + e.message + " @" + (e.lineno || "?") + " " + navigator.userAgent));
window.addEventListener("unhandledrejection", e => clientLog("JS (promise): " + (e.reason && e.reason.message || e.reason)));
let wsOk = false, pollMode = false, wsFails = 0;
function onSnapshot(text) {
  const msg = JSON.parse(text);
  if (msg.type === "delta") {               // vain muuttuneet osat: yhdistetään edelliseen tilaan
    if (!S) return;                         // (ei pitäisi tapahtua: ensimmäinen viesti on aina koko tila)
    delete msg.type; Object.assign(S, msg);
  } else S = msg;
    offset = S.now - Date.now() / 1000;
    if (bootVersion && S.version !== bootVersion) { location.reload(); return; }   // päivitetty versio -> uusi sivu
    bootVersion = bootVersion || S.version;
    $("betaPill").style.display = /(a|b|rc)\d+$/.test(S.version || "") ? "" : "none";
    if (firstSnapshot) { firstSnapshot = false; applyTheme(S.config.theme); initLang(); seenAlerts = lastNotified = maxAlertSeq(); showTab(TAB); if (HASH[2]) unfold(HASH[2]); safe(maybeOnboard); }
    if (!window.bmmGotState) { window.bmmGotState = true; if (window.bmmSplash) bmmSplash.hide(); }
    handleAlerts();
    safe(renderPair);                       // myös piilossa: yhdistämispyyntö ilmoitetaan heti
    render();
}
// Varatie: jos WebSocket ei aukea (esim. jokin selain tai verkko estää sen), tila haetaan HTTP:llä 1,5 s välein.
