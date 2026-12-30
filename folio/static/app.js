// Folio front-end. Plain ES modules, no build step.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const state = {
  me: null,
  view: "all", // all | pinned | actions
  q: "", category: "", tag: "", from: "", to: "",
  notes: [],
  actions: [],
  meta: { tags: [], categories: [], stats: {} },
  showDoneActions: false,
};
const editor = { note: null, dirty: false, saving: null, timer: null, preview: false, deleteArmed: false };

const DEFAULT_SHELVES = ["work", "personal", "thoughts", "learning", "reflection"];
const SHELF_ICONS = { work: "▣", personal: "◍", thoughts: "❍", learning: "△", reflection: "✦" };
const TEMPLATES = {
  release: {
    title: "Release retro — ",
    tags: ["release"],
    body: "## Context\nWhat shipped, for whom, and my role.\n\n## Wins\n- \n\n## Impact\n- Numbers, customers, time saved…\n\n## Challenges\n- \n\n## Lessons learned\n- \n\n## Next\n- ",
  },
  weekly: {
    title: `Week ${isoWeek(new Date())} reflection`,
    tags: ["weekly"],
    body: "## Done\n- \n\n## Went well\n- \n\n## Could be better\n- \n\n## Next week\n- ",
  },
  learning: { title: "Learned: ", category: "learning", tags: [], body: "## What I learned\n\n## Why it matters\n\n## Where I'll use it\n- " },
  thought: { title: "", category: "thoughts", tags: [], body: "> \n\n" },
};

// ---------------- utilities ----------------
function localISO(d = new Date()) {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return z.toISOString().slice(0, 10);
}
function parseDay(s) { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); }
function isoWeek(d) {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const day = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - day);
  return Math.ceil(((t - new Date(Date.UTC(t.getUTCFullYear(), 0, 1))) / 864e5 + 1) / 7);
}
function roman(n) {
  const map = [[1000, "M"], [900, "CM"], [500, "D"], [400, "CD"], [100, "C"], [90, "XC"], [50, "L"], [40, "XL"], [10, "X"], [9, "IX"], [5, "V"], [4, "IV"], [1, "I"]];
  let s = ""; for (const [v, r] of map) while (n >= v) { s += r; n -= v; } return s;
}
const esc = (s = "") => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const md = (s) => DOMPurify.sanitize(marked.parse(s || "", { breaks: true, gfm: true }));
const fmtDay = (s, opts = { day: "numeric", month: "short" }) => parseDay(s).toLocaleDateString(undefined, opts);
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

let toastTimer;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast show" + (err ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = "toast"), 2800);
}

// ---------------- appearance ----------------
// Follows the system unless the top-bar toggle set an override. index.html applies
// the same choice before first paint.
const systemLight = matchMedia("(prefers-color-scheme: light)");
let override = null;
try { override = localStorage.getItem("folio-appearance"); } catch (e) {}
if (override !== "light" && override !== "dark") override = null;

function applyAppearance() {
  const mode = override || (systemLight.matches ? "light" : "dark");
  const to = mode === "light" ? "dark" : "light";
  document.documentElement.dataset.appearance = mode;
  $('meta[name="theme-color"]').content = mode === "light" ? "#f6f7fb" : "#0d0e12";
  const btn = $("#theme-toggle");
  btn.textContent = mode === "light" ? "☾" : "☀";
  btn.title = `Switch to ${to} mode`;
  btn.setAttribute("aria-label", btn.title);
  $("#match-system").hidden = !override;
}
function setOverride(mode) {
  override = mode;
  try { mode ? localStorage.setItem("folio-appearance", mode) : localStorage.removeItem("folio-appearance"); } catch (e) {}
  applyAppearance();
}
applyAppearance();
systemLight.addEventListener("change", applyAppearance);
$("#theme-toggle").addEventListener("click", () => setOverride(document.documentElement.dataset.appearance === "light" ? "dark" : "light"));
$("#match-system").addEventListener("click", () => setOverride(null));

async function api(path, opts = {}) {
  const init = { credentials: "same-origin", ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.json !== undefined) { init.body = JSON.stringify(opts.json); init.headers["content-type"] = "application/json"; }
  const r = await fetch(path, init);
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("Signed out"); }
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(typeof data === "object" ? (Array.isArray(data.detail) ? data.detail[0].msg : data.detail) : data);
  return data;
}

// ---------------- boot & auth ----------------
async function boot() {
  state.me = await api("/api/me");
  if (!state.me.signed_in) return showLogin();
  showApp();
}

function showLogin() {
  $("#app").hidden = true; $("#login").hidden = false; closeDrawer(true);
  setTimeout(() => $("#pw").focus(), 50);
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#login-error").textContent = "";
  try {
    await api("/api/login", { method: "POST", json: { password: $("#pw").value } });
    $("#pw").value = "";
    state.me = await api("/api/me");
    showApp();
  } catch (err) { $("#login-error").textContent = err.message; $("#pw").select(); }
});

function showApp() {
  $("#login").hidden = true; $("#app").hidden = false;
  $("#logout").hidden = !state.me.auth_enabled;
  const ai = $("#ai-status");
  ai.className = "ai-status" + (state.me.ai_enabled ? " on" : "");
  ai.textContent = state.me.ai_enabled ? `AI · ${state.me.ai_model}` : "AI off · set FOLIO_LLM_*";
  ai.title = state.me.ai_enabled ? `Provider: ${state.me.ai_provider}` : "See README to enable summaries and action items";
  for (const b of ["#summarize-btn", "#suggest-actions"]) {
    $(b).disabled = !state.me.ai_enabled;
    if (!state.me.ai_enabled) $(b).title = "Configure an LLM to enable (see README)";
  }
  paintHeader();
  refresh();
  const m = location.hash.match(/^#note-(\d+)/);
  if (m) openNote(Number(m[1]), false);
}

function paintHeader() {
  const now = new Date();
  const h = now.getHours();
  const hello = h < 5 ? "Burning the midnight oil" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  $("#greeting").textContent = state.me?.owner_name ? `${hello}, ${state.me.owner_name}` : hello;
  $("#today-long").textContent = now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  $("#today-short").textContent = `Wk ${isoWeek(now)}`;
  $("#volume").textContent = roman(now.getFullYear());
}

// ---------------- data loading ----------------
async function refresh() { await Promise.all([loadMeta(), loadList()]); }

async function loadMeta() {
  state.meta = await api(`/api/meta?today=${localISO()}`);
  const { stats, categories, tags } = state.meta;
  $("#stat-total").textContent = stats.total_notes;
  $("#stat-streak").textContent = stats.week_streak;
  $("#stat-ontime").textContent = stats.ontime_streak;
  paintOntime();
  $("#stat-open").textContent = stats.open_actions;
  $("#count-all").textContent = stats.total_notes || "";
  $("#count-actions").textContent = stats.open_actions || "";
  renderHeat(stats.heatmap);

  const shelves = [...new Set([...categories.map((c) => c.category), ...DEFAULT_SHELVES])];
  const counts = Object.fromEntries(categories.map((c) => [c.category, c.count]));
  $("#categories").innerHTML = shelves.map((c) =>
    `<button class="nav-item ${state.category === c ? "active" : ""}" data-category="${esc(c)}"><i>${SHELF_ICONS[c] || "◇"}</i> ${esc(cap(c))} <b>${counts[c] || ""}</b></button>`).join("");
  $("#category-list").innerHTML = shelves.map((c) => `<option value="${esc(c)}">`).join("");
  $("#tags").innerHTML = tags.length
    ? tags.slice(0, 40).map((t) => `<button class="tag ${state.tag === t.tag ? "active" : ""}" data-tag="${esc(t.tag)}">${esc(t.tag)}</button>`).join("")
    : `<span class="muted small" style="padding-left:4px">Tags appear as you add them.</span>`;
}
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

let lastHeat = [];
window.addEventListener("resize", debounce(() => renderHeat(lastHeat), 200));
function renderHeat(rows) {
  const counts = Object.fromEntries(rows.map((r) => [r.day, r.count]));
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const monday = new Date(today); monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
  const start = new Date(monday); start.setDate(monday.getDate() - (innerWidth < 700 ? 17 : 52) * 7);
  lastHeat = rows;
  $("#heat-label").textContent = innerWidth < 700 ? "Last 4 months" : "Last 12 months";
  const cells = [];
  for (let d = new Date(start); d <= new Date(monday.getTime() + 6 * 864e5); d.setDate(d.getDate() + 1)) {
    const key = localISO(d), n = counts[key] || 0;
    const lvl = n === 0 ? 0 : n === 1 ? 1 : n === 2 ? 2 : 3;
    const future = d > today;
    cells.push(`<i class="l${lvl}${key === localISO(today) ? " today" : ""}" ${future ? 'style="opacity:.25"' : ""} title="${fmtDay(key, { weekday: "short", day: "numeric", month: "short" })} · ${n} ${n === 1 ? "entry" : "entries"}" data-day="${key}"></i>`);
  }
  $("#heat").innerHTML = cells.join("");
}

async function loadList() {
  renderFilters();
  if (state.view === "actions") return renderActionsView();
  const p = new URLSearchParams();
  for (const k of ["q", "category", "tag"]) if (state[k]) p.set(k, state[k]);
  if (state.from) p.set("date_from", state.from);
  if (state.to) p.set("date_to", state.to);
  let notes = await api(`/api/notes?${p}`);
  if (state.view === "pinned") notes = notes.filter((n) => n.pinned);
  state.notes = notes;
  renderList();
}

function renderFilters() {
  const chips = [];
  if (state.q) chips.push(["q", `“${state.q}”`]);
  if (state.category) chips.push(["category", `Shelf: ${state.category}`]);
  if (state.tag) chips.push(["tag", `#${state.tag}`]);
  if (state.from || state.to) chips.push(["range", `${state.from ? fmtDay(state.from) : "…"} → ${state.to ? fmtDay(state.to) : "today"}`]);
  $("#active-filters").innerHTML = chips.map(([k, label]) => `<span class="chip">${esc(label)}<button data-clear="${k}" aria-label="Clear">✕</button></span>`).join("");
}

function cardHTML(n, i) {
  const body = n.snippet && n.snippet.includes("\u0002")
    ? esc(n.snippet).replace(/\u0002/g, "<mark>").replace(/\u0003/g, "</mark>").replace(/[#*_`>]+/g, "")
    : esc(n.excerpt || "");
  const pct = n.actions_total ? Math.round((n.actions_done / n.actions_total) * 100) : 0;
  return `<button class="card" data-id="${n.id}" style="animation-delay:${Math.min(i, 12) * 35}ms">
    <div class="card-top"><span class="cat">${esc(n.category)}</span><span>${fmtDay(n.note_date, { weekday: "short", day: "numeric", month: "short" })}</span>${n.pinned ? '<span class="pin">✦ pinned</span>' : ""}</div>
    <h3>${esc(n.title)}</h3>
    ${body ? `<p>${body}</p>` : ""}
    <div class="card-foot">${n.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("")}
      ${n.actions_total ? `<span class="progress">${n.actions_done}/${n.actions_total}<span class="bar"><i style="width:${pct}%"></i></span></span>` : ""}</div>
  </button>`;
}

function renderList() {
  const el = $("#list"), notes = state.notes;
  if (!notes.length) {
    const filtered = state.q || state.category || state.tag || state.from || state.to || state.view !== "all";
    el.innerHTML = filtered
      ? `<div class="empty"><h3>Nothing here yet</h3><p>No entries match these filters.</p></div>`
      : `<div class="empty"><h3>The first page is blank.</h3><p>Shipped something? Learned something? Write it down while it's fresh —<br/>future you, at appraisal time, will be grateful.</p><br/><button class="btn primary" data-action="new">Write the first entry</button></div>`;
    return;
  }
  if (state.q) {
    el.innerHTML = `<div class="month"><div class="month-label"><h2>Results</h2><span>${notes.length} MATCH${notes.length === 1 ? "" : "ES"} · BY RELEVANCE</span></div>${notes.map(cardHTML).join("")}</div>`;
    return;
  }
  const groups = new Map();
  for (const n of notes) {
    const key = n.note_date.slice(0, 7);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(n);
  }
  let i = 0;
  el.innerHTML = [...groups].map(([key, items]) => {
    const d = parseDay(key + "-01");
    return `<div class="month"><div class="month-label"><h2>${d.toLocaleDateString(undefined, { month: "long" })}</h2><span>${d.getFullYear()} · ${items.length} ${items.length === 1 ? "ENTRY" : "ENTRIES"}</span></div>
      ${items.map((n) => cardHTML(n, i++)).join("")}</div>`;
  }).join("");
}

const ACTION_GROUPS = [["past_due", "Past due"], ["this_week", "This week"], ["future", "Future"], ["no_date", "No date"], ["completed", "Completed"]];

async function renderActionsView() {
  const actions = await api(`/api/actions?all=true&today=${localISO()}`);
  if (state.view !== "actions") return;
  closeDue();
  state.actions = actions;
  const groups = ACTION_GROUPS.map(([key, label]) => {
    const items = actions.filter((a) => a.bucket === key);
    if (!items.length && key !== "past_due") return "";
    const collapsed = key === "completed" && !state.showDoneActions;
    const toggle = key === "completed" ? `<button class="link" id="toggle-done">${collapsed ? "Show" : "Hide"} completed</button>` : "";
    return `<section class="a-group ${key}"><h3 class="a-group-head">${label} <b>${items.length}</b>${toggle}</h3>
      ${!items.length ? `<p class="muted small">Nothing overdue 🎉</p>` : collapsed ? "" : `<ul class="action-list">${items.map((a) => actionRowHTML(a, true)).join("")}</ul>`}</section>`;
  }).join("");
  $("#list").innerHTML = `<div class="month-label" style="margin:28px 0 8px"><h2 class="view-title">Action items</h2></div>
    <p class="ontime-line" id="ontime-line"></p>
    ${actions.length ? groups : `<div class="empty"><h3>All clear.</h3><p>Follow-ups you add inside entries collect here.</p></div>`}`;
  paintOntime();
}

function paintOntime() {
  const el = $("#ontime-line"), s = state.meta.stats;
  if (el && s.ontime_streak !== undefined) el.innerHTML = `On-time streak <b>${s.ontime_streak}</b> · missed this month <b>${s.missed_this_month}</b>`;
}

const fmtDue = (s) => fmtDay(s, { day: "numeric", month: "short", ...(s.slice(0, 4) === localISO().slice(0, 4) ? {} : { year: "numeric" }) });
function dueLabel(a) {
  if (!a.due) return "Set date";
  const days = Math.round((parseDay(a.due) - parseDay(localISO())) / 864e5);
  if (a.bucket === "past_due") return `${-days} ${days === -1 ? "day" : "days"} overdue`;
  if (a.bucket === "this_week") return days === 0 ? "Today" : days === 1 ? "Tomorrow" : fmtDay(a.due, { weekday: "long" });
  return fmtDue(a.due);
}

function actionRowHTML(a, withNote = false) {
  const tip = a.locked ? "Due date locked after 3 changes" : a.due ? `Due ${fmtDue(a.due)}. Click to change` : "Set a due date";
  const chip = a.due || !a.done ? `<button type="button" class="due-chip ${a.bucket}" data-due="${a.id}" title="${esc(tip)}" aria-label="${esc(`${dueLabel(a)}. ${tip}`)}">${a.locked ? "🔒 " : ""}${dueLabel(a)}</button>` : "";
  const moves = a.due_changes ? `<button type="button" class="due-moves" data-history="${a.id}" aria-expanded="false" title="Due date changes" aria-label="Show ${a.due_changes} due date changes">↻ ${a.due_changes}</button>` : "";
  const late = a.done_on > a.due;
  const outcome = a.done && a.due && a.done_on ? `<span class="outcome ${late ? "late" : ""}">${late ? "✗ late" : "✓ on time"}</span>` : "";
  return `<li class="action-row ${a.done ? "done" : ""}" data-action-id="${a.id}">
    <button class="check" data-toggle="${a.id}" aria-label="Toggle done">${a.done ? "✓" : ""}</button>
    <div class="a-main"><div class="a-text">${esc(a.text)}</div>
      <div class="a-meta">${chip}${moves}${outcome}
        ${withNote && a.note_id ? `<a href="#note-${a.note_id}" data-open="${a.note_id}">↳ ${esc(a.note_title || "entry")}</a>` : ""}
        ${a.source === "ai" ? '<span class="ai-badge">✦ suggested</span>' : ""}</div></div>
    <button class="a-del" data-del-action="${a.id}" aria-label="Delete">✕</button></li>`;
}

// ---------------- sidebar & filters ----------------
document.addEventListener("click", async (e) => {
  const t = e.target.closest("button, a, i[data-day]");
  if (!t) return;
  if (t.dataset.action === "new") { e.preventDefault(); return newNote(); }
  if (t.dataset.view) { setView(t.dataset.view); closeSidebar(); return; }
  if (t.dataset.category !== undefined && t.closest("#categories")) {
    state.category = state.category === t.dataset.category ? "" : t.dataset.category;
    if (state.view === "actions") state.view = "all";
    markNav(); loadMeta(); loadList(); closeSidebar(); return;
  }
  if (t.dataset.tag && t.closest("#tags")) {
    state.tag = state.tag === t.dataset.tag ? "" : t.dataset.tag;
    if (state.view === "actions") state.view = "all";
    markNav(); loadMeta(); loadList(); closeSidebar(); return;
  }
  if (t.dataset.clear) {
    const k = t.dataset.clear;
    if (k === "range") { state.from = state.to = ""; $("#from").value = $("#to").value = ""; $("#preset").value = ""; }
    else { state[k] = ""; if (k === "q") $("#search").value = ""; }
    loadMeta(); loadList(); return;
  }
  if (t.dataset.day) { // heatmap cell -> filter to that day
    state.from = state.to = t.dataset.day; $("#from").value = $("#to").value = t.dataset.day; $("#preset").value = "";
    if (state.view === "actions") setView("all"); else loadList();
    return;
  }
  if (t.classList.contains("card")) return openNote(Number(t.dataset.id));
  if (t.dataset.open) { e.preventDefault(); return openNote(Number(t.dataset.open)); }
  if (t.dataset.toggle) return toggleAction(Number(t.dataset.toggle), t.closest(".action-row"));
  if (t.dataset.due) return duePop.hidden || dueAction?.id !== Number(t.dataset.due) ? openDue(Number(t.dataset.due), t) : closeDue();
  if (t.dataset.history) return toggleHistory(Number(t.dataset.history), t);
  if (t.dataset.delAction) return deleteAction(Number(t.dataset.delAction), t.closest(".action-row"));
  if (t.id === "toggle-done") { state.showDoneActions = !state.showDoneActions; return renderActionsView(); }
});

function setView(v) { state.view = v; markNav(); loadList(); }
function markNav() {
  $$(".nav > .nav-item[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === state.view));
}

$("#search").addEventListener("input", debounce((e) => {
  state.q = e.target.value.trim();
  if (state.view === "actions") state.view = "all", markNav();
  loadList();
}, 220));

function setRange(from, to) {
  state.from = from; state.to = to; $("#from").value = from; $("#to").value = to;
  if (state.view === "actions") setView("all"); else loadList();
}
$("#from").addEventListener("change", (e) => { $("#preset").value = ""; setRange(e.target.value, state.to); });
$("#to").addEventListener("change", (e) => { $("#preset").value = ""; setRange(state.from, e.target.value); });
$("#preset").addEventListener("change", (e) => {
  const v = e.target.value, now = new Date();
  if (!v) return setRange("", "");
  if (v === "ytd") return setRange(`${now.getFullYear()}-01-01`, localISO(now));
  const f = new Date(now); f.setDate(now.getDate() - Number(v));
  setRange(localISO(f), localISO(now));
});

const openSidebar = () => $("#sidebar").classList.add("open");
const closeSidebar = () => $("#sidebar").classList.remove("open");
$("#menu-btn").addEventListener("click", openSidebar);
$("#scrim").addEventListener("click", closeSidebar);

$("#logout").addEventListener("click", async () => { await api("/api/logout", { method: "POST" }); showLogin(); });
$("#import-file").addEventListener("change", async (e) => {
  const f = e.target.files[0]; if (!f) return;
  const fd = new FormData(); fd.append("file", f);
  try { const r = await api("/api/import", { method: "POST", body: fd }); toast(`Imported ${r.imported} entries`); refresh(); }
  catch (err) { toast(err.message, true); }
  e.target.value = "";
});

// ---------------- action items ----------------
async function toggleAction(id, row) {
  const done = !row.classList.contains("done");
  const paint = (on) => { row.classList.toggle("done", on); row.querySelector(".check").textContent = on ? "✓" : ""; };
  paint(done);
  try {
    const saved = await api(`/api/actions/${id}`, { method: "PATCH", json: { done, today: localISO() } });
    setTimeout(() => actionChanged(saved), 450); // let the tick show before the row moves
  } catch (err) { paint(!done); toast(err.message, true); }
}
async function deleteAction(id, row) {
  try {
    await api(`/api/actions/${id}`, { method: "DELETE" });
    row.remove();
    if (editor.note) editor.note.actions = editor.note.actions.filter((a) => a.id !== id);
    actionChanged();
  } catch (err) { toast(err.message, true); }
}
/** Refresh everything that shows action items. `saved` is the changed action, if there is one. */
function actionChanged(saved) {
  calReset();
  if (saved && editor.note?.actions.some((a) => a.id === saved.id)) {
    editor.note.actions = editor.note.actions.map((a) => (a.id === saved.id ? saved : a));
    renderNoteActions();
  }
  if (state.view === "actions") renderActionsView();
  return loadMeta();
}

async function toggleHistory(id, btn) {
  const row = btn.closest(".action-row"), open = $(".a-history", row);
  btn.setAttribute("aria-expanded", String(!open));
  if (open) return open.remove();
  try {
    const items = await api(`/api/actions/${id}/history`);
    if ($(".a-history", row)) return;
    $(".a-main", row).insertAdjacentHTML("beforeend", `<ul class="a-history">${items.map((h) =>
      `<li>${fmtDue(h.old_due)} → ${fmtDue(h.new_due)} · “${esc(h.reason)}” · changed ${fmtDue(localISO(new Date(h.changed_at)))}</li>`).join("")}</ul>`);
  } catch (err) { btn.setAttribute("aria-expanded", "false"); toast(err.message, true); }
}

// ---------------- due-date popover ----------------
// Used by the due chips and by the date field of the "add a follow-up" form.
// The rules live on the server; this only mirrors them.
const duePop = $("#due-pop");
let dueAction = null, dueChip = null; // dueAction is null while picking a date for a new item
let newDue = null; // date chosen for the item being added

function setNewDue(day) {
  newDue = day;
  $("#action-due").textContent = day ? fmtDue(day) : "Due date";
  $("#action-due").setAttribute("aria-label", day ? `Due date: ${fmtDue(day)}` : "Due date");
  $("#action-due").classList.toggle("set", !!day);
}
$("#action-due").addEventListener("click", (e) => (dueChip === e.currentTarget ? closeDue() : openDue(null, e.currentTarget)));

function openDue(id, chip) {
  const a = id && (chip.closest("#note-actions") ? editor.note.actions : state.actions).find((x) => x.id === id);
  if (id && !a) return;
  dueAction = a; dueChip = chip;
  const locked = !!a?.locked;
  $("#due-reason").value = "";
  $("#due-why").hidden = !a?.due || locked;
  $("#due-help").textContent = locked ? `Due ${fmtDue(a.due)}. Due date locked after 3 changes` : a?.due ? `${a.changes_left} of 3 changes left` : "The first date is free. Changing it later needs a reason.";
  $("#due-error").textContent = "";
  $("#due-save").hidden = locked;
  $("#due-clear").hidden = !!a || !newDue;
  $("#due-cancel").textContent = locked ? "Close" : "Cancel";
  $("#cal").hidden = locked;
  duePop.hidden = false;
  if (!locked) calOpen(a ? a.due : newDue, a?.id);
  duePop.scrollTop = 0;
  placeDue();
  if (locked) $("#due-cancel").focus(); else calFocus();
}
function closeDue(refocus = false) {
  if (duePop.hidden) return;
  duePop.hidden = true;
  if (refocus && dueChip?.isConnected) dueChip.focus();
  dueAction = dueChip = null;
}
function placeDue() {
  if (duePop.hidden || !dueChip) return;
  if (innerWidth <= 600) { duePop.style.left = duePop.style.top = ""; return; } // bottom sheet, see styles.css
  const r = dueChip.getBoundingClientRect(), w = duePop.offsetWidth, h = duePop.offsetHeight, gap = 6, edge = 12;
  const below = r.bottom + gap + h <= innerHeight - edge;
  duePop.style.left = `${Math.max(edge, Math.min(r.left, innerWidth - w - edge))}px`;
  duePop.style.top = `${Math.max(edge, Math.min(below ? r.bottom + gap : r.top - gap - h, innerHeight - h - edge))}px`;
}
window.addEventListener("scroll", placeDue, true);
window.addEventListener("resize", placeDue);
document.addEventListener("pointerdown", (e) => { if (!duePop.contains(e.target) && !dueChip?.contains(e.target)) closeDue(); });
$("#due-cancel").addEventListener("click", () => closeDue(true));
$("#due-clear").addEventListener("click", () => { setNewDue(null); closeDue(true); });
duePop.addEventListener("submit", async (e) => {
  e.preventDefault();
  const a = dueAction, due = cal.selected;
  if (a?.locked) return;
  const fail = (msg) => { $("#due-error").textContent = msg; placeDue(); $("#due-error").scrollIntoView({ block: "nearest" }); };
  if (!due) return fail("Pick a date first.");
  if (!a) { setNewDue(due); return closeDue(true); }
  $("#due-save").disabled = true;
  try {
    const json = { due, today: localISO() };
    if (a.due) json.due_reason = $("#due-reason").value;
    const saved = await api(`/api/actions/${a.id}`, { method: "PATCH", json });
    if (dueAction === a) closeDue();
    actionChanged(saved);
  } catch (err) { if (dueAction === a) fail(err.message); else toast(err.message, true); }
  finally { $("#due-save").disabled = false; }
});

// ---------------- due-date calendar ----------------
// Shows how many other open tasks are due each day. Months are fetched as they come
// into view and kept only while the popover is open.
const cal = { month: "", selected: null, focus: "", current: null, exclude: null, days: {}, months: new Map(), busy: 4 };
const addDays = (day, n) => { const d = parseDay(day); d.setDate(d.getDate() + n); return localISO(d); };
const addMonths = (month, n) => { const [y, m] = month.split("-").map(Number); return localISO(new Date(y, m - 1 + n, 1)).slice(0, 7); };
const monthEnd = (month) => addDays(`${addMonths(month, 1)}-01`, -1);
const weekday = (day) => (parseDay(day).getDay() + 6) % 7; // Monday = 0
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const calTasks = (day) => cal.days[day] || [];
const calLoaded = (day) => cal.months.get(day.slice(0, 7)) === "loaded";

function calReset() { cal.days = {}; cal.months = new Map(); } // a new Map also makes late replies harmless

function calOpen(due, exclude) {
  const today = localISO();
  calReset();
  cal.exclude = exclude || null;
  cal.current = due || null;
  cal.selected = due && due >= today ? due : null; // an overdue date can't be picked again
  cal.focus = cal.selected || today;
  calShow(cal.focus.slice(0, 7));
}

function calShow(month) {
  const now = localISO().slice(0, 7);
  cal.month = month < now ? now : month;
  const need = [now, addMonths(now, 1), cal.month, addMonths(cal.month, 1)]; // the first two are for the quick picks
  if (weekday(`${cal.month}-01`) > 0) need.push(addMonths(cal.month, -1)); // its last days are in the first row
  calLoad(need.filter((m) => m >= now));
  calRender();
}

async function calLoad(wanted) {
  const months = cal.months, todo = [...new Set(wanted)].filter((m) => !months.has(m)).sort();
  const runs = []; // at most two months in a row per request, which is the server's limit
  for (const m of todo) {
    const last = runs.at(-1);
    if (last?.length === 1 && addMonths(last[0], 1) === m) last.push(m); else runs.push([m]);
    months.set(m, "loading");
  }
  await Promise.all(runs.map(async (run) => {
    const q = new URLSearchParams({ from: `${run[0]}-01`, to: monthEnd(run.at(-1)), ...(cal.exclude ? { exclude: cal.exclude } : {}) });
    try {
      const r = await api(`/api/actions/calendar?${q}`);
      if (cal.months !== months) return;
      cal.busy = r.busy_threshold;
      Object.assign(cal.days, r.days);
      run.forEach((m) => months.set(m, "loaded"));
    } catch (err) { run.forEach((m) => months.set(m, "failed")); }
    if (cal.months === months && !duePop.hidden) { calRender(); placeDue(); }
  }));
}

function calSelect(day) {
  cal.selected = cal.focus = day;
  $("#due-error").textContent = "";
  calShow(day.slice(0, 7));
  placeDue();
}

function calRender() {
  const today = localISO(), hadFocus = document.activeElement?.closest("#cal-picks, #cal-grid") ? document.activeElement.dataset : null;
  const toMonday = 7 - weekday(today);
  const picks = [["Today", 0], ["Tomorrow", 1], ["Next Mon", toMonday], ["+1 week", 7]];
  $("#cal-picks").innerHTML = picks.map(([label, n], i) => {
    const day = addDays(today, n), count = calTasks(day).length, known = calLoaded(day);
    return `<button type="button" data-pick="${i}" data-pick-day="${day}" aria-pressed="${day === cal.selected}" aria-label="${label}${known ? `, ${plural(count, "other task")} due` : ""}">${label} <b class="${count >= cal.busy ? "busy" : ""}">${known ? count : "·"}</b></button>`;
  }).join("");

  const first = `${cal.month}-01`, end = monthEnd(cal.month);
  $("#cal-title").textContent = fmtDay(first, { month: "long", year: "numeric" });
  $("#cal-prev").disabled = cal.month <= today.slice(0, 7);
  const start = addDays(first, -weekday(first)), rows = [];
  // one day in the grid is always reachable with Tab
  const tabStop = cal.focus.slice(0, 7) === cal.month ? cal.focus : first < today ? today : first;
  for (let week = start; week <= end; week = addDays(week, 7)) {
    rows.push(`<div role="row">${[0, 1, 2, 3, 4, 5, 6].map((i) => calCell(addDays(week, i), today, tabStop)).join("")}</div>`);
  }
  const names = [0, 1, 2, 3, 4, 5, 6].map((i) => fmtDay(addDays(start, i), { weekday: "long" }));
  $("#cal-grid").innerHTML = `<div role="row" class="cal-names">${[..."MTWTFSS"].map((c, i) => `<span role="columnheader" aria-label="${esc(names[i])}">${c}</span>`).join("")}</div>${rows.join("")}`;
  calRenderDay();
  $("#cal-legend").innerHTML = `<span><i class="dot"></i> task due</span><span><i class="busy"></i> busy (${cal.busy}+)</span><span><i class="today"></i> today</span>`;
  if (hadFocus?.pick) $(`[data-pick="${hadFocus.pick}"]`).focus({ preventScroll: true });
  else if (hadFocus) calFocus();
}

function calCell(day, today, tabStop) {
  const past = day < today, count = past ? 0 : calTasks(day).length, busy = count >= cal.busy, selected = day === cal.selected;
  const cls = [busy && "busy", selected && "selected", day === today && "today", day === cal.current && "current", day.slice(0, 7) !== cal.month && "other"].filter(Boolean).join(" ");
  const label = [fmtDay(day, { weekday: "long", day: "numeric", month: "long", year: "numeric" }), past ? "past" : calLoaded(day) && `${plural(count, "other task")} due`, busy && "busy", day === cal.current && "current due date"].filter(Boolean).join(", ");
  const marks = count > 3 ? `<em>${count}</em>` : "<i></i>".repeat(count);
  return `<div role="gridcell" aria-selected="${selected}"><button type="button" data-cal-day="${day}" class="${cls}" ${past ? "disabled" : ""} ${day === today ? 'aria-current="date"' : ""} tabindex="${day === tabStop ? 0 : -1}" aria-label="${esc(label)}">${Number(day.slice(8))}<span>${marks}</span></button></div>`;
}

function calRenderDay() {
  const el = $("#cal-day"), day = cal.selected;
  if (!day) { el.innerHTML = `<p class="muted small">Pick a day to see what else is due.</p>`; return; }
  const title = fmtDay(day, { weekday: "short", day: "numeric", month: "short" }), tasks = calTasks(day);
  if (!calLoaded(day)) {
    el.innerHTML = `<h4>${title}</h4><p class="muted small">${cal.months.get(day.slice(0, 7)) === "failed" ? "Couldn't load the other tasks. You can still save." : "Checking what else is due…"}</p>`;
    return;
  }
  el.innerHTML = `<h4>${title} · ${plural(tasks.length, "other task")}</h4>
    ${tasks.length >= cal.busy ? `<p class="busy-line">Busy day — ${plural(tasks.length, "other task")}.</p>` : ""}
    ${tasks.length ? `<ul>${tasks.slice(0, 5).map((t) => `<li>${esc(t.text)}${t.note_title ? ` <span class="muted">· ${esc(t.note_title)}</span>` : ""}</li>`).join("")}</ul>${tasks.length > 5 ? `<p class="muted small">+${tasks.length - 5} more</p>` : ""}`
      : `<p class="muted small">Free day — nothing else due.</p>`}`;
}

const calFocus = () => $('#cal-grid [tabindex="0"]')?.focus();

/** Move keyboard focus to a day, never before today. */
function calMove(day) {
  const today = localISO();
  if (day < today) return;
  cal.focus = day;
  if (day.slice(0, 7) !== cal.month) calShow(day.slice(0, 7)); else calRender();
  calFocus();
  placeDue();
}

function calTurn(n) {
  const today = localISO(), month = addMonths(cal.month, n);
  if (month < today.slice(0, 7)) return;
  const last = monthEnd(month), same = `${month}-${cal.focus.slice(8)}`, day = same > last ? last : same;
  cal.focus = day < today ? today : day;
  calShow(month);
  placeDue();
}
$("#cal-prev").addEventListener("click", () => calTurn(-1));
$("#cal-next").addEventListener("click", () => calTurn(1));
$("#cal-picks").addEventListener("click", (e) => { const b = e.target.closest("[data-pick-day]"); if (b) calSelect(b.dataset.pickDay); });
$("#cal-grid").addEventListener("click", (e) => { const b = e.target.closest("[data-cal-day]"); if (b) calSelect(b.dataset.calDay); });
$("#cal-grid").addEventListener("keydown", (e) => {
  const day = e.target.dataset.calDay, step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
  if (!day || e.metaKey || e.ctrlKey || e.altKey) return;
  if (step) { e.preventDefault(); calMove(addDays(day, step)); }
  else if (e.key === "PageUp" || e.key === "PageDown") { e.preventDefault(); cal.focus = day; calTurn(e.key === "PageUp" ? -1 : 1); calFocus(); }
});

// ---------------- editor ----------------
const drawer = $("#drawer");

function fillEditor(note) {
  editor.note = note; editor.dirty = false; editor.deleteArmed = false;
  $("#title").value = note.title || "";
  $("#note-date").value = note.note_date || localISO();
  $("#category").value = note.category || "work";
  $("#body").value = note.body || "";
  renderTags(); renderNoteActions(); hideSuggestions(); setNewDue(null);
  $("#pin-btn").classList.toggle("on", !!note.pinned);
  $("#pin-btn").textContent = note.pinned ? "✦" : "✧";
  $("#delete-btn").hidden = !note.id;
  $("#delete-btn").textContent = "⌫";
  $("#templates").hidden = !!note.body;
  setPreview(!!note.id && !!note.body);
  setSaveState(note.id ? `Saved · ${new Date(note.updated_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}` : "New entry");
}

function newNote(preset = {}) {
  fillEditor({ id: null, title: "", body: "", category: state.category || "work", tags: state.tag ? [state.tag] : [], note_date: localISO(), pinned: false, actions: [], ...preset });
  openDrawer();
  setTimeout(() => $("#title").focus(), 120);
}

async function openNote(id, push = true) {
  try {
    const note = await api(`/api/notes/${id}?today=${localISO()}`);
    fillEditor(note);
    openDrawer(push ? `#note-${id}` : null);
  } catch (err) { toast(err.message, true); }
}

function openDrawer(hash) {
  drawer.classList.add("open"); drawer.setAttribute("aria-hidden", "false");
  document.body.style.overflow = "hidden";
  if (hash && location.hash !== hash) history.pushState({ drawer: true }, "", hash);
}

async function closeDrawer(silent = false) {
  if (!drawer.classList.contains("open")) return;
  closeDue();
  if (!silent) await flushSave();
  drawer.classList.remove("open"); drawer.setAttribute("aria-hidden", "true");
  document.body.style.overflow = "";
  if (location.hash.startsWith("#note-")) history.replaceState(null, "", location.pathname + location.search);
  editor.note = null;
}
$("#close-drawer").addEventListener("click", () => closeDrawer());
drawer.addEventListener("click", (e) => { if (e.target === drawer) closeDrawer(); });
window.addEventListener("popstate", () => { if (!location.hash.startsWith("#note-")) closeDrawer(); });

function setSaveState(text, dirty = false) { const s = $("#save-state"); s.textContent = text; s.classList.toggle("dirty", dirty); }

function collect() {
  return {
    title: $("#title").value.trim(),
    body: $("#body").value,
    category: ($("#category").value.trim() || "work").toLowerCase(),
    note_date: $("#note-date").value || localISO(),
    tags: editor.note.tags,
    pinned: !!editor.note.pinned,
  };
}

function markDirty() {
  if (!editor.note) return;
  editor.dirty = true; editor.deleteArmed = false; $("#delete-btn").textContent = "⌫";
  setSaveState("Unsaved", true);
  clearTimeout(editor.timer);
  editor.timer = setTimeout(save, 1200);
}

async function save() {
  clearTimeout(editor.timer);
  if (!editor.note || !editor.dirty) return editor.saving;
  const data = collect();
  if (!data.title) { setSaveState("Add a title to save", true); return; }
  if (editor.saving) await editor.saving;
  editor.dirty = false;
  setSaveState("Saving…", true);
  editor.saving = (async () => {
    try {
      const wasNew = !editor.note.id;
      const saved = wasNew
        ? await api("/api/notes", { method: "POST", json: data })
        : await api(`/api/notes/${editor.note.id}`, { method: "PATCH", json: data });
      if (!editor.note) return;
      editor.note = { ...saved, actions: editor.note.actions.length ? editor.note.actions : saved.actions };
      $("#delete-btn").hidden = false;
      setSaveState(`Saved · ${new Date().toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`);
      if (wasNew) history.pushState({ drawer: true }, "", `#note-${saved.id}`);
      refresh();
    } catch (err) { editor.dirty = true; setSaveState("Not saved", true); toast(err.message, true); }
    finally { editor.saving = null; }
  })();
  return editor.saving;
}
async function flushSave() { if (editor.dirty) await save(); else if (editor.saving) await editor.saving; }

["#title", "#body", "#category", "#note-date"].forEach((s) => $(s).addEventListener("input", markDirty));
$("#body").addEventListener("input", () => { $("#templates").hidden = !!$("#body").value; });

// preview / write
function setPreview(on) {
  editor.preview = on;
  $("#preview").hidden = !on; $("#body").hidden = on;
  if (on) $("#preview").innerHTML = $("#body").value.trim() ? md($("#body").value) : `<p class="muted"><em>Nothing written yet.</em></p>`;
  $("#mode-btn").classList.toggle("on", on);
  $("#mode-btn").title = on ? "Edit (⌘E)" : "Preview (⌘E)";
  $("#mode-btn").textContent = on ? "✎" : "◐";
}
$("#mode-btn").addEventListener("click", () => setPreview(!editor.preview));
$("#preview").addEventListener("dblclick", () => { setPreview(false); $("#body").focus(); });

// sections & templates
function insertAtCursor(text) {
  if (editor.preview) setPreview(false);
  const ta = $("#body"), s = ta.selectionStart ?? ta.value.length, v = ta.value;
  const before = v.slice(0, s), after = v.slice(ta.selectionEnd ?? s);
  const pad = before && !before.endsWith("\n\n") ? (before.endsWith("\n") ? "\n" : "\n\n") : "";
  ta.value = before + pad + text + after;
  const pos = (before + pad + text).length;
  ta.focus(); ta.setSelectionRange(pos, pos);
  $("#templates").hidden = true; markDirty();
}
$("#toolbar").addEventListener("click", (e) => { const b = e.target.closest("[data-section]"); if (b) insertAtCursor(`## ${b.dataset.section}\n- `); });
$("#templates").addEventListener("click", (e) => {
  const b = e.target.closest("[data-template]"); if (!b) return;
  const t = TEMPLATES[b.dataset.template];
  if (!$("#title").value) $("#title").value = t.title;
  if (t.category) $("#category").value = t.category;
  editor.note.tags = [...new Set([...editor.note.tags, ...t.tags])]; renderTags();
  $("#body").value = t.body; $("#templates").hidden = true; setPreview(false);
  $("#body").focus(); $("#body").setSelectionRange(0, 0); markDirty();
});

// tags
function renderTags() {
  const box = $("#tag-input");
  $$(".tag", box).forEach((x) => x.remove());
  for (const t of editor.note.tags) {
    const b = document.createElement("button");
    b.className = "tag"; b.textContent = t; b.type = "button"; b.title = "Remove";
    b.onclick = () => { editor.note.tags = editor.note.tags.filter((x) => x !== t); renderTags(); markDirty(); };
    box.insertBefore(b, $("#tag-entry"));
  }
}
function addTag(raw) {
  const t = raw.trim().toLowerCase().replace(/^#/, "").replace(/[^a-z0-9\-_/.+]+/g, "-").replace(/^-+|-+$/g, "");
  if (t && !editor.note.tags.includes(t)) { editor.note.tags.push(t); renderTags(); markDirty(); }
}
$("#tag-entry").addEventListener("keydown", (e) => {
  const v = e.target.value;
  if ((e.key === "Enter" || e.key === "," || e.key === " ") && v.trim()) { e.preventDefault(); addTag(v); e.target.value = ""; }
  else if (e.key === "Backspace" && !v && editor.note.tags.length) { editor.note.tags.pop(); renderTags(); markDirty(); }
});
$("#tag-entry").addEventListener("blur", (e) => { if (e.target.value.trim()) { addTag(e.target.value); e.target.value = ""; } });

// pin & delete
$("#pin-btn").addEventListener("click", () => {
  editor.note.pinned = !editor.note.pinned;
  $("#pin-btn").classList.toggle("on", editor.note.pinned);
  $("#pin-btn").textContent = editor.note.pinned ? "✦" : "✧";
  markDirty();
});
$("#delete-btn").addEventListener("click", async () => {
  if (!editor.note?.id) return;
  if (!editor.deleteArmed) {
    editor.deleteArmed = true; $("#delete-btn").textContent = "Sure?";
    setTimeout(() => { editor.deleteArmed = false; if ($("#delete-btn")) $("#delete-btn").textContent = "⌫"; }, 3000);
    return;
  }
  await api(`/api/notes/${editor.note.id}`, { method: "DELETE" });
  editor.dirty = false; await closeDrawer(true); toast("Entry deleted"); refresh();
});

// note action items
function renderNoteActions() {
  closeDue();
  $("#note-actions").innerHTML = editor.note.actions.map((a) => actionRowHTML(a)).join("");
}
$("#action-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = $("#action-text").value.trim(); if (!text) return;
  if (!editor.note.id) { editor.dirty = true; await save(); if (!editor.note?.id) return toast("Add a title first", true); }
  try {
    const added = await api(`/api/notes/${editor.note.id}/actions?today=${localISO()}`, { method: "POST", json: { items: [{ text, due: newDue }] } });
    editor.note.actions.push(...added); calReset(); renderNoteActions();
    $("#action-text").value = ""; setNewDue(null); loadMeta(); loadList();
  } catch (err) { toast(err.message, true); }
});

function hideSuggestions() { $("#suggestions").hidden = true; $("#suggestions").innerHTML = ""; }
$("#suggest-actions").addEventListener("click", async () => {
  if (!editor.note) return;
  if (!$("#body").value.trim()) return toast("Write something first", true);
  if (editor.dirty || !editor.note.id) { editor.dirty = true; await save(); }
  if (!editor.note?.id) return;
  const box = $("#suggestions");
  box.hidden = false; box.innerHTML = `<div class="thinking"><i></i><i></i><i></i> Reading your entry…</div>`;
  try {
    const items = await api(`/api/notes/${editor.note.id}/ai/actions?today=${localISO()}`, { method: "POST" });
    if (!items.length) { box.innerHTML = `<h5>✦ Suggestions</h5><span class="muted small">No new follow-ups spotted.</span>`; return; }
    box.innerHTML = `<h5>✦ Suggested follow-ups</h5>` + items.map((it, i) =>
      `<label class="suggestion"><input type="checkbox" checked data-i="${i}"/><span>${esc(it.text)} ${it.due ? `<small>· due ${fmtDay(it.due)}</small>` : ""}</span></label>`).join("") +
      `<div class="sugg-foot"><button class="btn small" id="sugg-dismiss">Dismiss</button><button class="btn ai small" id="sugg-add">Add selected</button></div>`;
    $("#sugg-dismiss").onclick = hideSuggestions;
    $("#sugg-add").onclick = async () => {
      const chosen = $$("input[data-i]:checked", box).map((x) => items[Number(x.dataset.i)]);
      if (chosen.length) {
        const added = await api(`/api/notes/${editor.note.id}/actions?today=${localISO()}`, { method: "POST", json: { items: chosen, source: "ai" } });
        editor.note.actions.push(...added); calReset(); renderNoteActions(); loadMeta(); loadList();
      }
      hideSuggestions();
    };
  } catch (err) { box.innerHTML = `<span class="error">${esc(err.message)}</span>`; }
});

// ---------------- summary dialog ----------------
const dlg = $("#summary-dialog");
let summaryStyle = "appraisal", lastSummary = "";
function scopeText() {
  const bits = [];
  if (state.from || state.to) bits.push(`${state.from ? fmtDay(state.from, { day: "numeric", month: "short", year: "numeric" }) : "the beginning"} → ${state.to ? fmtDay(state.to, { day: "numeric", month: "short", year: "numeric" }) : "today"}`);
  if (state.category) bits.push(`shelf “${state.category}”`);
  if (state.tag) bits.push(`#${state.tag}`);
  if (state.q) bits.push(`matching “${state.q}”`);
  return bits.length ? `Using entries from ${bits.join(", ")}.` : "Using all entries. Tip: set a date range first — e.g. “Past 12 months” for appraisal season.";
}
$("#summarize-btn").addEventListener("click", () => {
  $("#summary-scope").textContent = scopeText();
  $("#summary-out").innerHTML = ""; $("#summary-foot").hidden = true;
  dlg.showModal();
});
$("#summary-style").addEventListener("click", (e) => {
  const b = e.target.closest("[data-style]"); if (!b) return;
  summaryStyle = b.dataset.style; $$("#summary-style button").forEach((x) => x.classList.toggle("on", x === b));
});
$("#summary-go").addEventListener("click", async () => {
  const out = $("#summary-out"), go = $("#summary-go");
  go.disabled = true; $("#summary-foot").hidden = true;
  out.innerHTML = `<div class="thinking"><i></i><i></i><i></i> Distilling your entries…</div>`;
  try {
    const r = await api("/api/ai/summary", { method: "POST", json: {
      style: summaryStyle, focus: $("#summary-focus").value || null,
      q: state.q || null, category: state.category || null, tag: state.tag || null,
      date_from: state.from || null, date_to: state.to || null } });
    lastSummary = r.markdown;
    out.innerHTML = md(r.markdown) + `<p class="muted small">— distilled from ${r.note_count} ${r.note_count === 1 ? "entry" : "entries"}</p>`;
    $("#summary-foot").hidden = false;
  } catch (err) { out.innerHTML = `<p class="error">${esc(err.message)}</p>`; }
  finally { go.disabled = false; }
});
$("#summary-copy").addEventListener("click", async () => { await navigator.clipboard.writeText(lastSummary); toast("Copied to clipboard"); });
$("#summary-save").addEventListener("click", async () => {
  const label = { appraisal: "Appraisal draft", weekly: "Weekly recap", lessons: "Lessons & patterns" }[summaryStyle];
  const f = (d) => fmtDay(d, { day: "numeric", month: "short", year: "numeric" });
  const span = state.from || state.to ? ` · ${state.from ? f(state.from) : "start"} – ${f(state.to || localISO())}` : "";
  const note = await api("/api/ai/summary/save", { method: "POST", json: { title: `${label}${span}`, body: lastSummary, tags: ["ai-summary", summaryStyle] } });
  dlg.close(); toast("Saved to Reflection"); refresh(); openNote(note.id);
});

// ---------------- keyboard ----------------
document.addEventListener("keydown", (e) => {
  const mod = e.metaKey || e.ctrlKey;
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  const open = drawer.classList.contains("open");
  if (mod && e.key.toLowerCase() === "s" && open) { e.preventDefault(); editor.dirty = true; save(); return; }
  if (mod && e.key.toLowerCase() === "e" && open) { e.preventDefault(); setPreview(!editor.preview); return; }
  if (mod && e.key.toLowerCase() === "k") { e.preventDefault(); if (open) closeDrawer(); $("#search").focus(); return; }
  if (e.key === "Escape") {
    if (!duePop.hidden) { e.preventDefault(); closeDue(true); return; }
    if (dlg.open) return;
    if (open) { e.preventDefault(); closeDrawer(); return; }
    if (document.activeElement === $("#search")) { $("#search").blur(); return; }
  }
  if (typing || mod || open || dlg.open || $("#app").hidden) return;
  if (e.key === "/") { e.preventDefault(); $("#search").focus(); }
  if (e.key.toLowerCase() === "n") { e.preventDefault(); newNote(); }
});
window.addEventListener("beforeunload", (e) => { if (editor.dirty) { e.preventDefault(); e.returnValue = ""; } });

boot().catch((err) => toast(err.message, true));
