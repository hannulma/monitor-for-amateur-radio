// ---------------- check-in ----------------
const CI_NETS = {244: "Suomi", 248: "Viro", 91: "Worldwide"};
const ciRows = new Map();
let ciRoundKey = null, ciNewBelow = 0, ciLogSig = "";
let ciShowDone = false;
try { ciShowDone = localStorage.getItem("bmm.ciShowDone") === "1"; } catch (e) { ciShowDone = false; }
function ciCfg() { return S.config.checkin || {}; }
function fillCheckinForm() {
  const c = S.checkin; if (!c) return;
  const tgs = [...new Set([...(c.nets || [244, 248, 91]), ...(c.tg ? [c.tg] : []), ...(ciCfg().tg ? [ciCfg().tg] : [])])];
  const cur = c.active ? c.tg : (ciCfg().tg || 244);
  $("ciTg").innerHTML = tgs.map(t => `<option value="${t}">TG ${t}${CI_NETS[t] ? " · " + esc(T(CI_NETS[t])) : ""}</option>`).join("")
    + `<option value="other">${esc(T("Muu puheryhmä…"))}</option>`;
  $("ciTg").value = String(cur);
  $("ciTgOther").style.display = "none";
  if (c.active) {
    $("ciRound").value = c.round || ""; $("ciDate").value = c.date || ""; $("ciOp").value = c.operator || "";
  } else {
    const r = String(c.round || "");
    $("ciRound").value = /^\d+$/.test(r) ? String(+r + 1) : "";
    const d = new Date(); $("ciDate").value = `${d.getDate()}.${d.getMonth() + 1}.${d.getFullYear()}`;
    $("ciOp").value = ciCfg().operator || ((S.config.messaging && S.config.messaging.login) || "").split("-")[0];
  }
}
$("ciTg").onchange = () => { const o = $("ciTg").value === "other"; $("ciTgOther").style.display = o ? "" : "none"; if (o) $("ciTgOther").focus(); };
$("ciStart").onclick = async () => {
  const c = S.checkin;
  if (c && c.log && c.log.length && !confirm(T("Aloitetaanko uusi kierros? Edellisen kierroksen loki on tallessa CSV-tiedostona."))) return;
  const tg = $("ciTg").value === "other" ? $("ciTgOther").value : $("ciTg").value;
  const j = await api("/api/checkin", {action: "start", tg, round: $("ciRound").value, date: $("ciDate").value, operator: $("ciOp").value});
  $("ciErr").textContent = j.ok ? "" : j.error;
  if (j.ok) { S.checkin = j.checkin; renderCheckin(); $("ciQ").focus(); }
};
$("ciStopHead").onclick = () => $("ciStop").click();
$("ciStop").onclick = async () => {
  if (!confirm(T("Päätetäänkö kierros? Loki tallennetaan CSV-tiedostona."))) return;
  const j = await api("/api/checkin", {action: "stop"}); if (j.ok) { S.checkin = j.checkin; fillCheckinForm(); renderCheckin(); }
};
function ciMatches(q) {
  q = q.trim().toUpperCase();
  return q ? S.checkin.stations.filter(st => st.call.includes(q)) : [];
}
async function ciToggle(call) {
  const c = S.checkin, st = c.stations.find(x => x.call === call); if (!st) return;
  let j;
  if (st.nro) {
    const msg = st.nro <= c.copied_upto
      ? T("Perutaanko aseman {c} kirjaus (NRO {n})? Rivi on jo kopioitu taulukkoon – sen jälkeiset numerot siirtyvät yhdellä.", {c: call, n: st.nro})
      : T("Perutaanko aseman {c} kirjaus (NRO {n})?", {c: call, n: st.nro});
    if (!confirm(msg)) return;
    j = await api("/api/checkin", {action: "unlog", call});
  } else {
    j = await api("/api/checkin", {action: "log", call});
  }
  if (j.ok) { S.checkin = j.checkin; renderCheckin(); } else alert(j.error);
}
$("ciQ").addEventListener("input", () => {
  renderCheckin();
  const m = ciMatches($("ciQ").value).find(st => !st.nro) || ciMatches($("ciQ").value)[0];
  if (m && ciRows.get(m.call)) ciRows.get(m.call).scrollIntoView({block: "nearest"});
});
$("ciQ").addEventListener("keydown", async e => {
  if (e.key === "Escape") { $("ciQ").value = ""; renderCheckin(); return; }
  if (e.key !== "Enter") return;
  const q = $("ciQ").value.trim().toUpperCase(), all = ciMatches(q), open = all.filter(st => !st.nro);
  const exact = open.find(st => st.call === q);
  const pick = exact || (open.length === 1 ? open[0] : null);
  if (pick) { await ciToggle(pick.call); $("ciQ").value = ""; renderCheckin(); }
  else if (open.length > 1) { $("ciErr").textContent = T("Haku osuu {n} asemaan – tarkenna", {n: open.length}); setTimeout(() => { $("ciErr").textContent = ""; }, 4000); }
});
$("ciList").addEventListener("click", e => {
  const b = e.target.closest("button[data-call]"); if (b) { ciToggle(b.dataset.call); return; }
  const c = e.target.closest(".ccall"); if (c) openStation(c.textContent);
});
$("ciList").addEventListener("scroll", () => {
  const l = $("ciList"); if (l.scrollTop + l.clientHeight >= l.scrollHeight - 8) { ciNewBelow = 0; ciNewBtn(); }
});
$("ciRepeat").addEventListener("click", e => {
  const b = e.target.closest("button[data-call]"); if (!b) return;
  const lr = [...$("ciLog").querySelectorAll("tr[data-call]")].find(t => t.dataset.call === b.dataset.call);
  const hr = ciRows.get(b.dataset.call);
  const row = lr || (hr && !hr.classList.contains("gone") ? hr : null); if (!row) return;
  row.scrollIntoView({block: "center", behavior: "smooth"});
  row.classList.remove("flash"); void row.offsetWidth; row.classList.add("flash");
});
$("ciNew").onclick = () => { const l = $("ciList"); l.scrollTop = l.scrollHeight; ciNewBelow = 0; ciNewBtn(); };
function ciNewBtn() {
  $("ciNew").style.display = ciNewBelow ? "" : "none";
  $("ciNew").textContent = T("↓ {n} uutta asemaa listan lopussa", {n: ciNewBelow});
}
function ciSet(el, sel, txt) { const x = el.querySelector(sel); if (x.textContent !== txt) x.textContent = txt; }
function ciRowHtml() {
  return `<span class="cidx muted"></span><span class="cst"></span><span><span class="ccall"></span><span class="cname"></span></span>
    <span class="cvia"></span><span class="ckunta"></span><span class="ckeys muted"></span><span><button class="cibtn"></button></span>`;
}
function renderCheckin() {
  const c = S.checkin; if (!c) return;
  const tNow = now();
  // yläpalkki
  ["ciTg", "ciTgOther", "ciRound", "ciDate", "ciOp"].forEach(id => { $(id).disabled = c.active; });
  $("ciStart").style.display = c.active ? "none" : "";
  $("ciStop").style.display = c.active ? "" : "none";
  $("ciHead").style.display = c.active ? "" : "none";   // näkyy vain, kun osio on pienennetty (.foldonly)
  if (c.active) $("ciHeadRun").textContent = T("● Kierros {r} käynnissä · TG {tg} · {d}", {r: c.round, tg: c.tg, d: dur(tNow - c.started)});
  $("ciRun").style.display = c.active ? "" : "none";
  if (c.active) $("ciRun").textContent = T("● Kierros {r} käynnissä · TG {tg} · {d}", {r: c.round, tg: c.tg, d: dur(tNow - c.started)});
  $("ciState").textContent = !c.active && c.ended ? T("Kierros {r} päättyi {t}", {r: c.round, t: fmtShort(c.ended)}) : "";
  const logged = c.log.length, heard = c.stations.length;
  $("ciStats").innerHTML = [[logged, "kirjattu", ""], [heard - logged, "odottaa", "warn"], [heard, "kuultu verkossa", ""], [c.unique_repeaters, "eri toistinta", ""]]
    .map(([v, l, cls]) => `<div><div class="v ${cls}">${esc(v)}</div><div class="l">${esc(T(l))}</div></div>`).join("");
  $("ciArchive").textContent = T("Päättyneet kierrokset tallentuvat kansioon {p}", {p: c.archive});
  renderSheet(c);
  // kuullut asemat: rivit luodaan kerran ja päivitetään paikallaan
  const key = `${c.started}:${c.tg}`, list = $("ciList");
  if (key !== ciRoundKey) { list.innerHTML = ""; ciRows.clear(); ciRoundKey = key; ciNewBelow = 0; }
  $("ciEmpty").style.display = heard ? "none" : "";
  $("ciEmpty").textContent = c.active ? T("Odotetaan ensimmäistä asemaa puheryhmässä {tg}…", {tg: c.tg}) : T("Aloita kierros, niin puheryhmässä avaavat asemat tulevat tähän.");
  const q = $("ciQ").value.trim().toUpperCase(), own = (c.operator || "").toUpperCase();
  let shown = 0;
  for (const st of c.stations) {
    let row = ciRows.get(st.call);
    if (!row) {
      const atBottom = list.scrollTop + list.clientHeight >= list.scrollHeight - 8;
      row = document.createElement("div"); row.className = "cirow"; row.innerHTML = ciRowHtml();
      list.appendChild(row); ciRows.set(st.call, row);
      if (!atBottom && ciRows.size > 1) ciNewBelow++;
    }
    ciSet(row, ".cidx", String(st.idx));
    ciSet(row, ".ccall", st.call);
    ciSet(row, ".cname", st.name || "");
    ciSet(row, ".cvia", st.via || "");
    row.querySelector(".cvia").title = st.dev || "";
    ciSet(row, ".ckunta", st.kunta || "");
    ciSet(row, ".ckeys", String(st.keys));
    const badges = (st.on_air ? `<span class="cibadge air">${esc(T("LÄHETYS"))}</span>` : "")
      + (st.overlap ? `<span class="cibadge ovl">${esc(T("päällekkäin"))}${st.overlap > 1 ? " ×" + esc(st.overlap) : ""}</span>` : "")
      + (!st.nro && tNow - st.first < 60 ? `<span class="cibadge new">${esc(T("uusi"))}</span>` : "");
    const stEl = row.querySelector(".cst"); if (stEl.dataset.h !== badges) { stEl.innerHTML = badges; stEl.dataset.h = badges; }
    row.classList.toggle("live", !!st.on_air);
    row.classList.toggle("done", !!st.nro);
    row.classList.toggle("match", !!q && st.call.includes(q));
    const show = !st.nro || ciShowDone || (!!q && st.call.includes(q));   // kirjattu näkyy haulla tai valinnalla
    if (row.classList.contains("gone") === show) row.classList.toggle("gone", !show);
    if (show) shown++;
    const b = row.querySelector("button");
    const label = st.nro ? `✓ NRO ${st.nro}${st.by && st.by !== own ? " · " + st.by : ""}` : T("Kuultu – kirjaa");
    if (b.textContent !== label) b.textContent = label;
    b.dataset.call = st.call;
    b.className = "cibtn " + (st.nro ? "logged" : "log");
    b.title = st.nro ? T("Peru kirjaus") : T("Kirjaa {c} lokiin", {c: st.call});
  }
  ciNewBtn();
  if (heard && !shown) { $("ciEmpty").style.display = ""; $("ciEmpty").textContent = T("Kaikki kuullut asemat on kirjattu. Uudet asemat tulevat tähän."); }
  const hiddenDone = ciShowDone ? 0 : c.stations.filter(st => st.nro && !(q && st.call.includes(q))).length;
  // jo kirjattu asema lähettää uudelleen: ilmoitus lokin yläpuolelle (enintään 3, uusin ensin)
  const again = c.stations.filter(st => st.nro && (st.on_air || tNow - st.last < 30) && st.keys > 1)
    .sort((a, b) => (b.on_air - a.on_air) || (b.last - a.last)).slice(0, 3);
  const rh = again.map(st => `<button class="cirepeat${st.on_air ? " live" : ""}" data-call="${esc(st.call)}">`
    + esc(T("{c} (NRO {n}, jo kirjattu)", {c: st.call, n: st.nro}))
    + `<span class="when">${esc(st.on_air ? T("lähettää nyt") : T("lähetti {ago}", {ago: ago(st.last)}))}</span></button>`).join("");
  if ($("ciRepeat").dataset.h !== rh) { $("ciRepeat").innerHTML = rh; $("ciRepeat").dataset.h = rh; }
  $("ciHidden").textContent = [hiddenDone ? T("{n} kirjattua asemaa piilotettu.", {n: hiddenDone}) : "",
    c.id_only ? T("{n} asemaa pelkällä DMR ID:llä piilotettu (asema näkyy, kun kutsu saadaan).", {n: c.id_only}) : ""].filter(Boolean).join(" ");
  // loki: rakennetaan uudelleen vain kun se muuttuu eikä kenttää muokata
  const rows = [...c.log].sort((a, b) => b.nro - a.nro);   // uusin kirjaus ensimmäisenä
  $("ciLogCount").textContent = rows.length ? `(${rows.length})` : "";
  $("ciLogEmpty").style.display = rows.length ? "none" : "";
  const newRows = rows.filter(r => r.nro > c.copied_upto).length;
  $("ciCopyNew").textContent = T("Kopioi uudet rivit ({n})", {n: newRows});
  $("ciCopyNew").disabled = !newRows;
  const sig = JSON.stringify(rows.map(r => [r.nro, r.call, r.via, r.kunta, r.info, r.oper, r.nro <= c.copied_upto]));
  const editing = $("ciLog").contains(document.activeElement) && document.activeElement.matches("input");
  if (sig !== ciLogSig && !editing) {
    ciLogSig = sig;
    $("ciLog").innerHTML = rows.map(r => `<tr data-call="${esc(r.call)}"${r.nro <= c.copied_upto ? ` class="muted" title="${esc(T("Kopioitu taulukkoon"))}"` : ""}>
      <td class="num">${esc(r.nro)}</td><td><b class="lcall">${esc(r.call)}</b></td>
      <td><input data-call="${esc(r.call)}" data-f="via" value="${esc(r.via)}" aria-label="RPT/HOTSPOT ${esc(r.call)}"></td>
      <td><input data-call="${esc(r.call)}" data-f="kunta" value="${esc(r.kunta)}" aria-label="KUNTA ${esc(r.call)}"></td>
      <td><input data-call="${esc(r.call)}" data-f="info" value="${esc(r.info)}" placeholder="–" aria-label="${esc(T("Lisätietoja"))} ${esc(r.call)}"></td>
      <td class="muted">${esc(r.oper)}</td>
      <td><button class="ciun" data-un="${esc(r.call)}" title="${esc(T("Peru kirjaus"))}" aria-label="${esc(T("Peru kirjaus"))} ${esc(r.call)}">✕</button></td></tr>`).join("");
  }
}
$("ciLog").addEventListener("change", async e => {
  const i = e.target.closest("input[data-f]"); if (!i) return;
  const j = await api("/api/checkin", {action: "edit", call: i.dataset.call, field: i.dataset.f, value: i.value});
  if (j.ok) S.checkin = j.checkin; else alert(j.error);
});
$("ciLog").addEventListener("click", e => {
  const b = e.target.closest("button[data-un]"); if (b) { ciToggle(b.dataset.un); return; }
  const c = e.target.closest(".lcall"); if (c) openStation(c.textContent);
});
$("ciShowDone").checked = ciShowDone;
$("ciShowDone").onchange = () => {
  ciShowDone = $("ciShowDone").checked;
  try { localStorage.setItem("bmm.ciShowDone", ciShowDone ? "1" : ""); } catch (e) { /* ei tallennusta */ }
  renderCheckin();
};
$("ciLog").addEventListener("keydown", e => { if (e.key === "Enter" && e.target.matches("input")) e.target.blur(); });
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* vanha tapa alla */ }
  const ta = document.createElement("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
  document.body.appendChild(ta); ta.select(); let ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove(); return ok;
}
async function ciCopy(onlyNew) {
  const c = S.checkin, since = onlyNew ? c.copied_upto : 0;
  const r = await fetch(`/api/checkin/export?fmt=tsv&since=${since}`); const text = await r.text();
  if (!text) return;
  const ok = await copyText(text);
  const n = text.split("\n").length;
  $("ciCopyMsg").className = ok ? "ok" : "bad";
  $("ciCopyMsg").textContent = ok ? T("{n} riviä kopioitu – liitä taulukkoon", {n}) : T("Kopiointi ei onnistunut");
  if (ok) { const top = Math.max(0, ...c.log.map(x => x.nro)); const j = await api("/api/checkin", {action: "copied", upto: top}); if (j.ok) { S.checkin = j.checkin; renderCheckin(); } }
  setTimeout(() => { $("ciCopyMsg").textContent = ""; }, 6000);
}
$("ciSheetConnect").onclick = async () => {
  $("ciSheetConnect").disabled = true; $("ciSheetErr").textContent = T("Yhdistetään…");
  const j = await api("/api/checkin", {action: "sheet_connect", url: $("ciSheetUrl").value.trim(), code: $("ciSheetCode").value.trim()});
  $("ciSheetConnect").disabled = false;
  $("ciSheetErr").textContent = j.ok ? "" : j.error;
  if (j.checkin) { S.checkin = j.checkin; renderCheckin(); }
  if (j.ok) $("ciSheetCode").value = "";
};
$("ciSheetOff").onclick = async () => {
  if (!confirm(T("Irrotetaanko taulukko? Avain poistetaan tältä koneelta, ja yhdistäminen vaatii uuden parituskoodin."))) return;
  const j = await api("/api/checkin", {action: "sheet_disconnect"}); if (j.checkin) { S.checkin = j.checkin; renderCheckin(); }
};
$("ciSheetSync").onclick = async () => { const j = await api("/api/checkin", {action: "sheet_sync"}); if (j.checkin) { S.checkin = j.checkin; renderCheckin(); } };
function renderSheet(c) {
  const sh = c.sheet || {};
  $("ciSheetOn").style.display = sh.connected ? "flex" : "none";
  $("ciSheetForm").style.display = sh.connected ? "none" : "";
  if (!sh.connected && !$("ciSheetUrl").value && sh.url) $("ciSheetUrl").value = sh.url;
  $("ciSheetState").innerHTML = sh.connected
    ? (sh.error ? `<span class="bad">● ${esc(T("virhe"))}</span>` : `<span class="ok">● ${esc(T("yhdistetty"))}</span>`)
    : `<span class="muted">${esc(T("ei käytössä – loki kopioidaan leikepöydän kautta"))}</span>`;
  if (sh.connected) {
    const parts = [T("Ylläpitäjä {c}", {c: sh.call})];
    if (sh.sheet) parts.push(T("välilehti {s}", {s: sh.sheet}));
    if (sh.synced) parts.push(T("päivitetty {ago}", {ago: ago(sh.synced)}));
    parts.push(sh.key_store === "keyring" ? T("avain salasanavarastossa") : T("avain asetustiedostossa"));
    $("ciSheetInfo").textContent = parts.join(" · ");
    if (!$("ciSheetErr").dataset.local) $("ciSheetErr").textContent = sh.error || "";
  }
}
$("ciCopyNew").onclick = () => ciCopy(true);
$("ciCopyAll").onclick = () => ciCopy(false);

