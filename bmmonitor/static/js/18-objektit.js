// Omat APRS-objektit (0.52): lomake, taulukko ja merkit kartalla. Tila: S.station.objects; POST /api/station/object {action: save|send|remove}.
const OWN = {old: null, at: null, sym: "/.", map: null, mark: null, back: null, busy: false};
const OWN_HOURS = [[1, "1 h"], [4, "4 h"], [12, "12 h"], [24, "24 h"], [72, "3 vrk"], [168, "7 vrk"], [0, "kunnes poistan"]];
const OWN_ROUTES = {rf: "Radio", is: "APRS-IS", both: "Radio ja APRS-IS"};
const ownList = () => ((S && S.station && S.station.objects) || []);
const ownView = () => document.body.classList.contains("viewonly");
let covOwn = null;

function ownWhen(o) {         // tila yhdellä rivillä
  if (o.kill != null) return T("poistetaan muiden kartoilta");
  const now = Date.now() / 1000;
  return [o.last ? T("lähetetty {a}", {a: ago(o.last)}) : T("ei lähetetty vielä"), o.next > now && o.last ? T("seuraava {d} kuluttua", {d: folDur(o.next - now)}) : "",
    o.until ? T("voimassa {t} asti", {t: fmtShort(o.until)}) : ""].filter(Boolean).join(" · ");
}
const folDur = s => s < 90 ? Math.max(1, Math.round(s)) + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h";
const ownBtns = o => ownView() || o.kill != null ? "" : `<button type="button" data-ownedit="${esc(o.name)}">${esc(T("Muokkaa"))}</button> <button type="button" data-ownsend="${esc(o.name)}">${esc(T("Lähetä nyt"))}</button> <button type="button" data-owndel="${esc(o.name)}">${esc(T("Poista"))}</button>`;
let ownSig = "";
function renderObjects() {
  const l = ownList(), me = myPos();
  if (TAB === "aprs") {
    $("ownCount").textContent = l.length ? `(${l.length})` : ""; $("ownNew").hidden = ownView(); $("ownTable").hidden = !l.length; $("ownHint").hidden = !!l.length;
    const h = l.map(o => `<tr><td>${symHtml(o.sym, 20)} <b>${esc(o.name)}</b></td><td>${esc(o.comment || "")}</td><td>${me ? esc(distBear(me, [o.lat, o.lon])) : ""}</td>
      <td>${esc(T(OWN_ROUTES[o.route]))}</td><td class="muted">${esc(ownWhen(o))}${o.error ? `<div class="bad">${esc(o.error)}</div>` : ""}</td><td class="num ownbtns">${ownBtns(o)}</td></tr>`).join("");
    if ($("ownBody").dataset.h !== h) { $("ownBody").dataset.h = h; $("ownBody").innerHTML = h; }
    if (l.length && !SYM) symLoad().then(() => { $("ownBody").dataset.h = ""; });
  }
  const sig = JSON.stringify([l.map(o => [o.name, o.lat, o.lon, o.sym, o.kill == null]), covSymOn(), !!SYM]);
  if (covMap && sig !== ownSig) { ownSig = sig; ownMarks(); renderExtra(); }
}
function ownMarks() {
  if (!covOwn) covOwn = L.layerGroup().addTo(covMap);
  markSync(covMap, covOwn, ownList().filter(o => o.kill == null).map(o => ({id: o.name, at: [o.lat, o.lon], icon: () => staIcon("obj", false, false, o.sym), label: esc(o.name), perm: true, cls: "covlbl own", z: 500,
    popup: () => { const x = ownList().find(y => y.name === o.name) || o; return `<b>${esc(x.name)}</b> <span class="muted">${esc(T("Oma objekti"))}</span><br>${x.comment ? esc(x.comment) + "<br>" : ""}<span class="muted">${esc(ownWhen(x))}</span>${x.error ? `<br><span class="bad">${esc(x.error)}</span>` : ""}<div class="popbtns">${ownBtns(x)}</div>`; }})));
}
const ownHas = n => ownList().some(o => o.name === n);
function ownMapMenu(e) {      // pitkä painallus tai hiiren oikea painike kartalla
  if (ownView() || (covMeasure && covMeasure.active)) return;
  const ll = e.latlng.wrap(), b = document.createElement("div");
  b.innerHTML = `<div class="muted">${ll.lat.toFixed(5)}, ${ll.lng.toFixed(5)}</div><div class="popbtns"><button type="button" class="linkbtn">＋ ${esc(T("Uusi objekti tähän"))}</button></div>`;
  b.querySelector("button").onclick = () => { covMap.closePopup(); ownOpen(null, [ll.lat, ll.lng]); };
  L.popup().setLatLng(e.latlng).setContent(b).openOn(covMap);
}

// ---------- lomake ----------
function ownPlace() { const to = fsSec || document.body; if ($("ownBg").parentElement !== to) to.append($("ownBg")); }
function ownClose() { $("ownBg").classList.remove("open"); if (OWN.back && document.contains(OWN.back)) OWN.back.focus(); }
function ownSymShow() { $("ownSymIco").innerHTML = symHtml(OWN.sym, 24); $("ownSymName").textContent = symName(OWN.sym) || OWN.sym; }
function ownAt(at, view) {
  OWN.at = at; const me = myPos();
  $("ownPos").textContent = at ? `${at[0].toFixed(5)}, ${at[1].toFixed(5)}${me ? " · " + distBear(me, at) : ""}` : T("Valitse paikka klikkaamalla karttaa.");
  if (!OWN.map) return;
  if (OWN.mark) { OWN.mark.remove(); OWN.mark = null; }
  if (at) OWN.mark = L.marker(at, {icon: staIcon("obj", false, false, OWN.sym), keyboard: false}).addTo(OWN.map);
  if (view) OWN.map.setView(at || covHome() || [60.2, 24.9], at ? 13 : 7, {animate: false});
}
async function ownOpen(name, at) {
  const o = name ? ownList().find(x => x.name === name) : null, rf = ((S.aprsrx || {}).routes || {}).tx || [];
  OWN.back = document.activeElement; OWN.old = o ? o.name : null; OWN.sym = o ? o.sym : "/.";
  $("ownTitle").textContent = T(o ? "Muokkaa objektia" : "Uusi objekti"); $("ownErr").textContent = "";
  $("ownName").value = o ? o.name : ""; $("ownComment").value = o ? o.comment : ""; ownChars();
  $("ownHours").innerHTML = OWN_HOURS.map(([v, t]) => `<option value="${v}">${esc(T(t))}</option>`).join(""); $("ownHours").value = String(o ? o.hours : 4);
  $("ownEvery").value = String(o ? o.every : 30); $("ownRoute").value = o ? o.route : rf.length ? "rf" : "is";
  $("ownGo").textContent = T(o ? "Tallenna ja lähetä" : "Lähetä kartalle");
  ownPlace(); $("ownBg").classList.add("open"); $("ownBg").scrollTop = 0;
  await symLoad(); ownSymShow();
  if (!OWN.map) {
    OWN.map = L.map("ownMap", {worldCopyJump: true}).setView([60.2, 24.9], 7); baseRegister("ownobj", OWN.map, {minZoom: 2, maxZoom: 18});
    OWN.map.on("click", e => { const p = e.latlng.wrap(); ownAt([+p.lat.toFixed(5), +p.lng.toFixed(5)]); });
  }
  OWN.map.invalidateSize(); ownAt(o ? [o.lat, o.lon] : at || null, true);
  $("ownName").focus();
}
function ownChars() { $("ownLeft").textContent = `${$("ownComment").value.length} / 43`; }
$("ownComment").oninput = ownChars;
$("ownNew").onclick = () => ownOpen(null, null);
$("ownCancel").onclick = ownClose;
$("ownBg").addEventListener("mousedown", e => { if (e.target === $("ownBg")) ownClose(); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("ownBg").classList.contains("open") && !$("symBg").classList.contains("open")) { e.stopPropagation(); ownClose(); } }, true);
$("ownSymBtn").onclick = () => symOpen({get: () => OWN.sym, set: c => { OWN.sym = c; ownSymShow(); ownAt(OWN.at); }});
async function ownPost(body, btn) {
  if (btn) btn.disabled = true;
  const j = await api("/api/station/object", body);
  if (btn) btn.disabled = false;
  if (j.ok && S.station) { S.station.objects = j.objects; renderObjects(); }
  return j;
}
$("ownGo").onclick = async () => {
  $("ownErr").textContent = "";
  if (!OWN.at) { $("ownErr").textContent = T("Valitse objektin paikka kartalta"); return; }
  const j = await ownPost({action: "save", old: OWN.old || "", name: $("ownName").value, comment: $("ownComment").value, sym: OWN.sym, lat: OWN.at[0], lon: OWN.at[1],
    hours: +$("ownHours").value, every: +$("ownEvery").value, route: $("ownRoute").value}, $("ownGo"));
  if (!j.ok) { $("ownErr").textContent = j.error || "?"; return; }
  if (j.warn) { OWN.old = $("ownName").value.trim(); $("ownErr").textContent = T("Objekti on tallessa, mutta lähetys ei onnistunut: {e}. Ohjelma yrittää uudelleen.", {e: j.warn}); return; }
  ownClose();
};
document.addEventListener("click", async e => {
  const b = e.target.closest && e.target.closest("[data-ownedit], [data-ownsend], [data-owndel]"); if (!b) return;
  if (b.dataset.ownedit) { if (covMap) covMap.closePopup(); ownOpen(b.dataset.ownedit); return; }
  if (b.dataset.owndel) { if (covMap) covMap.closePopup(); await ownPost({action: "remove", name: b.dataset.owndel}, b); return; }
  await ownPost({action: "send", name: b.dataset.ownsend}, b);          // virhe näkyy objektin rivillä
});
