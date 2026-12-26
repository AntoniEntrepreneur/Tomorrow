// PROTOTYPE. Three variants over one in-memory Session. Breakpoints: A and B 860px, C 1080px.
const $ = (q, r = document) => r.querySelector(q);
const esc = v => String(v ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const TYPES = { a: "Anchor", f: "Flex", d: "Draft", t: "To-do" };
const BREAK = { A: 860, B: 860, C: 1080 };
const params = new URLSearchParams(location.search);
let variant = BREAK[params.get("variant")] ? params.get("variant") : "A";
let seq = 0, S, past = [], future = [], dayKey;
const ui = { armed: null, tried: false, dock: null, tab: "day", weather: false, form: null, open: {} };
const narrow = () => innerWidth < BREAK[variant];

function seed(k) { const x = structuredClone(DAYS[k]); x.items.forEach(i => i.id = "i" + ++seq); return x; }
function change(fn) { past.push(structuredClone(S)); past = past.slice(-20); future = []; fn(S); render(); }
const find = id => S.items.find(i => i.id === id);
let toastTimer;
function toast(m) { const e = $("#toast"); e.textContent = m; e.classList.add("on"); clearTimeout(toastTimer); toastTimer = setTimeout(() => e.classList.remove("on"), 3200); }

/* ---------- shared pieces (small ones only; each variant owns its layout) ---------- */
const btn = (act, text, cls = "", x = "") => `<button type="button" data-act="${act}" class="${cls}" ${x}>${text}</button>`;
const tags = i => (i.src ? `<small class="tag">${i.src}</small>` : "") + (i.late ? `<small class="tag late">overdue</small>` : "");
const badge = id => { const b = ui.tried && blockersOf(S).find(x => x.id === id || x.also === id); return b ? `<small class="bad">${b.short}</small>` : ""; };
const drop = i => btn("drop", "×", "x", `data-id="${i.id}" aria-label="Drop ${esc(i.name)}" title="Drop"`);
const stamp = (k, text = TYPES[k]) => btn("add", text, "stamp " + k, `data-type="${k}"`);
const lib = (text = "From Library") => btn("library", text, "stamp lib");
const history3 = () => `<div class="hist">${btn("undo", "Undo", "", past.length ? "" : "disabled")}${btn("redo", "Redo", "", future.length ? "" : "disabled")}${btn("reset", "Reset")}</div>`;
const submit = () => btn("submit", "Submit", "submit");
const weather = () => `<div class="weather">${btn("weather", WEATHER.summary + (ui.weather ? " ▴" : " ▾"), "pill", `aria-expanded="${ui.weather}"`)}</div>`;
const hourly = () => ui.weather ? `<div class="hourly">${WEATHER.hourly.map(([h, e, c]) => `<span>${h}<b>${e}</b>${c}°</span>`).join("")}</div>` : "";
const title = () => `<h1>Tuesday, 12 January</h1>`;
const offer = () => S.offer ? `<div class="offer"><span>Use this weekday's Template?</span>${btn("offer-yes", "Use it", "solid")}${btn("offer-no", "No")}</div>` : "";
const blockerList = () => { const b = blockersOf(S); return ui.tried && b.length ? `<section class="blockers" role="alert" id="blockers"><h2>${b.length} left before you can Submit</h2><ul>${b.map(x => `<li>${btn("jump", esc(x.text), "", `data-id="${x.id || ""}"`)}</li>`).join("")}</ul></section>` : ""; };
const armedBar = () => { const i = ui.armed && find(ui.armed); return i ? `<div class="armedbar"><span>Placing <b>${esc(i.name)}</b>, ${fmt(i.dur)}. Pick a Gap.</span>${btn("disarm", "Cancel")}</div>` : ""; };
const note = i => i.note ? `<details class="note" data-note="${i.id}" ${ui.open[i.id] ? "open" : ""}><summary>${esc(i.note.split("\n")[0])}</summary><p>${esc(i.note)}</p></details>` : "";

const flexCard = i => `<div class="card f ${ui.armed === i.id ? "armed" : ""}" data-item="${i.id}">${btn("arm", `<b>${esc(i.name)}</b><span class="mono">${fmt(i.dur)}</span>${tags(i)}${badge(i.id)}`, "main", `data-id="${i.id}" aria-pressed="${ui.armed === i.id}"`)}${btn("edit", "Edit", "op", `data-id="${i.id}" aria-label="Edit ${esc(i.name)}"`)}${drop(i)}</div>`;
const draftCard = i => `<div class="card d" data-item="${i.id}">${btn("edit", `<b>${esc(i.name)}</b>${tags(i)}${badge(i.id)}`, "main", `data-id="${i.id}" title="Resolve"`)}${drop(i)}</div>`;
const todoCard = i => `<div class="card t" data-item="${i.id}"><div class="grow">${btn("edit", `<b>${esc(i.name)}</b>`, "main", `data-id="${i.id}"`)}${note(i)}</div>${drop(i)}</div>`;
const area = (cls, head, list, card, none) => `<section class="area ${cls}"><h2>${head}${list.length ? ` <span class="n">${list.length}</span>` : ""}</h2>${list.length ? `<div class="cards">${list.map(card).join("")}</div>` : `<p class="none">${none}</p>`}</section>`;

/* ---------- rail ---------- */
const rail = (cls = "") => `<div class="railbox ${cls}" id="railbox"><div class="railin" id="rail"></div></div>`;
function paintRail() {
  const box = $("#railbox"), el = $("#rail");
  if (!box) return;
  const nar = narrow(), flow = variant === "C" && nar, C = variant === "C", CAP = C ? 24 : 30, rows = rowsOf(S);
  const space = (flow ? 640 : box.clientHeight) - CAP * 2 - 2;
  const hs = fitRows(rows, space, { blockFloor: C ? (nar ? 50 : 44) : nar ? 36 : 29, gapFloor: C ? (nar ? 24 : 18) : nar ? 34 : 25, minScale: C ? 0.75 : 0.42, squeezeGaps: variant === "B" });
  const arm = ui.armed && find(ui.armed), ruler = variant === "C";
  let y = 0; const ticks = [];
  const html = rows.map((r, n) => {
    const h = hs[n], len = r.to - r.from, top = y; y += h;
    if (ruler) for (let m = Math.ceil((toMin(S.wake) + r.from) / 60) * 60 - toMin(S.wake); m < r.to; m += 60) { const p = top + h * (m - r.from) / len; if (!ticks.length || p - ticks[ticks.length - 1][0] >= 15) ticks.push([p, clockAt(m, S)]); }
    if (r.gap) {
      const ok = arm && arm.dur <= len;
      return `<button type="button" class="gap ${arm ? (ok ? "ok" : "no") : ""}" style="height:${h - 3}px" data-act="gap" data-from="${r.from}" data-to="${r.to}" ${arm && !ok ? "disabled" : ""}>` +
        (ruler ? "" : `<i class="time">${label(r.from, S)}</i>`) + `<span>Gap · ${fmt(len)}</span><span class="cta">${arm ? (ok ? "Place here" : "Too short") : ""}</span></button>`;
    }
    const w = 100 / r.items.length;
    return `<div class="row" style="height:${h - 3}px">` + (ruler ? "" : `<i class="time">${label(r.from, S)}</i>`) + r.items.map((i, c) => {
      const ih = h * i.dur / len - 3;
      return `<button type="button" class="block ${i.type} ${ih < (C ? 50 : 46) ? "one" : ""} ${r.items.length > 1 ? "split" : ""} ${badge(i.id) ? "clash" : ""}" data-act="edit" data-id="${i.id}" data-item="${i.id}" style="top:${(i.from - r.from) / len * 100}%;height:${ih}px;left:${c * w}%;width:calc(${w}% - ${c < r.items.length - 1 ? 4 : 0}px)">` +
        `<b>${esc(i.name)}</b><span class="mono">${label(i.from, S)}–${label(i.to, S)}</span>${i.check ? `<small class="tag">✓ ${i.check}</small>` : ""}${tags(i)}${badge(i.id)}</button>`;
    }).join("") + `</div>`;
  }).join("");
  el.className = "railin" + (ruler ? " ruler" : "");
  el.innerHTML = btn("bounds", `${S.wake} wake`, "cap") + `<div class="track">${html}${ticks.map(([p, l]) => `<i class="tick" style="top:${p}px">${l}</i>`).join("")}</div>` + btn("bounds", `${label(dayLen(S), S)} sleep`, "cap");
  const total = y + CAP * 2, seen = flow ? innerHeight : box.clientHeight;
  try { parent.protoFit?.(total <= seen + 2 ? "Whole day visible without scrolling" : `Shows ${Math.round(seen / total * 100)}% of the day at once`); } catch {}
}

/* ---------- A: Split desk. Rail left, work column right, three areas, Submit at the foot. ---------- */
function VariantA() {
  const F = unplaced(S), D = ofType(S, "d"), T = ofType(S, "t");
  const areas = {
    f: area("f", "Unplaced Flex", F, flexCard, "Every Flex is placed."),
    d: area("d", "Drafts", D, draftCard, "No Drafts."),
    t: area("t", "To-dos", T, todoCard, "No To-dos."),
  };
  if (narrow()) {
    const b = ui.tried ? blockersOf(S).length : 0;
    const tab = (k, name, n) => btn("dock", `${name} <span class="n">${n}</span>`, "dk " + k, `data-k="${k}" aria-expanded="${ui.dock === k}"`);
    return `<div class="A nar"><header>${title()}${submit()}</header><div class="sub">${weather()}${history3()}</div>${hourly()}${offer()}
      <div class="stamps">${stamp("a")}${stamp("f")}${stamp("d")}${stamp("t")}${lib("Library")}</div>${armedBar()}${rail()}
      <div class="dock">${ui.dock ? `<div class="drawer" id="scroll-dock">${ui.dock === "b" ? blockerList() : areas[ui.dock]}</div>` : ""}
      <div class="docktabs">${b ? tab("b", "Left", b) : ""}${tab("f", "Flex", F.length)}${tab("d", "Drafts", D.length)}${tab("t", "To-dos", T.length)}</div></div></div>`;
  }
  return `<div class="A wide">${rail()}<aside>
    <header><div>${title()}${weather()}</div>${history3()}</header>${hourly()}
    <div class="stamps">${stamp("a")}${stamp("f")}${stamp("d")}${stamp("t")}</div>${lib("Add from Library")}
    ${ui.form ? `<div class="inspector" id="slot"></div>` : ""}
    <div class="scroll" id="scroll-a">${offer()}${areas.f}${areas.d}${areas.t}</div>
    <footer>${blockerList()}${armedBar()}${submit()}</footer></aside></div>`;
}

/* ---------- B: Top bar + one list. Everything not on the rail is one typed list; blockers mark the rows. ---------- */
function VariantB() {
  const list = [...unplaced(S), ...ofType(S, "d"), ...ofType(S, "t")], left = blockersOf(S).length;
  const row = i => `<li class="r ${i.type} ${ui.armed === i.id ? "armed" : ""} ${badge(i.id) ? "clash" : ""}" data-item="${i.id}"><span class="kind">${TYPES[i.type]}</span>
    <div class="grow">${btn(i.type === "f" ? "arm" : "edit", `<b>${esc(i.name)}</b>${i.dur ? `<span class="mono">${fmt(i.dur)}</span>` : ""}${tags(i)}${badge(i.id)}`, "main", `data-id="${i.id}"`)}${i.type === "t" ? note(i) : ""}</div>
    ${i.type === "f" ? btn("arm", ui.armed === i.id ? "Placing" : "Place", "op", `data-id="${i.id}" aria-label="Place ${esc(i.name)}"`) : i.type === "d" ? btn("todo", "To-do", "op", `data-id="${i.id}" aria-label="Make ${esc(i.name)} a To-do"`) : ""}
    ${btn("edit", i.type === "d" ? "Set time" : "Edit", "op", `data-id="${i.id}" aria-label="Edit ${esc(i.name)}"`)}${drop(i)}</li>`;
  const listing = `<section class="list" id="scroll-b"><h2>Not on the rail yet <span class="n">${list.length}</span></h2>${list.length ? `<ul>${list.map(row).join("")}</ul>` : `<p class="none">Nothing waiting. Add something with the stamps above.</p>`}</section>`;
  const status = `<span class="status ${ui.tried && left ? "red" : ""}" role="status">${left ? left + " left" : "Ready"}</span>`;
  const stamps = `<div class="stamps">${stamp("a")}${stamp("f")}${stamp("d")}${stamp("t")}${lib("Library")}</div>`;
  if (narrow()) return `<div class="B nar"><header>${title()}${status}${submit()}</header><div class="sub">${weather()}${history3()}</div>${hourly()}${stamps}${offer()}
    <div class="tabs">${btn("tab", "The day", "", `data-k="day" aria-pressed="${ui.tab === "day"}"`)}${btn("tab", `Not on the rail <span class="n">${list.length}</span>`, "", `data-k="list" aria-pressed="${ui.tab === "list"}"`)}</div>
    ${ui.tab === "day" ? armedBar() + rail() : listing}</div>`;
  return `<div class="B wide"><header><div class="who">${title()}${weather()}</div>${stamps}<div class="end">${history3()}${status}${submit()}</div></header>${hourly()}
    <main>${`<div class="col">${offer()}${armedBar()}${listing}</div>`}${rail()}</main></div>`;
}

/* ---------- C: Centre rail. Left = must be resolved, right = never blocks. Each add button sits where its item lands. ---------- */
function VariantC() {
  const F = unplaced(S), D = ofType(S, "d"), T = ofType(S, "t");
  const sec = (k, head, list, card, none) => `<div class="sec">${stamp(k, "+ " + TYPES[k])}${area(k, head, list, card, none)}</div>`;
  const fs = sec("f", "Needs a Gap", F, flexCard, "Every Flex is placed."), ds = sec("d", "Needs a decision", D, draftCard, "No Drafts."), ts = sec("t", "Any time", T, todoCard, "No To-dos.");
  const fold = (k, name, n, body) => `<details class="fold ${k}" data-note="fold-${k}" ${ui.open["fold-" + k] ? "open" : ""}><summary>${name} <span class="n">${n}</span></summary>${body}</details>`;
  const top = `<div class="railtop">${stamp("a", "+ Anchor")}${lib()}</div>`;
  if (narrow()) return `<div class="C nar"><header>${title()}${weather()}</header>${hourly()}${offer()}
    ${fold("f", "Unplaced Flex", F.length, fs)}${fold("d", "Drafts", D.length, ds)}${armedBar()}${top}${rail()}${ts}${blockerList()}<footer>${history3()}${submit()}</footer></div>`;
  return `<div class="C wide"><aside id="scroll-l"><header>${title()}${weather()}${hourly()}</header>${fs}${ds}</aside>
    <main>${top}${offer()}${armedBar()}${rail()}</main>
    <aside id="scroll-r"><div class="finish">${submit()}${history3()}</div>${ui.form ? `<div class="inspector" id="slot"></div>` : ""}${blockerList()}${ts}</aside></div>`;
}

/* ---------- render ---------- */
function render() {
  const act = document.activeElement, key = act?.dataset?.act && ["act", "id", "type", "k", "from"].filter(k => act.dataset[k]).map(k => `[data-${k}="${act.dataset[k]}"]`).join("");
  const scrolls = [...document.querySelectorAll("[id^=scroll-],#railbox")].map(e => [e.id, e.scrollTop]);
  if (ui.armed && (!find(ui.armed) || find(ui.armed).type !== "f" || find(ui.armed).start)) ui.armed = null;
  if (ui.tried && !blockersOf(S).length) ui.tried = false;
  if (ui.dock === "b" && !ui.tried) ui.dock = null;
  $("#app").innerHTML = { A: VariantA, B: VariantB, C: VariantC }[variant]();
  mountForm(); paintRail();
  scrolls.forEach(([id, y]) => { const e = document.getElementById(id); if (e) e.scrollTop = y; });
  if (key) $(key)?.focus({ preventScroll: true });
}

/* ---------- form: in the side column for A and C on wide screens, otherwise a dialog ---------- */
function openForm(x) { ui.form = x; render(); $("#form [name=name]")?.focus(); }
function closeForm() { ui.form = null; if ($("#dlg").open) $("#dlg").close(); render(); }
function mountForm() {
  const slot = $("#slot"), dlg = $("#dlg"), x = ui.form;
  if (!x) return;
  const old = $("#form"), keep = old && old.dataset.for === String(x.id || x.type) ? Object.fromEntries(new FormData(old)) : null;
  if (slot) { if (dlg.open) dlg.close(); dlg.innerHTML = ""; }
  const v = { ...x, ...keep }, host = slot || dlg;
  host.innerHTML = `<form id="form" data-for="${x.id || x.type}"><h2>${x.id ? "Edit" : "Add"}</h2>
    <fieldset>${Object.entries(TYPES).filter(([k]) => k !== "d" || x.type === "d").map(([k, n]) => `<label class="${k}"><input type="radio" name="type" value="${k}" ${v.type === k ? "checked" : ""}>${n}</label>`).join("")}</fieldset>
    <label>Name<input name="name" required autocomplete="off" value="${esc(v.name)}"></label>
    <div class="two"><label data-for="af">Start<input type="time" name="start" value="${v.start || ""}"></label><label data-for="af">Minutes<input type="number" name="dur" min="5" step="5" value="${v.dur || 30}"></label></div>
    <label data-for="t">Note<textarea name="note" rows="4">${esc(v.note)}</textarea></label>
    <div class="acts"><button class="solid">${x.id ? "Save" : "Add"}</button><button type="button" data-act="cancel">Cancel</button>${x.id && x.type !== "a" ? btn("drop", "Drop", "danger", `data-id="${x.id}"`) : ""}</div></form>`;
  const form = $("#form"), sync = () => {
    const k = form.type.value;
    form.querySelectorAll("label[data-for]").forEach(e => e.hidden = !e.dataset.for.includes(k));
    form.start.required = k === "a";
  };
  form.onchange = sync; sync();
  form.onsubmit = e => {
    e.preventDefault();
    const o = Object.fromEntries(new FormData(form)), n = { type: o.type, name: o.name.trim(), src: x.src, check: x.check, late: x.late };
    if ("af".includes(o.type)) { n.dur = +o.dur || 30; n.start = o.start || null; }
    if (o.type === "t" || o.type === "d") n.note = o.type === "d" ? x.note : o.note;
    ui.form = null; if (dlg.open) dlg.close();
    change(s => { if (x.id) { const at = s.items.findIndex(i => i.id === x.id); s.items[at] = { ...n, id: x.id }; } else s.items.push({ ...n, id: "i" + ++seq }); });
  };
  if (!slot && !dlg.open) dlg.showModal();
}
function sheet(html) { const g = $("#dlg"); g.innerHTML = html; g.showModal(); }
$("#dlg").addEventListener("cancel", e => { e.preventDefault(); closeForm(); });

function place(i, from, to, atEnd) {
  if (i.dur > to - from) return toast(`${i.name} needs ${fmt(i.dur)}, this Gap has ${fmt(to - from)}`);
  ui.armed = null;
  change(s => { s.items.find(x => x.id === i.id).start = clockAt(atEnd ? to - i.dur : from, s); });
}

const acts = {
  add: b => openForm({ type: b.dataset.type, name: "" }),
  edit: b => openForm(find(b.dataset.id)),
  cancel: closeForm,
  drop: b => { const i = find(b.dataset.id); ui.form = null; if ($("#dlg").open) $("#dlg").close(); change(s => { s.items = s.items.filter(x => x.id !== i.id); }); toast(`Dropped ${i.name}. Undo brings it back.`); },
  todo: b => change(s => { const i = s.items.find(x => x.id === b.dataset.id); i.type = "t"; }),
  arm: b => { ui.armed = ui.armed === b.dataset.id ? null : b.dataset.id; if (ui.armed) { ui.tab = "day"; if (variant === "A") ui.dock = null; } render(); if (ui.armed && variant === "C" && narrow()) $("#railbox").scrollIntoView({ block: "start" }); },
  disarm: () => { ui.armed = null; render(); },
  gap: (b, e) => {
    const from = +b.dataset.from, to = +b.dataset.to, box = b.getBoundingClientRect(), atEnd = e.detail > 0 && e.clientY > box.top + box.height / 2;
    if (ui.armed) return place(find(ui.armed), from, to, atEnd);
    const fits = unplaced(S);
    sheet(`<div class="pick"><h2>Gap from ${label(from, S)} to ${label(to, S)}</h2>${fits.map(i => btn("place", `<b>${esc(i.name)}</b><span class="mono">${fmt(i.dur)}</span>`, "", `data-id="${i.id}" data-from="${from}" data-to="${to}" ${i.dur > to - from ? "disabled" : ""}`)).join("")}${btn("addhere", "Add an Anchor here", "", `data-from="${from}"`)}${btn("cancel", "Cancel")}</div>`);
  },
  place: b => { $("#dlg").close(); place(find(b.dataset.id), +b.dataset.from, +b.dataset.to, false); },
  addhere: b => { $("#dlg").close(); openForm({ type: "a", name: "", start: clockAt(+b.dataset.from, S) }); },
  library: () => sheet(`<div class="pick"><h2>From Library</h2>${LIBRARY.map((i, n) => btn("libadd", `<b>${esc(i.name)}</b><span class="mono">${i.start ? i.start + " · " : ""}${fmt(i.dur)}</span>`, i.type, `data-k="${n}"`)).join("")}${btn("cancel", "Cancel")}</div>`),
  libadd: b => { $("#dlg").close(); change(s => s.items.push({ ...LIBRARY[b.dataset.k], id: "i" + ++seq })); },
  bounds: () => { sheet(`<form id="bform"><h2>Day bounds</h2><div class="two"><label>Wake<input type="time" name="wake" required value="${S.wake}"></label><label>Sleep<input type="time" name="sleep" required value="${S.sleep}"></label></div><div class="acts"><button class="solid">Save</button>${btn("cancel", "Cancel")}</div></form>`);
    $("#bform").onsubmit = e => { e.preventDefault(); const o = Object.fromEntries(new FormData(e.target)); $("#dlg").close(); change(s => Object.assign(s, o)); }; },
  undo: () => { future.push(structuredClone(S)); S = past.pop(); render(); },
  redo: () => { past.push(structuredClone(S)); S = future.pop(); render(); },
  reset: () => { change(s => Object.assign(s, seed(dayKey))); toast("Session reset. Undo brings it back."); },
  submit: () => {
    if (!blockersOf(S).length) return toast("Plan written (prototype: nothing saved)");
    ui.tried = true; if (variant === "A" && narrow()) ui.dock = "b"; if (variant === "B" && narrow()) ui.tab = "list"; render();
    if (variant === "B") { const id = blockersOf(S)[0].id; if (id) acts.jump({ dataset: { id } }); }
    else $("#blockers")?.scrollIntoView({ block: "nearest" });
  },
  jump: b => {
    const i = find(b.dataset.id); if (!i) return;
    if (narrow()) { if (variant === "A") ui.dock = i.start ? null : i.type; if (variant === "B") ui.tab = i.start ? "day" : "list"; if (variant === "C") ui.open["fold-" + i.type] = true; render(); }
    const e = $(`[data-item="${i.id}"]`); e?.scrollIntoView({ block: "center" }); (e?.matches("button") ? e : e?.querySelector("button"))?.focus({ preventScroll: true });
  },
  dock: b => { ui.dock = ui.dock === b.dataset.k ? null : b.dataset.k; render(); },
  tab: b => { ui.tab = b.dataset.k; render(); },
  weather: () => { ui.weather = !ui.weather; render(); },
  "offer-yes": () => change(s => Object.assign(s, seed("typical"), { offer: false })),
  "offer-no": () => change(s => { s.offer = false; }),
};
document.addEventListener("click", e => { const b = e.target.closest("[data-act]"); if (b && !b.disabled) acts[b.dataset.act](b, e); });
document.addEventListener("toggle", e => { const k = e.target.dataset?.note; if (k) ui.open[k] = e.target.open; }, true);
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !$("#dlg").open) { if (ui.form) closeForm(); else if (ui.armed) acts.disarm(); }
  if (e.target.closest("input,textarea,select,[contenteditable],dialog")) return;
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") { const d = e.key === "ArrowLeft" ? -1 : 1; if (parent !== window && parent.protoStep) parent.protoStep(d); else setVariant("ABC"[("ABC".indexOf(variant) + d + 3) % 3]); }
});
let wasNarrow;
addEventListener("resize", () => { if (narrow() !== wasNarrow) { wasNarrow = narrow(); render(); } else paintRail(); });
window.setVariant = v => { variant = v; wasNarrow = narrow(); if ($("#dlg").open) $("#dlg").close(); ui.form = null; render(); };
window.setDay = k => { dayKey = DAYS[k] ? k : "busy"; S = seed(dayKey); past = []; future = []; Object.assign(ui, { armed: null, tried: false, dock: null, tab: "day", form: null, open: {} }); wasNarrow = narrow(); render(); };
setDay(params.get("day") || "busy");
document.fonts?.ready.then(paintRail);
