/* SelfDev web app: the same sections and data format as the Python/Flet version.
 * Everything lives in the browser's localStorage; backups are compatible with the desktop app. */
"use strict";

/* ================================================================ storage */
const KEY = "selfdev.data";
const BACKUP_KEY = "selfdev.backup";
const EXPORT_APP = "SelfDev";
const EXPORT_FORMAT = 1;
const DEFAULT = {
  schedule: [], goals: [], alarms: [], events: [], habits: [], diary: [], theme: "light",
  water: [], sleep: [], books: [], balance: {}, achievements: [], gratitude: [],
  breathing_sessions: 0, burnout_checks: [], pomodoro: {}, reduce_motion: false,
  library: {}, // e-library: shelves, progress, notes, reading time (docs/library.md); book files live in IndexedDB
};
let LAST_PROBLEM = null;

class InvalidData extends Error {}
class StorageWriteError extends Error {}
const clone = (v) => JSON.parse(JSON.stringify(v));
const isNum = (v) => typeof v === "number" && isFinite(v);
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const isStr = (v) => typeof v === "string";

function requireItems(data, key, fields) {
  for (const item of data[key] || []) {
    if (!isObj(item)) throw new InvalidData(`В разделе «${key}» есть запись неверного вида`);
    for (const [f, check] of Object.entries(fields)) {
      if (!check(item[f])) throw new InvalidData(`В разделе «${key}» у записи нет поля «${f}»`);
    }
  }
}

function validate(data) {
  if (!isObj(data)) throw new InvalidData("Файл не похож на данные SelfDev");
  if (!Object.keys(DEFAULT).some((k) => k in data)) throw new InvalidData("В файле нет ни одного раздела SelfDev");
  for (const [k, def] of Object.entries(DEFAULT)) {
    if (!(k in data)) continue;
    if (Array.isArray(def) && !Array.isArray(data[k])) throw new InvalidData(`Раздел «${k}» имеет неверный формат`);
    if (isObj(def) && !isObj(data[k])) throw new InvalidData(`Раздел «${k}» имеет неверный формат`);
  }
  requireItems(data, "schedule", { text: isStr, date: isStr });
  requireItems(data, "habits", { name: isStr, days: isObj });
  requireItems(data, "diary", { text: isStr, date: isStr });
  requireItems(data, "goals", { text: isStr });
  requireItems(data, "water", { date: isStr });
  requireItems(data, "alarms", { time: isStr });
  requireItems(data, "sleep", { date: isStr, hours: isNum });
  for (const c of Object.values(data.pomodoro || {})) {
    if (!Number.isInteger(c) || c < 0) throw new InvalidData("Статистика Pomodoro имеет неверный формат");
  }
  if (!["light", "dark"].includes(data.theme ?? "light")) throw new InvalidData("Неизвестная тема оформления");
  if ("library" in data && self.LibraryCore) {
    try { LibraryCore.validateLibrary(data.library); } catch (e) { throw new InvalidData(e.message); }
  }
  return data;
}
function withDefaults(d) {
  for (const [k, v] of Object.entries(DEFAULT)) if (!(k in d)) d[k] = clone(v);
  if (self.LibraryCore) LibraryCore.libraryDefaults(d.library);
  return d;
}
/** Until December 2026 nothing checked the library section, so a damaged one can be stored. It must not take the diary
 *  and the tasks down with it: it moves aside, whole, and the library starts empty. */
function setAsideLibrary(data) {
  if (!isObj(data) || !("library" in data)) return data;
  try { LibraryCore.validateLibrary(data.library); } catch (_) {
    data.library_damaged = [...(Array.isArray(data.library_damaged) ? data.library_damaged : []), data.library];
    delete data.library;
    LAST_PROBLEM = { kind: "library", message: "Раздел библиотеки был повреждён. Он отложен целиком, остальные записи на месте." };
  }
  return data;
}
function readData(raw) { return raw === null ? null : withDefaults(validate(setAsideLibrary(JSON.parse(raw)))); }

let CACHE = null;
let pendingCorruptCopy = null;
function load() {
  if (CACHE) return clone(CACHE);
  let raw;
  try {
    raw = localStorage.getItem(KEY);
  } catch (_) {
    LAST_PROBLEM = { kind: "unavailable", message: "Хранилище браузера недоступно. Изменения не будут сохранены." };
    CACHE = clone(DEFAULT);
    return clone(CACHE);
  }
  let data;
  try {
    data = readData(raw) || clone(DEFAULT);
  } catch (_) {
    pendingCorruptCopy = raw;
    try {
      data = readData(localStorage.getItem(BACKUP_KEY));
      if (!data) throw new Error("no backup");
      LAST_PROBLEM = { kind: "restored", message: "Данные были повреждены. Записи загружены из последней резервной копии." };
    } catch (_) {
      data = clone(DEFAULT);
      LAST_PROBLEM = { kind: "reset", message: "Данные были повреждены, а резервной копии нет. Приложение открыто с пустыми данными." };
    }
    try { saveCorruptCopy(); } catch (_) { /* Retry before replacing the original. */ }
  }
  CACHE = data;
  return clone(data);
}
function saveCorruptCopy() {
  if (pendingCorruptCopy === null) return;
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  localStorage.setItem(`selfdev.corrupt-${stamp}`, pendingCorruptCopy);
  pendingCorruptCopy = null;
}
function save(data) {
  const raw = JSON.stringify(data);
  try {
    saveCorruptCopy();
    localStorage.setItem(KEY, raw);
  } catch (_) {
    throw new StorageWriteError("Не удалось сохранить данные. Проверь доступ к хранилищу браузера и свободное место.");
  }
  CACHE = clone(data);
  try {
    localStorage.setItem(BACKUP_KEY, raw);
  } catch (_) {
    toast("Данные сохранены. Резервную копию в браузере обновить не удалось. Можно экспортировать её в файл из настроек.", false);
  }
  requestPersist();
}
function update(fn) { const d = load(); const r = fn(d); save(d); return r; }

function exportJSON() {
  const data = load();
  delete data.openai_key; // A key left by an old version must not travel in a file; it stays in this browser.
  return JSON.stringify({ app: EXPORT_APP, format: EXPORT_FORMAT, exported_at: localIso(new Date()), data }, null, 2);
}
function parseBackup(text) {
  let payload;
  try { payload = JSON.parse(text); } catch (_) { throw new InvalidData("Файл не читается как резервная копия SelfDev"); }
  if (isObj(payload) && payload.app === EXPORT_APP) {
    if (payload.format !== EXPORT_FORMAT) throw new InvalidData("Копия сделана в неизвестной версии формата");
    payload = payload.data;
  }
  return withDefaults(validate(payload));
}

let persistAsked = false;
function requestPersist() {
  // Ask the browser not to evict our data (important on iOS/Android).
  if (persistAsked || !navigator.storage?.persist) return;
  persistAsked = true;
  navigator.storage.persist().catch(() => {});
}

/* ================================================================ dates & words */
const pad = (n) => String(n).padStart(2, "0");
const dateKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const todayKey = () => dateKey(new Date());
const nowHM = (d = new Date()) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const localIso = (d) => `${dateKey(d)}T${nowHM(d)}:${pad(d.getSeconds())}`;
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const parseDate = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const validDate = (s) => /^\d{4}-\d{2}-\d{2}$/.test(s) && dateKey(parseDate(s)) === s;
const validTime = (s) => /^([01]\d|2[0-3]):[0-5]\d$/.test(s);
const MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
const MONTHS_NOM = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"];
const WEEKDAYS = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"];
const WD_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const prettyDate = (s) => { const d = parseDate(s); return `${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() !== new Date().getFullYear() ? " " + d.getFullYear() : ""}`; };

function formatHours(hours) {
  const minutes = Math.round((Number(hours) * 60) / 30) * 30;
  const h = Math.floor(minutes / 60), m = minutes % 60;
  if (h && m) return `${h} ч ${m} мин`;
  return h || !m ? `${h} ч` : `${m} мин`;
}
function plural(n, one, few, many) {
  const a = n % 10, b = n % 100;
  if (a === 1 && b !== 11) return one;
  if (a >= 2 && a <= 4 && !(b >= 12 && b <= 14)) return few;
  return many;
}

/* ================================================================ DOM helpers */
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
      else if (k.startsWith("--")) el.style.setProperty(k, v);
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), handleStorageErrors(v));
      else if (k === "value") el.value = v;
      else if (k === "checked") el.checked = v;
      else if (k === "html") el.innerHTML = v; // only used for our own static SVG
      else el.setAttribute(k, v === true ? "" : v);
    }
  }
  append(el, kids);
  return el;
}
/* Like el.replaceChildren(...kids), but skips null/false: the DOM method would print them as "null". */
function setKids(el, ...kids) { el.replaceChildren(); append(el, kids); return el; }
function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}
const svgNS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...kids) {
  const el = document.createElementNS(svgNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  for (const k of kids.flat()) if (k) el.append(k);
  return el;
}

const ICONS = {
  home: '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>',
  timer: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6"/>',
  tasks: '<path d="M10 6h10M10 12h10M10 18h10M3.5 6l1.5 1.5L8 4.5M3.5 12l1.5 1.5L8 10.5M3.5 18l1.5 1.5L8 16.5"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  flag: '<path d="M5 21V4M5 4h12l-2.5 4.5L17 13H5"/>',
  repeat: '<path d="M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3"/>',
  water: '<path d="M12 3s7 7.5 7 12a7 7 0 0 1-14 0c0-4.5 7-12 7-12z"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  diary: '<path d="M4 20h4L19 9l-4-4L4 16zM14 6l4 4"/>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 21V5M8 7h7"/>',
  donut: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 3v5M21 12h-5"/>',
  mood: '<circle cx="12" cy="12" r="9"/><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9.5h.01M15 9.5h.01"/>',
  air: '<path d="M3 8h10a3 3 0 1 0-3-3M3 12h15a3 3 0 1 1-3 3M3 16h7"/>',
  leaf: '<path d="M5 19C5 11 10 5 20 4c-1 10-7 15-15 15zM5 19l8-8"/>',
  quote: '<path d="M6 7h5v5c0 3-2 5-5 6M14 7h5v5c0 3-2 5-5 6"/>',
  alarm: '<circle cx="12" cy="13" r="7"/><path d="M12 10v3l2 1.5M5 3L2 6M19 3l3 3"/>',
  trophy: '<path d="M8 4h8v5a4 4 0 0 1-8 0zM8 6H4v1a3 3 0 0 0 4 3M16 6h4v1a3 3 0 0 1-4 3M12 13v4M8 21h8M9 17h6"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9L7 7M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
  upload: '<path d="M12 15V3M7 8l5-5 5 5M4 21h16"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  apps: '<rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  play: '<path d="M7 4l13 8-13 8z" fill="currentColor"/>',
  pause: '<path d="M7 4h3v16H7zM14 4h3v16h-3z" fill="currentColor"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>',
  reset: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  left: '<path d="M15 18l-6-6 6-6"/>',
  right: '<path d="M9 18l6-6-6-6"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  rocket: '<path d="M5 15c-1.5 1-2 4-2 6 2 0 5-.5 6-2M9 15l-3-3c1-4 5-9 14-9 0 9-5 13-9 14zM15 9h.01"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10 21a2 2 0 0 0 4 0"/>',
  spark: '<path d="M12 3l2.2 6.3L20.5 12l-6.3 2.2L12 20.5l-2.2-6.3L3.5 12l6.3-2.7z"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
  motion: '<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>',
  phone: '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M11 18h2"/>',
  laptop: '<rect x="4" y="5" width="16" height="11" rx="1.5"/><path d="M2 19h20"/>',
  share: '<path d="M12 3v12M7 8l5-5 5 5M5 12v8h14v-8"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>',
  text: '<path d="M4 19l5-14 5 14M6 14h6M15 19l3-8 3 8M16 16.5h4"/>',
  bookmark: '<path d="M6 3h12v18l-6-4.5L6 21z"/>',
  sound: '<path d="M4 9h4l5-4v14l-5-4H4zM17 9a4 4 0 0 1 0 6M19.5 6.5a8 8 0 0 1 0 11"/>',
  note: '<path d="M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h5"/>',
  expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
};
const icon = (name) => { const s = svg("svg", { class: "i", viewBox: "0 0 24 24", "aria-hidden": "true" }); s.innerHTML = ICONS[name] || ""; return s; };

const btn = (text, onclick, opts = {}) =>
  h("button", { type: opts.type || "button", class: `btn ${opts.kind || ""} ${opts.class || ""}`, onclick, disabled: opts.disabled, "aria-label": opts.label, title: opts.title },
    opts.icon && icon(opts.icon), text);
const iconBtn = (name, label, onclick, danger) =>
  h("button", { type: "button", class: `icon-btn ${danger ? "danger" : ""}`, "aria-label": label, title: label, onclick }, icon(name));
const head = (title, subtitle) => h("div", { class: "page-head" }, h("h1", { class: "page-title" }, title), subtitle && h("p", { class: "subtitle", style: { margin: 0 } }, subtitle));
const card = (cls, ...kids) => h("section", { class: `card ${cls || ""}` }, ...kids);
const chip = (text, color) => h("span", { class: "chip", "--chip": color }, text);
const progress = (value, color) => h("div", { class: "progress", "--bar": color, role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": Math.round(value * 100) },
  h("span", { style: { width: `${Math.max(0, Math.min(1, value)) * 100}%` } }));
const empty = (ic, text, action) => h("div", { class: "empty" }, icon(ic), h("div", null, text), action);
const savedNote = (text) => h("span", { class: "saved" }, icon("check"), text);
const checkbox = (checked, onchange, label) =>
  h("button", { type: "button", class: "check", role: "checkbox", "aria-checked": String(!!checked), "aria-label": label, title: label, onclick: () => onchange(!checked) }, icon("check"));

let uid = 0;
function field(label, input, opts = {}) {
  const id = input.id || `f${++uid}`;
  input.id = id;
  const err = h("div", { class: "err", id: `${id}-error`, hidden: true });
  const hint = opts.hint && h("div", { class: "hint", id: `${id}-hint` }, opts.hint);
  const wrap = h("div", { class: `field ${opts.class || ""}` }, h("label", { for: id }, label), input, hint, err);
  if (hint) input.setAttribute("aria-describedby", hint.id);
  wrap.setError = (msg) => {
    err.textContent = msg || "";
    err.hidden = !msg;
    wrap.classList.toggle("invalid", !!msg);
    const descriptions = [hint?.id, msg && err.id].filter(Boolean);
    if (descriptions.length) input.setAttribute("aria-describedby", descriptions.join(" "));
    else input.removeAttribute("aria-describedby");
    if (msg) { input.setAttribute("aria-invalid", "true"); input.focus(); }
    else input.removeAttribute("aria-invalid");
  };
  input.addEventListener("input", () => wrap.setError(null));
  return wrap;
}
const input = (props) => h("input", { class: props.type === "range" ? "range" : "input", autocomplete: "off", ...props });

/* ================================================================ toast, dialog, alerts */
function toast(text, ok = true) {
  const box = document.getElementById("toasts");
  const t = h("div", { class: `toast ${ok ? "" : "bad"}` }, icon(ok ? "check" : "info"), h("span", { class: "grow" }, text));
  box.append(t);
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 300); }, ok ? 3500 : 7000);
}
function handleStorageErrors(handler) {
  return async (event) => {
    try {
      await handler(event);
    } catch (error) {
      if (!(error instanceof StorageWriteError)) throw error;
      const dialog = document.querySelector("#dialog[open] .dlg");
      if (dialog) {
        dialog.querySelector(".storage-error")?.remove();
        dialog.append(h("p", { class: "note bad storage-error", role: "alert" }, error.message));
      } else {
        toast(error.message, false);
      }
    }
  };
}
function openDialog(title, body, actions = []) {
  const dlg = document.getElementById("dialog");
  dlg.setAttribute("aria-labelledby", "dialog-title");
  dlg.replaceChildren(h("div", { class: "dlg" }, h("h2", { id: "dialog-title" }, title), body, h("div", { class: "row", style: { justifyContent: "flex-end" } }, ...actions)));
  if (!dlg.open) dlg.showModal();
  return dlg;
}
const closeDialog = () => { const d = document.getElementById("dialog"); if (d.open) d.close(); };
document.getElementById("dialog").addEventListener("click", (e) => { if (e.target.id === "dialog") closeDialog(); });

let audioCtx = null;
function beep(times = 3) {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    for (let i = 0; i < times; i++) {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      const t = audioCtx.currentTime + i * 0.45;
      o.frequency.value = 880; o.type = "sine";
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.3, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.35);
      o.connect(g).connect(audioCtx.destination); o.start(t); o.stop(t + 0.4);
    }
  } catch (_) {}
}
document.addEventListener("pointerdown", () => { try { audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)(); audioCtx.resume(); } catch (_) {} }, { once: true });

async function notify(title, body) {
  toast(`${title} · ${body}`);
  beep();
  if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  try {
    const reg = await navigator.serviceWorker?.getRegistration();
    if (reg) await reg.showNotification(title, { body, icon: "icons/icon-192.png", badge: "icons/icon-192.png", tag: `${title}|${body}` });
    else new Notification(title, { body, icon: "icons/icon-192.png" });
  } catch (_) {}
}

/* ================================================================ motion */
const motionOn = () => !load().reduce_motion && !matchMedia("(prefers-reduced-motion: reduce)").matches;
function applyTheme() {
  const d = load();
  document.documentElement.dataset.theme = d.theme === "dark" ? "dark" : "light";
  if (d.reduce_motion) document.documentElement.dataset.motion = "reduce"; else delete document.documentElement.dataset.motion;
  document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute("content", d.theme === "dark" ? "#0D1617" : "#F7FAF9"));
  document.querySelectorAll(".theme-toggle").forEach((button) => button.setAttribute("aria-pressed", String(d.theme === "dark")));
}
function toggleTheme() { update((d) => { d.theme = d.theme === "dark" ? "light" : "dark"; }); applyTheme(); }

/* ================================================================ sections */
const SECTIONS = [
  { id: "home", title: "Главная", icon: "home", render: renderDashboard },
  { id: "books", title: "Библиотека", icon: "book", render: renderLibrary }, // the id is older than the title: saved links keep working
  { id: "pomodoro", title: "Pomodoro", icon: "timer", render: renderPomodoro },
  { id: "tasks", title: "Задачи", icon: "tasks", render: renderTasks },
  { id: "calendar", title: "Календарь", icon: "calendar", render: renderCalendar },
  { id: "goals", title: "Цели", icon: "flag", render: renderGoals },
  { id: "habits", title: "Привычки", icon: "repeat", render: renderHabits },
  { id: "water", title: "Вода", icon: "water", render: renderWater },
  { id: "sleep", title: "Сон", icon: "moon", render: renderSleep },
  { id: "diary", title: "Дневник", icon: "diary", render: renderDiary },
  { id: "balance", title: "Баланс", icon: "donut", render: renderBalance },
  { id: "mood", title: "Настроение", icon: "mood", render: renderMood },
  { id: "breathing", title: "Дыхание", icon: "air", render: renderBreathing },
  { id: "burnout", title: "Анти-выгорание", icon: "leaf", render: renderBurnout },
  { id: "quotes", title: "Цитаты", icon: "quote", render: renderQuotes },
  { id: "alarms", title: "Будильники", icon: "alarm", render: renderAlarms },
  { id: "achievements", title: "Достижения", icon: "trophy", render: renderAchievements },
  { id: "settings", title: "Настройки", icon: "settings", render: renderSettings },
  { id: "install", title: "Установить", icon: "download", render: renderInstall },
];
// These trackers repeat what LIFEOS and 2027go do. They keep working and keep every record, but get no new features.
const FROZEN = new Set(["tasks", "calendar", "goals", "habits", "sleep", "diary", "mood"]);
const frozenNote = () => h("div", { class: "note frozen-note" }, icon("info"),
  h("span", { class: "grow" }, "Раздел работает как прежде, но больше не развивается. Записи остаются здесь, их можно передать в LIFEOS и 2027go."),
  btn("Передать", () => go("settings"), { kind: "quiet", icon: "share" }));
const QUICK = ["home", "books", "tasks", "diary"];
const byId = Object.fromEntries(SECTIONS.map((s) => [s.id, s]));
let current = "home";
let flash = null; // {kind, index}: the row to "pop" after a change
let cleanup = [];

function go(id) {
  if (!byId[id]) id = "home";
  if (location.hash !== `#/${id}`) location.hash = `#/${id}`;
  else render();
}
function render() {
  const id = (location.hash.match(/^#\/([\w-]+)/) || [])[1] || "home";
  const sec = byId[id === "library" ? "books" : id] || byId.home;
  const changed = sec.id !== current;
  current = sec.id;
  cleanup.forEach((fn) => fn()); cleanup = [];
  const content = document.getElementById("content");
  const view = sec.render();
  if (FROZEN.has(sec.id)) view.querySelector(".page-head").after(frozenNote());
  content.replaceChildren(view);
  document.title = sec.id === "home" ? "SelfDev" : `${sec.title} · SelfDev`;
  document.getElementById("topTitle").textContent = sec.title;
  document.querySelectorAll("[data-sec]").forEach((el) => {
    const on = el.dataset.sec === sec.id || (el.dataset.sec === "more" && !QUICK.includes(sec.id));
    if (on) el.setAttribute("aria-current", "page"); else el.removeAttribute("aria-current");
  });
  if (changed) { window.scrollTo(0, 0); closeDrawer(); content.focus({ preventScroll: true }); }
  flash = null;
}
const rerender = () => { const y = window.scrollY; render(); window.scrollTo(0, y); };
window.addEventListener("hashchange", render);

function navItem(sec) {
  return h("a", { class: "nav-item", href: `#/${sec.id}`, "data-sec": sec.id }, icon(sec.icon), sec.title);
}
function buildNav() {
  document.getElementById("sideNav").replaceChildren(...SECTIONS.map(navItem));
  const drawer = document.getElementById("drawer");
  drawer.replaceChildren(
    h("div", { class: "brand" }, h("div", { class: "logo", html: '<svg viewBox="0 0 24 24"><path d="M13 2L4 14h7l-1 8 9-12h-7z" fill="currentColor"/></svg>' }),
      h("div", null, h("div", { class: "brand-name" }, "SelfDev"), h("div", { class: "muted small" }, "Все разделы"))),
    ...SECTIONS.map(navItem));
  const tabs = QUICK.map((id) => h("a", { class: "tab", href: `#/${id}`, "data-sec": id, style: { textDecoration: "none" } }, h("span", { class: "pill" }, icon(byId[id].icon)), byId[id].title));
  tabs.push(h("button", { class: "tab", type: "button", "data-sec": "more", "aria-controls": "drawer", "aria-expanded": "false", onclick: openDrawer }, h("span", { class: "pill" }, icon("apps")), "Ещё"));
  document.getElementById("bottomNav").replaceChildren(...tabs);
  document.getElementById("menuBtn").replaceChildren(icon("menu"));
  document.getElementById("menuBtn").onclick = openDrawer;
  document.querySelectorAll(".theme-toggle").forEach((b) => (b.onclick = handleStorageErrors(toggleTheme)));
  document.getElementById("drawerBackdrop").onclick = closeDrawer;
  drawer.addEventListener("click", (e) => { if (e.target.closest("a")) closeDrawer(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeDrawer();
    if (e.key !== "Tab" || drawer.getAttribute("aria-hidden") === "true") return;
    const links = drawer.querySelectorAll("a");
    if (e.shiftKey && document.activeElement === links[0]) {
      e.preventDefault(); links[links.length - 1].focus();
    } else if (!e.shiftKey && document.activeElement === links[links.length - 1]) {
      e.preventDefault(); links[0].focus();
    }
  });
  matchMedia("(min-width: 760px)").addEventListener("change", (e) => { if (e.matches) closeDrawer(); });
}
let drawerOpener = null;
function openDrawer() {
  const d = document.getElementById("drawer"), b = document.getElementById("drawerBackdrop");
  if (d.getAttribute("aria-hidden") === "false") return;
  drawerOpener = document.activeElement.closest('[aria-controls="drawer"]') || document.getElementById("menuBtn");
  b.hidden = false;
  d.classList.add("open");
  d.setAttribute("aria-hidden", "false");
  drawerOpener.setAttribute("aria-expanded", "true");
  const item = d.querySelector('[aria-current="page"]') || d.querySelector("a");
  item?.focus();
  document.getElementById("app").inert = true;
  document.body.classList.add("drawer-open");
  requestAnimationFrame(() => { if (d.classList.contains("open")) b.classList.add("open"); });
}
function closeDrawer() {
  const d = document.getElementById("drawer"), b = document.getElementById("drawerBackdrop");
  if (!d.classList.contains("open")) return;
  document.getElementById("app").inert = false;
  document.body.classList.remove("drawer-open");
  drawerOpener?.setAttribute("aria-expanded", "false");
  if (drawerOpener?.getClientRects().length) drawerOpener.focus();
  else document.getElementById("content").focus();
  d.classList.remove("open");
  b.classList.remove("open");
  d.setAttribute("aria-hidden", "true");
  setTimeout(() => { if (!d.classList.contains("open")) b.hidden = true; }, 250);
}
// Swipe from the left edge opens the drawer on phones; swipe left closes it.
(() => {
  let x0 = null, y0 = 0;
  document.addEventListener("touchstart", (e) => { const t = e.touches[0]; x0 = t.clientX; y0 = t.clientY; }, { passive: true });
  document.addEventListener("touchend", (e) => {
    if (x0 == null || innerWidth >= 760) return;
    const t = e.changedTouches[0], dx = t.clientX - x0, dy = Math.abs(t.clientY - y0);
    const isOpen = document.getElementById("drawer").classList.contains("open");
    if (!isOpen && x0 < 24 && dx > 60 && dy < 50) openDrawer();
    if (isOpen && dx < -60 && dy < 50) closeDrawer();
    x0 = null;
  }, { passive: true });
})();

/* ================================================================ achievements logic */
const ACHIEVEMENTS = [
  ["first_diary", "📝", "Первая запись", "Создай запись в дневнике", (d) => d.diary.length >= 1],
  ["water_master", "💧", "Водный баланс", "Выпей 8 стаканов за день", (d) => d.water.some((w) => (w.glasses || 0) >= 8)],
  ["bookworm", "📚", "Книжный червь", "Добавь 5 книг", (d) => d.books.length >= 5],
  ["streak_7", "🔥", "Неделя силы", "Серия привычек 7+ дней", (d) => d.habits.some((x) => (x.streak || 0) >= 7)],
  ["goals_3", "🎯", "Целеустремлённый", "Поставь 3 цели", (d) => d.goals.length >= 3],
  ["balanced", "⚖️", "Баланс", "Оцени все сферы жизни", (d) => Object.keys(d.balance).length >= 8],
  ["sleep_7", "🛌", "Здоровый сон", "Спи 7+ часов", (d) => d.sleep.some((s) => s.hours >= 7)],
  ["zen", "🧘", "Дзен", "Заверши дыхательную сессию", (d) => (d.breathing_sessions || 0) >= 1],
  ...LibraryCore.READING_ACHIEVEMENTS, // read_first, read_week, read_book, read_10h: the same ids as on desktop
];
function checkAchievements(announce = true) {
  const d = load();
  const have = new Set(d.achievements.map((a) => a.id));
  const fresh = [];
  for (const [id, em, title, , cond] of ACHIEVEMENTS) {
    if (!have.has(id) && cond(d)) { d.achievements.push({ id, unlocked_at: localIso(new Date()) }); fresh.push(`${em} ${title}`); }
  }
  if (fresh.length) { save(d); if (announce) fresh.forEach((t) => toast(`Новое достижение: ${t}`)); }
}

/* ================================================================ dashboard */
let dashboardRevealed = false;
function renderDashboard() {
  const d = load(), today = todayKey(), now = new Date();
  const animate = motionOn() && !dashboardRevealed;
  dashboardRevealed = true;
  const hour = now.getHours();
  const greet = hour >= 5 && hour < 12 ? "Доброе утро" : hour >= 12 && hour < 18 ? "Добрый день" : "Добрый вечер";
  const words = greet.split(" ").map((w, i) => [h("span", { class: animate ? "w" : "", style: { animationDelay: `${i * 90}ms` } }, w), " "]);
  const wd = WEEKDAYS[now.getDay()];
  const hero = h("div", { class: "hero page-head" }, h("h1", null, words), h("p", { class: "subtitle", style: { margin: 0 } }, `${wd[0].toUpperCase() + wd.slice(1)}, ${now.getDate()} ${MONTHS[now.getMonth()]}`));

  // Tasks for today
  const all = d.schedule;
  const todays = all.map((t, i) => [i, t]).filter(([, t]) => t.date === today);
  const done = todays.filter(([, t]) => t.done).length;
  let body;
  if (!all.length) body = empty("rocket", "Здесь появятся задачи на сегодня.", btn("Добавить первую задачу", openTaskDialog, { icon: "plus" }));
  else if (!todays.length) {
    const upcoming = all.filter((t) => !t.done && t.date >= today).sort((a, b) => a.date.localeCompare(b.date)).slice(0, 2);
    body = h("div", { class: "stack tight" }, h("div", { class: "muted" }, "На сегодня задач нет."), upcoming.map((t) => h("div", { class: "muted small" }, `Дальше: ${t.text} · ${prettyDate(t.date)}`)));
  } else {
    body = h("div", { class: "list tight" }, todays.sort((a, b) => (a[1].done ? 1 : 0) - (b[1].done ? 1 : 0)).slice(0, 6)
      .map(([i, t]) => taskRow(t, i, today, { compact: true })));
  }
  const tasksCard = card("m-7 reveal",
    h("div", { class: "row between nowrap" }, h("h2", { class: "section" }, "Задачи на сегодня"), todays.length ? chip(`${done} из ${todays.length}`) : null),
    todays.length ? progress(done / todays.length) : null,
    body,
    h("div", { class: "row between" }, all.length ? btn("Добавить задачу", openTaskDialog, { kind: "quiet", icon: "plus" }) : h("span"), btn("Все задачи", () => go("tasks"), { kind: "quiet", icon: "arrow" })));

  const sessions = d.pomodoro[today] || 0;
  const focusCard = card("m-5 tint reveal",
    h("div", { class: "row nowrap", style: { color: "var(--accent)" } }, icon("timer"), h("h2", { class: "section", style: { color: "var(--text)" } }, "Pomodoro")),
    h("div", { class: "big-num", style: { color: "var(--accent)" } }, sessions),
    h("div", { class: "stack tight" }, h("div", { class: "muted small" }, "Фокус-сессий сегодня"), h("div", { class: "muted small" }, "25 минут на одну задачу без переключений.")),
    btn(pomo.running ? "Таймер уже идёт" : "Начать фокус", () => { go("pomodoro"); startFocus(); }, { kind: "accent wide", icon: "play" }));

  const water = (d.water.find((w) => w.date === today) || {}).glasses || 0;
  const habitsDone = d.habits.filter((x) => x.days?.[today]).length;
  const goalsActive = d.goals.filter((g) => !g.done).length;
  const tile = (ic, title, value, detail, target, cls, prog) =>
    h("button", { type: "button", class: `card tile reveal ${cls}`, onclick: () => go(target), "aria-label": `Открыть «${title}»` },
      h("div", { class: "tile-head" }, icon(ic), title), h("div", { class: "tile-value" }, value), prog != null ? progress(prog) : null, h("div", { class: "muted small" }, detail));
  const tiles = [
    tile("water", "Вода", `${water} из 8`, "стаканов сегодня", "water", "x-6 s-6 m-4", Math.min(water, 8) / 8),
    tile("moon", "Сон", d.sleep.length ? formatHours(d.sleep[0].hours) : "нет", "последняя запись", "sleep", "x-6 s-6 m-4"),
    tile("repeat", "Привычки", `${habitsDone} из ${d.habits.length}`, "отмечено сегодня", "habits", "s-6 m-4", d.habits.length ? habitsDone / d.habits.length : null),
    tile("flag", "Цели", String(goalsActive), "активных", "goals", "x-6 s-6 m-6"),
    tile("diary", "Дневник", String(d.diary.length), d.diary.length ? `последняя запись ${d.diary[0].date.slice(0, 10)}` : "записей пока нет", "diary", "x-6 s-6 m-6"),
  ];
  const cards = [tasksCard, focusCard, ...tiles];
  cards.forEach((c, i) => { if (animate) c.style.animationDelay = `${i * 70}ms`; else c.classList.remove("reveal"); });
  return h("div", { class: "view home" }, hero, h("div", { class: "grid" }, tasksCard, focusCard), h("div", { class: "grid" }, continueCard("m-6"), goalCard("m-6")), h("div", { class: "grid" }, tiles));
}

/* ================================================================ tasks */
function taskRow(t, i, today, { compact = false, onDelete } = {}) {
  let details = t.date === today ? "Сегодня" : prettyDate(t.date);
  if (t.reminder) details += ` · ${t.reminder}`;
  const row = h("div", { class: `item ${compact ? "compact" : ""} ${t.done ? "done" : ""} ${flash?.kind === "task" && flash.index === i ? "pop" : ""}` },
    checkbox(t.done, (v) => { update((dd) => { dd.schedule[i].done = v; }); flash = { kind: "task", index: i }; rerender(); }, "Отметить выполненной"),
    h("div", { class: "grow stack tight" }, h("div", { class: "title" }, t.text), h("div", { class: "muted small" }, details)),
    onDelete && iconBtn("trash", "Удалить задачу", onDelete, true));
  return row;
}
function taskForm(onSaved, autofocus) {
  const text = input({ placeholder: "Что нужно сделать?", enterkeyhint: "done", autofocus });
  const date = input({ type: "date", value: todayKey(), required: true });
  const rem = input({ type: "time" });
  const fText = field("Задача", text), fDate = field("Дата", date), fRem = field("Напоминание", rem, { hint: "Можно оставить пустым" });
  const status = h("span");
  const form = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    const v = text.value.trim();
    let ok = true;
    if (!v) { fText.setError("Введите задачу"); ok = false; }
    if (!validDate(date.value)) { fDate.setError("Выберите дату"); ok = false; }
    if (rem.value && !validTime(rem.value)) { fRem.setError("Формат ЧЧ:ММ, например 09:30"); ok = false; }
    if (!ok) return;
    const index = update((d) => d.schedule.push({ text: v, date: date.value, done: false, reminder: rem.value || null }) - 1);
    text.value = ""; rem.value = "";
    status.replaceChildren(savedNote("Задача добавлена"));
    onSaved?.(index);
  } },
  h("div", { class: "form-grid cols-3" }, fText, fDate, fRem),
  h("div", { class: "row" }, btn("Добавить", null, { type: "submit", icon: "plus" }), status));
  return form;
}
function openTaskDialog() {
  const form = taskForm((i) => { closeDialog(); flash = { kind: "task", index: i }; rerender(); toast("Задача добавлена"); }, true);
  openDialog("Новая задача", form, [btn("Отмена", closeDialog, { kind: "quiet" })]);
  setTimeout(() => form.querySelector("input")?.focus(), 50);
}
function renderTasks() {
  const d = load(), today = todayKey();
  const items = d.schedule.map((t, i) => [i, t]).sort((a, b) => (a[1].done - b[1].done) || a[1].date.localeCompare(b[1].date));
  const del = (i) => () => { const t = load().schedule[i]; update((dd) => dd.schedule.splice(i, 1)); rerender(); undoToast("Задача удалена", () => update((dd) => dd.schedule.splice(i, 0, t))); };
  return h("div", { class: "view" },
    head("Задачи", "Отмечай сделанное. Напоминание сработает, пока приложение открыто."),
    card("", taskForm((i) => { flash = { kind: "task", index: i }; rerender(); })),
    h("div", { class: "list" }, items.length ? items.map(([i, t]) => taskRow(t, i, today, { onDelete: del(i) })) : empty("tasks", "Задач пока нет. Добавь первую выше.")));
}
function undoToast(text, undo) {
  const box = document.getElementById("toasts");
  const t = h("div", { class: "toast" }, icon("trash"), h("span", { class: "grow" }, text),
    h("button", { type: "button", class: "btn quiet", style: { color: "var(--bg)", minHeight: "32px" }, onclick: () => { undo(); t.remove(); rerender(); } }, "Отменить"));
  box.append(t);
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 300); }, 5000);
}

/* ================================================================ calendar */
let calMonth = null, calSelected = null;
function renderCalendar() {
  const d = load(), today = todayKey();
  calSelected = calSelected || today;
  calMonth = calMonth || new Date(parseDate(calSelected).getFullYear(), parseDate(calSelected).getMonth(), 1);
  const first = new Date(calMonth);
  const start = addDays(first, -((first.getDay() + 6) % 7));
  const taskDays = new Set(d.schedule.map((t) => t.date)), goalDays = new Set(d.goals.map((g) => g.deadline).filter(Boolean));
  const cells = [];
  for (let i = 0; i < 42; i++) {
    const day = addDays(start, i), key = dateKey(day);
    if (i === 35 && day.getMonth() !== calMonth.getMonth()) break;
    cells.push(h("button", { type: "button", class: [day.getMonth() !== calMonth.getMonth() && "other", key === today && "today", key === calSelected && "sel"].filter(Boolean).join(" "),
      "aria-label": prettyDate(key), "aria-pressed": String(key === calSelected), onclick: () => { calSelected = key; if (day.getMonth() !== calMonth.getMonth()) calMonth = new Date(day.getFullYear(), day.getMonth(), 1); rerender(); } },
      day.getDate(), h("span", { class: "dots" }, taskDays.has(key) && h("i"), goalDays.has(key) && h("i", { class: "g" }))));
  }
  const shift = (n) => () => { calMonth = new Date(calMonth.getFullYear(), calMonth.getMonth() + n, 1); rerender(); };
  const tasks = d.schedule.filter((t) => t.date === calSelected), goals = d.goals.filter((g) => g.deadline === calSelected);
  const item = (kind, text, state, color) => h("div", { class: "item", style: { background: `color-mix(in srgb, ${color} 7%, var(--card))` } },
    h("div", { class: "grow stack tight" }, h("div", { class: "muted small" }, kind), h("div", { class: "title" }, text)), chip(state, color));
  return h("div", { class: "view" },
    head("Календарь", "Задачи и цели по выбранной дате"),
    h("div", { class: "grid" },
      card("m-7",
        h("div", { class: "cal-head" }, iconBtn("left", "Предыдущий месяц", shift(-1)), h("h2", null, `${MONTHS_NOM[calMonth.getMonth()]} ${calMonth.getFullYear()}`), iconBtn("right", "Следующий месяц", shift(1))),
        h("div", { class: "cal" }, WD_SHORT.map((w) => h("div", { class: "wd" }, w)), cells),
        h("div", { class: "row" }, btn("Сегодня", () => { calSelected = today; calMonth = null; rerender(); }, { kind: "quiet" }),
          h("span", { class: "muted small row", style: { gap: "12px" } }, h("span", null, "● задачи"), h("span", { style: { color: "var(--accent)" } }, "● цели")))),
      card("m-5",
        h("h2", { class: "section" }, prettyDate(calSelected)),
        h("div", { class: "list" }, tasks.map((t) => item("Задача", t.text, t.done ? "Готово" : "В работе", "var(--primary)")),
          goals.map((g) => item("Цель", g.text, g.done ? "Готово" : "Активна", "var(--accent)")),
          !tasks.length && !goals.length && h("div", { class: "muted" }, "На эту дату ничего нет")),
        btn("Добавить задачу", openTaskDialog, { kind: "quiet", icon: "plus" }))));
}

/* ================================================================ goals */
function renderGoals() {
  const d = load();
  const text = input({ placeholder: "Например, пробежать 10 км" }), deadline = input({ type: "date" });
  const fText = field("Цель", text), fDl = field("Дедлайн", deadline);
  const done = d.goals.filter((g) => g.done).length, total = d.goals.length;
  const form = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if (!text.value.trim()) return fText.setError("Введите цель");
    if (!validDate(deadline.value)) return fDl.setError("Выберите дату");
    const i = update((dd) => dd.goals.push({ text: text.value.trim(), deadline: deadline.value, done: false }) - 1);
    flash = { kind: "goal", index: i }; checkAchievements(); rerender();
  } }, h("div", { class: "form-grid cols-2" }, fText, fDl), h("div", null, btn("Добавить цель", null, { type: "submit", icon: "plus" })));
  return h("div", { class: "view" },
    head("Цели", "Крупные шаги с дедлайном"),
    card("", form),
    total ? card("", h("div", { class: "row between" }, h("b", null, "Прогресс"), h("span", { class: "muted" }, `${done} из ${total}`)), progress(total ? done / total : 0, "var(--accent)")) : null,
    h("div", { class: "list" }, d.goals.length ? d.goals.map((g, i) =>
      h("div", { class: `item ${g.done ? "done" : ""} ${flash?.kind === "goal" && flash.index === i ? "pop" : ""}`, style: { background: `color-mix(in srgb, var(--accent) ${g.done ? 4 : 8}%, var(--card))` } },
        checkbox(g.done, (v) => { update((dd) => { dd.goals[i].done = v; }); rerender(); }, "Отметить достигнутой"),
        h("div", { class: "grow stack tight" }, h("div", { class: "title" }, g.text), g.deadline && h("div", { class: "muted small" }, `до ${prettyDate(g.deadline)}`)),
        iconBtn("trash", "Удалить цель", () => { const old = load().goals[i]; update((dd) => dd.goals.splice(i, 1)); rerender(); undoToast("Цель удалена", () => update((dd) => dd.goals.splice(i, 0, old))); }, true)))
      : empty("flag", "Целей пока нет")));
}

/* ================================================================ habits */
function habitStreak(days) {
  let n = 0, day = new Date();
  while (days[dateKey(day)]) { n++; day = addDays(day, -1); }
  return n;
}
function renderHabits() {
  const d = load(), today = todayKey();
  const name = input({ placeholder: "Например, 20 минут чтения", enterkeyhint: "done" });
  const fName = field("Новая привычка", name);
  const form = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if (!name.value.trim()) return fName.setError("Введите привычку");
    const i = update((dd) => dd.habits.push({ name: name.value.trim(), streak: 0, days: {} }) - 1);
    flash = { kind: "habit", index: i }; rerender(); toast("Привычка добавлена");
  } }, fName, h("div", null, btn("Добавить", null, { type: "submit", icon: "plus" })));
  const list = d.habits.map((x, i) => {
    const days = x.days || {};
    // Refresh the streak: it breaks if yesterday and today were both missed.
    const streak = days[today] ? habitStreak(days) : days[dateKey(addDays(new Date(), -1))] ? habitStreak(Object.assign({}, days, { [today]: true })) - 1 : 0;
    const cells = [];
    for (let o = 29; o >= 0; o--) { const k = dateKey(addDays(new Date(), -o)); cells.push(h("i", { class: `${days[k] ? "on" : ""} ${o === 0 ? "now" : ""}`, title: prettyDate(k) })); }
    const marked = !!days[today];
    return card(`${flash?.kind === "habit" && flash.index === i ? "pop" : ""}`,
      h("div", { class: "row nowrap" }, h("h2", { class: "section grow", style: { overflowWrap: "anywhere" } }, x.name),
        chip(`Серия: ${streak} ${plural(streak, "день", "дня", "дней")}`, streak ? "var(--accent)" : "var(--muted)"),
        iconBtn("trash", "Удалить привычку", () => { if (confirm(`Удалить привычку «${x.name}» и всю её историю?`)) { update((dd) => dd.habits.splice(i, 1)); rerender(); } }, true)),
      h("div", { class: "muted small" }, "Последние 30 дней"),
      h("div", { class: "heat" }, cells),
      h("div", { class: "row" },
        marked ? btn("Выполнено сегодня", () => { update((dd) => { delete dd.habits[i].days[today]; dd.habits[i].streak = habitStreak(dd.habits[i].days); }); rerender(); }, { kind: "outline", icon: "check", title: "Нажми, чтобы снять отметку" })
          : btn("Отметить сегодня", () => {
            update((dd) => { dd.habits[i].days = dd.habits[i].days || {}; dd.habits[i].days[today] = true; dd.habits[i].streak = habitStreak(dd.habits[i].days); });
            flash = { kind: "habit", index: i }; checkAchievements(); rerender(); toast(`«${x.name}» отмечена на сегодня`);
          }, { icon: "check" })));
  });
  return h("div", { class: "view" }, head("Привычки", "Отмечай только то, что реально сделал сегодня"), card("", form),
    h("div", { class: "list", style: { gap: "12px" } }, list.length ? list : empty("repeat", "Привычек пока нет. Начни с одной маленькой.")));
}

/* ================================================================ water */
const WATER_GOAL = 8;
function renderWater() {
  const d = load(), today = todayKey();
  const count = (d.water.find((w) => w.date === today) || {}).glasses || 0;
  const change = (n) => () => {
    update((dd) => {
      let e = dd.water.find((w) => w.date === today);
      if (!e) { e = { date: today, glasses: 0 }; dd.water.push(e); }
      e.glasses = Math.max(0, (e.glasses || 0) + n);
    });
    checkAchievements(); rerender();
  };
  const history = [...d.water].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 7);
  return h("div", { class: "view narrow" }, head("Вода", `Цель: ${WATER_GOAL} стаканов в день`),
    card("", h("div", { class: "stack center", style: { gap: "16px" } },
      h("div", { class: "big-num", style: { fontSize: "56px" } }, `${count}/${WATER_GOAL}`),
      h("div", { style: { width: "100%" } }, progress(Math.min(count, WATER_GOAL) / WATER_GOAL, "var(--blue)")),
      h("div", { class: "glasses", "aria-hidden": "true" }, Array.from({ length: Math.max(WATER_GOAL, count) }, (_, i) => h("i", { class: i < count ? "on" : "" }))),
      h("div", { class: "row center" }, btn("+1 стакан", change(1), { icon: "plus", class: "", }), btn("−1", change(-1), { kind: "outline", disabled: !count, label: "Убрать стакан" })))),
    h("h2", { class: "section" }, "История"),
    h("div", { class: "list" }, history.length ? history.map((w) => h("div", { class: "item" }, h("span", { class: "grow" }, prettyDate(w.date)), h("span", { class: "muted" }, `${w.glasses} стак.`), (w.glasses || 0) >= WATER_GOAL ? chip("цель", "var(--blue)") : null)) : h("div", { class: "muted" }, "Истории пока нет")));
}

/* ================================================================ sleep */
function renderSleep() {
  const d = load();
  const date = input({ type: "date", value: todayKey() });
  const hours = input({ type: "range", min: 0, max: 12, step: 0.5, value: 7, "aria-label": "Длительность сна" });
  const hoursLabel = h("b", { style: { color: "var(--primary)", fontSize: "20px" } }, formatHours(7));
  hours.addEventListener("input", () => (hoursLabel.textContent = formatHours(hours.value)));
  const quality = input({ type: "range", min: 1, max: 5, step: 1, value: 3, "aria-label": "Качество сна" });
  const qLabel = h("b", null, "3 из 5");
  quality.addEventListener("input", () => (qLabel.textContent = `${quality.value} из 5`));
  const fDate = field("Дата", date);
  const status = h("span");
  const wake = d.alarms.find((a) => a.label === "Пробуждение");
  const alarm = input({ type: "time", value: wake?.time || "" });
  const fAlarm = field("Время пробуждения", alarm);
  const aStatus = h("span");

  const entryForm = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if (!validDate(date.value)) return fDate.setError("Выберите дату");
    const hv = Math.round(Number(hours.value) * 2) / 2;
    update((dd) => dd.sleep.unshift({ date: date.value, hours: hv, quality: Number(quality.value) }));
    checkAchievements(); rerender(); toast("Сон записан");
  } }, fDate,
    h("div", { class: "row between" }, h("b", null, "Длительность"), hoursLabel), hours,
    h("div", { class: "row between" }, h("b", null, "Качество сна"), qLabel), quality,
    h("div", { class: "row" }, btn("Сохранить", null, { type: "submit", icon: "check" }), status));
  const alarmForm = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if (!validTime(alarm.value)) return fAlarm.setError("Выберите время");
    update((dd) => { const a = dd.alarms.find((x) => x.label === "Пробуждение"); if (a) a.time = alarm.value; else dd.alarms.push({ time: alarm.value, label: "Пробуждение" }); });
    aStatus.replaceChildren(savedNote("Будильник сохранён"));
    askNotifications();
  } },
    h("div", { class: "row nowrap", style: { color: "var(--primary)" } }, icon("alarm"), h("h2", { class: "section", style: { color: "var(--text)" } }, "Будильник пробуждения")),
    h("div", { class: "note" }, icon("info"), "Сработает со звуком, пока SelfDev открыт. В закрытом приложении браузер звонить не умеет, для этого используй системный будильник."),
    fAlarm, h("div", { class: "row" }, btn("Сохранить будильник", null, { type: "submit", kind: "outline", icon: "alarm" }), aStatus));

  const history = d.sleep.slice(0, 14).map((s, i) => {
    const color = s.hours >= 7 ? "var(--primary)" : s.hours >= 6 ? "var(--accent)" : "var(--error)";
    const q = Number(s.quality || 3);
    return card("", h("div", { class: "row nowrap" }, h("b", { class: "grow" }, prettyDate(s.date)), h("b", { style: { color } }, formatHours(s.hours)),
      iconBtn("trash", "Удалить запись", () => { update((dd) => dd.sleep.splice(i, 1)); rerender(); }, true)),
      progress(q / 5), h("div", { class: "muted small" }, `Качество: ${q} из 5`));
  });
  return h("div", { class: "view" }, head("Сон", "Фиксируй часы и качество, чтобы видеть восстановление"),
    h("div", { class: "grid" }, card("m-7", entryForm), card("m-5", alarmForm)),
    h("h2", { class: "section" }, "История"),
    h("div", { class: "grid" }, history.length ? history.map((c) => (c.classList.add("s-6", "m-6"), c)) : empty("moon", "Истории сна пока нет")));
}

/* ================================================================ diary */
const MOODS = ["😔", "😕", "😐", "🙂", "😊", "🤩"];
const MOOD_LABELS = ["Очень грустно", "Грустно", "Нейтрально", "Хорошо", "Радостно", "Отлично"];
let diaryMood = 3;
function renderDiary() {
  const d = load();
  const text = h("textarea", { class: "input", placeholder: "Что запомнилось сегодня?", rows: 4 });
  const tags = input({ placeholder: "работа, прогулка" });
  const fText = field("Запись", text), fTags = field("Теги через запятую", tags);
  const moodLabel = h("div", { class: "muted small" }, MOOD_LABELS[diaryMood]);
  const moodBtns = MOODS.map((m, i) => h("button", { type: "button", class: "mood", "aria-pressed": String(i === diaryMood), "aria-label": MOOD_LABELS[i], title: MOOD_LABELS[i],
    onclick: () => { diaryMood = i; moodBtns.forEach((b, j) => b.setAttribute("aria-pressed", String(j === i))); moodLabel.textContent = MOOD_LABELS[i]; } }, m));
  const form = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if (!text.value.trim()) return fText.setError("Введите запись");
    const now = new Date();
    update((dd) => dd.diary.unshift({ date: `${dateKey(now)} ${nowHM(now)}`, mood: MOODS[diaryMood], text: text.value.trim(),
      tags: tags.value.split(",").map((t) => t.trim()).filter(Boolean) }));
    flash = { kind: "diary", index: 0 }; checkAchievements(); rerender(); toast("Запись сохранена");
  } }, h("b", null, "Настроение"), h("div", { class: "moods" }, moodBtns), moodLabel, fText, fTags,
    h("div", null, btn("Сохранить запись", null, { type: "submit", icon: "check" })));
  const entries = d.diary.slice(0, 50).map((e, i) => card(flash?.kind === "diary" && i === 0 ? "pop" : "",
    h("div", { class: "row nowrap" }, h("span", { style: { fontSize: "26px" } }, e.mood || ""), h("span", { class: "muted small grow" }, e.date),
      iconBtn("trash", "Удалить запись", () => { const old = load().diary[i]; update((dd) => dd.diary.splice(i, 1)); rerender(); undoToast("Запись удалена", () => update((dd) => dd.diary.splice(i, 0, old))); }, true)),
    h("div", { style: { whiteSpace: "pre-wrap", overflowWrap: "anywhere" } }, e.text),
    e.tags?.length ? h("div", { class: "row", style: { gap: "6px" } }, e.tags.map((t) => chip(t))) : null));
  return h("div", { class: "view narrow" }, head("Дневник", "Пара строк в день, чтобы видеть, как меняется настроение"), card("", form),
    h("h2", { class: "section" }, "Записи"), h("div", { class: "list" }, entries.length ? entries : empty("diary", "Записей пока нет")));
}

/* ================================================================ books */
const BOOK_STATUSES = { "📖 Читаю": "#0D9488", "✅ Прочитано": "#16A34A", "📋 В планах": "#64748B" };
function renderBooks() {
  const d = load();
  const title = input({ placeholder: "Название книги" }), author = input({ placeholder: "Автор" }), total = input({ type: "number", inputmode: "numeric", min: 0, placeholder: "320" });
  const fTitle = field("Название", title), fAuthor = field("Автор", author), fTotal = field("Страниц", total);
  const form = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if (!title.value.trim()) return fTitle.setError("Введите название");
    const n = total.value === "" ? 0 : Number(total.value);
    if (!Number.isInteger(n) || n < 0) return fTotal.setError("Только целое число");
    update((dd) => dd.books.push({ title: title.value.trim(), author: author.value.trim(), status: "📋 В планах", pages: 0, total: n }));
    checkAchievements(); rerender(); toast("Книга добавлена");
  } }, h("div", { class: "form-grid cols-3" }, fTitle, fAuthor, fTotal), h("div", null, btn("Добавить книгу", null, { type: "submit", icon: "plus" })));
  const setStatus = (i, s) => { update((dd) => { dd.books[i].status = s; if (s === "✅ Прочитано" && dd.books[i].total) dd.books[i].pages = dd.books[i].total; }); rerender(); };
  const addPages = (i, n) => { update((dd) => { const b = dd.books[i]; b.pages = Math.max(0, (b.pages || 0) + n); if (b.total) b.pages = Math.min(b.total, b.pages); if (b.total && b.pages >= b.total) b.status = "✅ Прочитано"; else if (n > 0 && b.status === "📋 В планах") b.status = "📖 Читаю"; }); rerender(); };
  const list = d.books.map((b, i) => {
    const status = b.status || "📋 В планах";
    const sel = h("select", { class: "input", style: { width: "auto", minHeight: "40px", paddingTop: "6px", paddingBottom: "6px", backgroundPosition: "calc(100% - 20px) 17px, calc(100% - 15px) 17px" }, "aria-label": "Статус", onchange: (e) => setStatus(i, e.target.value) },
      Object.keys(BOOK_STATUSES).map((s) => h("option", { value: s, selected: s === status }, s)));
    return card("s-6 m-6",
      h("div", { class: "row nowrap", style: { alignItems: "flex-start" } }, h("div", { class: "grow stack tight" }, h("b", { style: { fontSize: "16px", overflowWrap: "anywhere" } }, b.title), b.author && h("span", { class: "muted small" }, b.author)),
        iconBtn("trash", "Удалить книгу", () => { if (confirm(`Удалить «${b.title}»?`)) { update((dd) => dd.books.splice(i, 1)); rerender(); } }, true)),
      b.total ? h("div", { class: "stack tight" }, progress((b.pages || 0) / b.total, BOOK_STATUSES[status]), h("span", { class: "muted small" }, `${b.pages || 0} из ${b.total} стр.`)) : (b.pages ? h("span", { class: "muted small" }, `Прочитано ${b.pages} стр.`) : null),
      h("div", { class: "row" }, sel, h("span", { class: "grow" }), btn("−10", () => addPages(i, -10), { kind: "quiet", label: "Минус 10 страниц", disabled: !b.pages }), btn("+10 стр.", () => addPages(i, 10), { kind: "outline" })));
  });
  return h("div", { class: "view" }, head("Книги", "Знания — самая ценная инвестиция"), card("", form), h("div", { class: "grid" }, list.length ? list : empty("book", "Книг пока нет")));
}

/* ================================================================ balance */
const ZONES = [["Здоровье", "health", "#EF4444"], ["Карьера", "career", "#3B82F6"], ["Любовь", "love", "#EC4899"], ["Семья", "family", "#A855F7"],
  ["Друзья", "friends", "#F97316"], ["Финансы", "money", "#22C55E"], ["Рост", "growth", "#14B8A6"], ["Отдых", "fun", "#F59E0B"]];
function wheel(values) {
  const size = 300, c = size / 2, R = c - 14, n = ZONES.length;
  const s = svg("svg", { viewBox: `0 0 ${size} ${size}`, class: "wheel", role: "img", "aria-label": "Колесо баланса" });
  for (const r of [0.25, 0.5, 0.75, 1]) s.append(svg("circle", { cx: c, cy: c, r: R * r, fill: "none", stroke: "currentColor", "stroke-opacity": 0.15 }));
  ZONES.forEach(([name, key, color], i) => {
    const a1 = (2 * Math.PI * i) / n - Math.PI / 2, a2 = (2 * Math.PI * (i + 1)) / n - Math.PI / 2, r = (R * (values[key] ?? 5)) / 10;
    const p = (a, rr) => `${c + rr * Math.cos(a)} ${c + rr * Math.sin(a)}`;
    if (r > 0) s.append(svg("path", { d: `M${c} ${c} L${p(a1, r)} A${r} ${r} 0 0 1 ${p(a2, r)} Z`, fill: color, "fill-opacity": 0.75, stroke: "var(--card)", "stroke-width": 2 }));
    s.append(svg("line", { x1: c, y1: c, x2: c + R * Math.cos(a1), y2: c + R * Math.sin(a1), stroke: "currentColor", "stroke-opacity": 0.2 }));
    const am = (a1 + a2) / 2, t = svg("text", { x: c + (R - 16) * Math.cos(am), y: c + (R - 16) * Math.sin(am), "text-anchor": "middle", "dominant-baseline": "middle", "font-size": 11, "font-weight": 700, fill: "currentColor", "fill-opacity": 0.7 });
    t.textContent = name; s.append(t);
  });
  return s;
}
function renderBalance() {
  const d = load();
  const values = Object.fromEntries(ZONES.map(([, k]) => [k, d.balance[k] ?? 5]));
  const wheelBox = h("div", null, wheel(values));
  const status = h("span");
  const rows = ZONES.map(([name, key, color]) => {
    const v = h("b", null, values[key]);
    const r = input({ type: "range", min: 0, max: 10, step: 1, value: values[key], "--track": color, "aria-label": name,
      oninput: (e) => { values[key] = Number(e.target.value); v.textContent = values[key]; wheelBox.replaceChildren(wheel(values)); status.replaceChildren(); } });
    return h("div", { class: "balance-row" }, h("span", { style: { fontWeight: 600 } }, name), r, v);
  });
  return h("div", { class: "view" }, head("Колесо баланса", "Оцени каждую сферу жизни от 0 до 10"),
    h("div", { class: "grid" },
      card("m-7", rows, h("div", { class: "row" }, btn("Сохранить", () => { update((dd) => { dd.balance = { ...values }; }); status.replaceChildren(savedNote("Сохранено")); checkAchievements(); }, { icon: "check" }), status)),
      card("m-5", wheelBox, (() => {
        const sorted = ZONES.map(([n, k]) => [n, values[k]]).sort((a, b) => a[1] - b[1]);
        return h("div", { class: "muted small", style: { textAlign: "center" } }, `Больше всего внимания просит: ${sorted[0][0].toLowerCase()}`);
      })())));
}

/* ================================================================ mood chart */
const MOOD_SCORE = { "😔": 1, "😕": 2, "😐": 3, "🙂": 4, "😊": 5, "🤩": 6 };
function renderMood() {
  const d = load();
  const days = [];
  for (let o = 13; o >= 0; o--) {
    const k = dateKey(addDays(new Date(), -o));
    const entries = d.diary.filter((e) => e.date.startsWith(k));
    days.push([k, entries.length ? entries.reduce((s, e) => s + (MOOD_SCORE[e.mood] || 3), 0) / entries.length : 0]);
  }
  const colorFor = (v) => (v <= 2 ? "#EF4444" : v <= 3 ? "#F97316" : v <= 4 ? "#F59E0B" : v <= 5 ? "#14B8A6" : "#22C55E");
  const vals = days.map(([, v]) => v).filter(Boolean);
  const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : 0;
  const stat = (label, v, c) => h("div", { class: "stat", "--sc": c }, h("span", { class: "muted small" }, label), h("b", null, v.toFixed(1)));
  return h("div", { class: "view" }, head("График настроения", "Последние 14 дней по записям дневника"),
    card("", h("div", { class: "bars" }, days.map(([k, v]) => h("div", { class: "bar", title: `${prettyDate(k)}: ${v ? v.toFixed(1) : "нет записей"}` },
      h("span", { style: { height: v ? `${(v / 6) * 85}%` : "4px", background: v ? colorFor(v) : "var(--line)" } }), h("small", null, k.slice(-2)))))),
    h("div", { class: "stats" }, stat("Среднее", avg, "#14B8A6"), stat("Лучший", vals.length ? Math.max(...vals) : 0, "#22C55E"), stat("Худший", vals.length ? Math.min(...vals) : 0, "#EF4444")),
    !vals.length ? h("div", { class: "row" }, h("span", { class: "muted" }, "Пока нет данных. Сделай запись в дневнике."), btn("Открыть дневник", () => go("diary"), { kind: "quiet", icon: "arrow" })) : null);
}

/* ================================================================ breathing */
const PHASES = [["Вдох", 4, 1.25], ["Задержка", 7, 1.25], ["Выдох", 8, 1.0]];
const breath = { timer: null, status: "Готово к старту" };
function renderBreathing() {
  const orb = h("div", { class: "orb" }), phase = h("span", null, "Дыхание"), count = h("b", null, "4–7–8");
  const label = h("div", { style: { fontSize: "20px", fontWeight: 600, textAlign: "center" } }, breath.status);
  const start = btn("Старт", null, { icon: "play" }), stop = btn("Стоп", null, { kind: "outline", icon: "stop", disabled: true });
  const reset = (status) => { clearTimeout(breath.timer); breath.timer = null; breath.status = status; label.textContent = status; phase.textContent = "Дыхание"; count.textContent = "4–7–8";
    orb.style.transitionDuration = "800ms"; orb.style.transform = "scale(1)"; start.disabled = false; stop.disabled = true; };
  start.onclick = () => {
    start.disabled = true; stop.disabled = false;
    const steps = [];
    for (let c = 1; c <= 4; c++) for (const [p, dur, sc] of PHASES) for (let s = dur; s >= 1; s--) steps.push({ c, p, s, dur, sc, first: s === dur });
    let i = 0;
    const tick = () => {
      if (i >= steps.length) {
        update((dd) => { dd.breathing_sessions = (dd.breathing_sessions || 0) + 1; });
        reset("Сессия завершена"); checkAchievements(); return;
      }
      const st = steps[i++];
      label.textContent = `Цикл ${st.c} из 4`; phase.textContent = st.p; count.textContent = st.s;
      if (st.first) { orb.style.transitionDuration = `${st.dur}s`; orb.style.transform = `scale(${st.sc})`; if (navigator.vibrate) navigator.vibrate(40); }
      breath.timer = setTimeout(tick, 1000);
    };
    tick();
  };
  stop.onclick = () => reset("Сессия остановлена");
  cleanup.push(() => { if (breath.timer) { clearTimeout(breath.timer); breath.timer = null; breath.status = "Сессия остановлена"; } });
  const total = load().breathing_sessions || 0;
  return h("div", { class: "view narrow" }, head("Дыхание 4–7–8", "Помогает успокоиться и быстрее уснуть"),
    card("", h("div", { class: "stack center" }, label, h("div", { class: "breath" }, orb, h("div", { class: "txt" }, phase, count)), h("div", { class: "row center" }, start, stop))),
    card("", h("b", null, "Как выполнять"), h("ol", { class: "steps" }, h("li", null, "Вдох через нос — 4 секунды"), h("li", null, "Задержка дыхания — 7 секунд"), h("li", null, "Медленный выдох ртом — 8 секунд"), h("li", null, "Всего 4 цикла, около 1,5 минуты")),
      h("div", { class: "muted small" }, `Завершено сессий: ${total}`)));
}

/* ================================================================ burnout */
const TIPS = ["Сделай 10 медленных вдохов и выдохов", "Выпей стакан воды", "Выйди на 10-минутную прогулку без телефона", "Убери уведомления на 1 час", "Ложись спать раньше сегодня", "Запиши 3 вещи, за которые благодарен"];
function renderBurnout() {
  const d = load();
  const score = input({ type: "range", min: 1, max: 10, step: 1, value: 5, "--track": "var(--accent)", "aria-label": "Оценка состояния" });
  const val = h("b", { style: { fontSize: "28px", color: "var(--accent)" } }, "5");
  score.addEventListener("input", () => (val.textContent = score.value));
  const result = h("div", { class: "muted" }, "Оцени состояние и получи короткий совет");
  const give = () => {
    const v = Number(score.value);
    update((dd) => dd.burnout_checks.unshift({ date: localIso(new Date()), score: v }));
    result.className = "note ok";
    result.replaceChildren(icon("leaf"), v <= 3 ? "Сейчас лучше снизить нагрузку: пауза, вода, короткий разговор с близким." :
      v <= 6 ? "Состояние среднее. Сделай один спокойный блок: дыхание 4–7–8 или прогулка." : "Состояние хорошее. Закрепи его: закончи одну важную задачу и не перегружай вечер.");
    if (v <= 6) result.append(btn("Дыхание", () => go("breathing"), { kind: "quiet", icon: "arrow" }));
  };
  const recent = d.burnout_checks.slice(0, 7);
  return h("div", { class: "view narrow" }, head("Анти-выгорание", "1 — совсем тяжело, 10 — отличное состояние"),
    card("tint", h("div", { class: "row between" }, h("b", null, "Как ты сейчас?"), val), score, h("div", null, btn("Получить совет", give, { kind: "accent" })), result),
    recent.length ? card("", h("b", null, "Последние оценки"), h("div", { class: "row" }, recent.map((c) => chip(`${c.date.slice(5, 10).split("-").reverse().join(".")} · ${c.score}`, c.score <= 3 ? "var(--error)" : c.score <= 6 ? "var(--accent)" : "var(--primary)")))) : null,
    card("", h("h2", { class: "section" }, "Базовые практики"), h("ol", { class: "steps" }, TIPS.map((t) => h("li", null, t)))));
}

/* ================================================================ quotes */
let QUOTES = null, TOPICS = [];
const quoteState = { topic: "all", remaining: [], current: null, playing: true, still: false };
async function loadQuotes() {
  if (QUOTES) return;
  const r = await fetch("quotes.json");
  const j = await r.json();
  QUOTES = j.quotes; TOPICS = j.topics;
}
function quoteSource(q) {
  const [, , , volume, date, page] = q;
  const book = volume === 41 || volume === 42 ? "Круг чтения" : "На каждый день";
  return { label: `«${book}» · ${date}`, url: `https://tolstoy.ru/online/90/${volume}/` + (page ? `#${page}` : "") };
}
function nextQuote() {
  const pool = QUOTES.filter((q) => quoteState.topic === "all" || q[2] === quoteState.topic);
  if (!quoteState.remaining.length) {
    quoteState.remaining = [...pool].sort(() => Math.random() - 0.5);
    if (quoteState.remaining.length > 1 && quoteState.remaining.at(-1) === quoteState.current) quoteState.remaining.unshift(quoteState.remaining.pop());
  }
  quoteState.current = quoteState.remaining.pop();
}
function renderQuotes() {
  if (!QUOTES) {
    loadQuotes().then(() => { if (current === "quotes") rerender(); }).catch(() => toast("Не удалось загрузить цитаты", false));
    return h("div", { class: "view narrow" }, head("Цитаты", "Загружаю подборку…"));
  }
  if (!quoteState.current) nextQuote();
  const q = quoteState.current, src = quoteSource(q);
  const topic = h("select", { class: "input", onchange: (e) => { quoteState.topic = e.target.value; quoteState.remaining = []; nextQuote(); rerender(); } },
    h("option", { value: "all", selected: quoteState.topic === "all" }, "Все темы"), TOPICS.map((t) => h("option", { value: t, selected: quoteState.topic === t }, t)));
  const pool = QUOTES.filter((x) => quoteState.topic === "all" || x[2] === quoteState.topic);
  const sample = [...pool].sort(() => Math.random() - 0.5).slice(0, 10);
  const pick = (x) => () => { quoteState.current = x; rerender(); window.scrollTo({ top: 0, behavior: motionOn() ? "smooth" : "auto" }); };
  const qcard = (x, full) => h("button", { type: "button", class: `qcard ${full ? "full" : ""}`, onclick: pick(x), title: "Показать крупно" }, h("p", null, `«${x[0]}»`), h("b", { class: "muted small" }, x[1]));
  const still = quoteState.still || !motionOn();
  const marquee = h("div", { class: `marquee ${quoteState.playing ? "" : "paused"}` }, h("div", { class: "marquee-track" }, sample.map((x) => qcard(x)), sample.map((x) => qcard(x))));
  const playBtn = iconBtn(quoteState.playing ? "pause" : "play", quoteState.playing ? "Пауза" : "Продолжить", () => { quoteState.playing = !quoteState.playing; rerender(); });
  const copy = async () => {
    const text = `«${q[0]}»\n— ${q[1]}\n${src.url}`;
    try { await navigator.clipboard.writeText(text); toast("Цитата скопирована"); } catch (_) { toast("Не удалось скопировать", false); }
  };
  const share = navigator.share ? btn("Поделиться", () => navigator.share({ text: `«${q[0]}»\n— ${q[1]}` }).catch(() => {}), { kind: "outline", icon: "share" }) : null;
  return h("div", { class: "view narrow" },
    head("Цитаты", `${QUOTES.length} цитат о действии, стойкости, учёбе и отношениях`),
    field("Тема", topic),
    card("tint-primary", h("div", { style: { color: "var(--primary)" } }, icon("quote")), h("p", { class: "quote-big" }, `«${q[0]}»`), h("b", { style: { color: "var(--primary)" } }, q[1]),
      h("a", { href: src.url, target: "_blank", rel: "noopener", class: "row nowrap small", style: { gap: "6px", fontWeight: 600 } }, icon("external"), src.label)),
    h("div", { class: "row" }, btn("Новая цитата", () => { nextQuote(); rerender(); }, { icon: "arrow" }), btn("Копировать", copy, { kind: "outline", icon: "copy" }), share),
    h("div", { class: "row nowrap" }, h("h2", { class: "section grow" }, "Лента подборки"), !still ? playBtn : null,
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: still, disabled: !motionOn(), onchange: (e) => { quoteState.still = e.target.checked; rerender(); } }), "Статично")),
    still ? h("div", { class: "list" }, sample.slice(0, 5).map((x) => qcard(x, true))) : marquee);
}

/* ================================================================ alarms */
function renderAlarms() {
  const d = load();
  const time = input({ type: "time" }), label = input({ placeholder: "Например, тренировка" });
  const fTime = field("Время", time), fLabel = field("Подпись", label);
  const form = h("form", { class: "stack", novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if (!validTime(time.value)) return fTime.setError("Выберите время");
    update((dd) => dd.alarms.push({ time: time.value, label: label.value.trim() || "Будильник" }));
    askNotifications(); rerender(); toast(`Будильник на ${time.value}`);
  } }, h("div", { class: "form-grid cols-2", style: { gridTemplateColumns: "" } }, fTime, fLabel), h("div", null, btn("Поставить", null, { type: "submit", icon: "alarm" })));
  const perm = "Notification" in window ? Notification.permission : "unsupported";
  const alarms = d.alarms.map((a, i) => [i, a]).sort((x, y) => x[1].time.localeCompare(y[1].time));
  return h("div", { class: "view narrow" }, head("Будильники", "Срабатывают со звуком и уведомлением, пока SelfDev открыт"),
    perm === "default" ? h("div", { class: "note" }, icon("bell"), h("span", { class: "grow" }, "Разреши уведомления, чтобы будильник был виден, даже если ты в другой вкладке."), btn("Разрешить", askNotifications, { kind: "quiet" })) : null,
    perm === "denied" ? h("div", { class: "note" }, icon("info"), "Уведомления запрещены в настройках браузера. Будильник покажется внутри приложения.") : null,
    card("", form),
    h("div", { class: "list" }, alarms.length ? alarms.map(([i, a]) => h("div", { class: "item" }, h("b", { style: { fontSize: "22px", fontVariantNumeric: "tabular-nums" } }, a.time), h("span", { class: "grow", style: { overflowWrap: "anywhere" } }, a.label),
      iconBtn("trash", "Удалить будильник", () => { update((dd) => dd.alarms.splice(i, 1)); rerender(); }, true))) : empty("alarm", "Будильников пока нет")));
}
async function askNotifications() {
  if (!("Notification" in window) || Notification.permission !== "default") return;
  try { await Notification.requestPermission(); } catch (_) {}
  if (current === "alarms" || current === "settings") rerender();
}
const fired = new Set();
function checkAlarms() {
  const now = new Date(), hm = nowHM(now), today = todayKey();
  const d = load();
  for (const a of d.alarms) {
    const key = `${today}|${a.time}|${a.label}`;
    if (a.time === hm && !fired.has(key)) { fired.add(key); notify("Будильник", a.label); }
  }
  for (const t of d.schedule) {
    if (t.done || !t.reminder || t.date !== today) continue;
    const key = `${today}|task|${t.reminder}|${t.text}`;
    if (t.reminder === hm && !fired.has(key)) { fired.add(key); notify("Напоминание", t.text); }
  }
  libraryReminder(hm, today, fired);
  for (const k of fired) if (!k.startsWith(today)) fired.delete(k);
}

/* ================================================================ achievements */
function renderAchievements() {
  checkAchievements(false);
  const d = load();
  const got = Object.fromEntries(d.achievements.map((a) => [a.id, a.unlocked_at.slice(0, 10)]));
  const n = Object.keys(got).length;
  return h("div", { class: "view" }, head("Достижения", "Маленькие победы — большие перемены"),
    card("", h("div", { class: "row between" }, h("b", null, "Открыто"), h("span", { class: "muted" }, `${n} из ${ACHIEVEMENTS.length}`)), progress(n / ACHIEVEMENTS.length, "#F59E0B")),
    h("div", { class: "grid" }, ACHIEVEMENTS.map(([id, em, title, desc]) => h("div", { class: `ach s-6 m-6 ${got[id] ? "on" : ""}` }, h("div", { class: "em" }, got[id] ? em : "🔒"),
      h("div", { class: "grow stack tight" }, h("b", null, title), h("span", { class: "muted small" }, desc), got[id] && h("span", { class: "small", style: { color: "var(--primary)", fontWeight: 600 } }, `Открыто: ${prettyDate(got[id])}`))))));
}

/* ================================================================ transfer to LIFEOS and 2027go */
const TRANSFER_NAMES = { tasks: "задачи", goals: "цели", habits: "привычки", sleep: "сон", diary: "дневник", wellbeing: "оценки состояния" };
const countWords = (counts) => Object.entries(counts).map(([k, n]) => `${TRANSFER_NAMES[k]}: ${n}`).join(", ");
function transferCard(saveFile) {
  const T = SelfDevTransfer, chosen = new Set();
  const status = h("div", { role: "status" });
  const preview = h("div", { class: "note" });
  const build = () => T.build(load(), [...chosen], new Date());
  const paint = () => {
    const { counts, left } = build();
    preview.replaceChildren(icon("info"), h("span", null, `В файл войдут ${countWords(counts)}.`,
      Object.keys(left).length ? ` Без названия или с неверной датой, останутся только в SelfDev: ${countWords(left)}.` : ""));
  };
  const personal = (key, label) => h("label", { class: "switch" }, h("input", { type: "checkbox", onchange: (e) => { if (e.target.checked) chosen.add(key); else chosen.delete(key); paint(); } }), label);
  const save = (kind) => async () => {
    const file = build(), calendar = kind === "ics";
    const name = calendar ? `selfdev-calendar-${todayKey()}.ics` : `selfdev-transfer-${todayKey()}.json`;
    const ok = await saveFile(name, calendar ? T.toICS(file) : T.toJSON(file), calendar ? "text/calendar" : "application/json", "Записи SelfDev");
    if (ok) status.replaceChildren(h("div", { class: "note ok" }, icon("check"), `Файл сохранён: ${name}. Записи в SelfDev не изменены.`));
  };
  paint();
  return card("transfer", h("div", { class: "row nowrap", style: { color: "var(--primary)" } }, icon("share"), h("h2", { class: "section", style: { color: "var(--text)" } }, "Передать в LIFEOS и 2027go")),
    h("div", { class: "muted small" }, "Записи копируются в файл, здесь ничего не удаляется. Ключи, переписка и настройки в файл не попадают."),
    h("b", { class: "small" }, "Личное добавляется, только если отметить:"),
    personal("sleep", "Сон"), personal("diary", "Дневник и настроение"), personal("wellbeing", "Оценки состояния"),
    preview,
    h("div", { class: "row" }, btn("Файл календаря", save("ics"), { icon: "calendar" }), btn("Все записи", save("json"), { kind: "outline", icon: "download" })),
    h("div", { class: "muted small" }, "Календарь (.ics) с открытыми задачами и сроками целей LIFEOS и 2027go читают уже сейчас. 2027go берёт только задачи со временем и при повторе добавит их ещё раз. «Все записи» (.json) пригодятся, когда обе программы научатся их читать."),
    status);
}

/* ================================================================ settings */
function renderSettings() {
  const status = h("div");
  const setStatus = (text, ok) => status.replaceChildren(h("div", { class: `note ${ok ? "ok" : "bad"}` }, icon(ok ? "check" : "info"), text));
  const saveFile = async (name, content, type, title) => {
    const blob = new Blob([content], { type });
    const file = new File([blob], name, { type });
    // On phones, the share sheet lets you save to Files / Drive / Telegram.
    if (navigator.canShare?.({ files: [file] }) && matchMedia("(pointer: coarse)").matches) {
      try { await navigator.share({ files: [file], title }); return true; }
      catch (e) { if (e.name === "AbortError") return false; }
    }
    const a = h("a", { href: URL.createObjectURL(blob), download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    return true;
  };
  const exportBackup = async () => {
    const name = `selfdev-backup-${todayKey()}.json`;
    if (await saveFile(name, exportJSON(), "application/json", "Резервная копия SelfDev")) setStatus(`Резервная копия сохранена: ${name}`, true);
  };
  const picker = h("input", { type: "file", accept: ".json,application/json", hidden: true, onchange: async (e) => {
    const f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    try {
      const data = parseBackup(await f.text());
      save(data); LAST_PROBLEM = null; applyTheme();
      setStatus(`Данные восстановлены из «${f.name}»: задач ${data.schedule.length}, привычек ${data.habits.length}, записей в дневнике ${data.diary.length}.`, true);
    } catch (err) {
      if (err instanceof StorageWriteError) { setStatus(err.message, false); return; }
      setStatus(`Файл «${f.name}» не подходит: ${err instanceof InvalidData ? err.message : "ошибка чтения"}. Текущие записи не изменены.`, false);
    }
  } });
  const motion = h("input", { type: "checkbox", checked: !!load().reduce_motion, onchange: (e) => { update((dd) => { dd.reduce_motion = e.target.checked; }); applyTheme(); } });
  const dark = h("input", { type: "checkbox", checked: load().theme === "dark", onchange: () => toggleTheme() });
  const perm = "Notification" in window ? Notification.permission : "unsupported";
  const wipe = () => {
    openDialog("Удалить все данные?", h("p", { class: "muted", style: { margin: 0 } }, "Все задачи, привычки, записи и статистика будут удалены с этого устройства. Сначала лучше экспортировать резервную копию."),
      [btn("Отмена", closeDialog, { kind: "quiet" }), btn("Удалить всё", () => { save(clone(DEFAULT)); applyTheme(); closeDialog(); rerender(); toast("Данные удалены"); }, { kind: "quiet danger" })]);
  };
  return h("div", { class: "view narrow" }, head("Настройки", "Резервная копия, передача записей и оформление"),
    LAST_PROBLEM ? h("div", { class: "note bad" }, icon("info"), LAST_PROBLEM.message) : null,
    card("", h("div", { class: "row nowrap", style: { color: "var(--primary)" } }, icon("shield"), h("h2", { class: "section", style: { color: "var(--text)" } }, "Резервная копия")),
      h("div", { class: "muted small" }, "Данные хранятся только на этом устройстве, в браузере. Экспорт сохраняет все записи в файл: его можно перенести на другое устройство или открыть в настольной версии SelfDev."),
      h("div", { class: "row" }, btn("Экспортировать копию", exportBackup, { icon: "download" }), btn("Восстановить из копии", () => picker.click(), { kind: "outline", icon: "upload" }), picker),
      status),
    transferCard(saveFile),
    card("", h("div", { class: "row nowrap", style: { color: "var(--primary)" } }, icon("motion"), h("h2", { class: "section", style: { color: "var(--text)" } }, "Оформление")),
      h("label", { class: "switch" }, dark, "Тёмная тема"),
      h("label", { class: "switch" }, motion, "Меньше анимации"),
      h("div", { class: "muted small" }, "Если в системе включено уменьшение движения, анимации выключаются автоматически.")),
    card("", h("div", { class: "row nowrap", style: { color: "var(--primary)" } }, icon("bell"), h("h2", { class: "section", style: { color: "var(--text)" } }, "Уведомления")),
      h("div", { class: "muted small" }, perm === "granted" ? "Разрешены. Будильники и напоминания покажутся системным уведомлением." : perm === "denied" ? "Запрещены в настройках браузера или телефона." :
        perm === "unsupported" ? (isIOS() && !isStandalone() ? "На iPhone уведомления работают после установки на экран «Домой»." : "Этот браузер не поддерживает уведомления.") : "Пока не разрешены."),
      perm === "default" ? h("div", null, btn("Разрешить уведомления", askNotifications, { kind: "outline", icon: "bell" })) : null),
    card("", h("h2", { class: "section", style: { color: "var(--error)" } }, "Опасная зона"), h("div", null, btn("Удалить все данные", wipe, { kind: "quiet danger", icon: "trash" }))));
}

/* ================================================================ install */
let installPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installPrompt = e; if (current === "install") rerender(); });
window.addEventListener("appinstalled", () => { installPrompt = null; toast("SelfDev установлен"); if (current === "install") rerender(); });
const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const isStandalone = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
function renderInstall() {
  const platform = (title, pic, steps, extra) => card("", h("div", { class: "platform" }, h("div", { class: "pic" }, pic),
    h("div", { class: "grow stack" }, h("b", null, title), h("ol", { class: "steps" }, steps.map((s) => h("li", null, s))), extra)));
  const ios = isIOS(), android = /android/i.test(navigator.userAgent);
  const install = async () => { if (!installPrompt) return; installPrompt.prompt(); await installPrompt.userChoice.catch(() => {}); installPrompt = null; rerender(); };
  const cards = [
    platform("iPhone и iPad", icon("phone"), ["Открой эту страницу в Safari", "Нажми «Поделиться» (квадрат со стрелкой вверх)", "Выбери «На экран „Домой“» и нажми «Добавить»"]),
    platform("Android", icon("phone"), ["Открой страницу в Chrome", "Нажми ⋮ в правом верхнем углу", "Выбери «Установить приложение» или «Добавить на гл. экран»"]),
    platform("Компьютер: Windows, macOS, Linux", icon("laptop"), ["Открой страницу в Chrome или Edge", "Нажми значок установки в адресной строке справа", "Или меню ⋮ → «Установить SelfDev»"], h("div", { class: "muted small" }, "В Safari на Mac: «Файл» → «Добавить в Dock».")),
  ];
  if (ios) cards.unshift(cards.splice(0, 1)[0]); else if (android) cards.unshift(cards.splice(1, 1)[0]);
  return h("div", { class: "view narrow" }, head("Установить SelfDev", "Одно приложение для телефона и компьютера. Работает без интернета."),
    isStandalone() ? h("div", { class: "note ok" }, icon("check"), "SelfDev уже установлен и открыт как приложение.") :
      installPrompt ? card("tint-primary", h("b", null, "Можно установить в один клик"), btn("Установить SelfDev", install, { icon: "download" })) : null,
    cards,
    h("div", { class: "note" }, icon("info"), "Данные хранятся на каждом устройстве отдельно. Чтобы перенести их, сделай экспорт в «Настройках» и восстанови копию на другом устройстве."));
}

/* ================================================================ pomodoro */
const MODES = {
  focus: ["Фокус", 25, "Один конкретный шаг без отвлечений", "var(--primary)"],
  short: ["Короткий отдых", 5, "Встань, вода, глаза от экрана", "var(--accent)"],
  long: ["Длинный отдых", 15, "Спокойная перезагрузка перед новым блоком", "var(--accent)"],
};
const POMO_KEY = "selfdev.pomodoro.state";
function readPomo() {
  try {
    const state = JSON.parse(localStorage.getItem(POMO_KEY));
    if (state && Object.hasOwn(MODES, state.mode) && isNum(state.seconds) && state.seconds >= 0
      && isNum(state.total) && state.total > 0 && state.seconds <= state.total
      && (state.deadline === null || (isNum(state.deadline) && state.deadline > 0))) {
      return { ...state, running: state.deadline !== null };
    }
  } catch (_) { /* The timer can run without browser storage. */ }
  return { mode: "focus", seconds: 25 * 60, total: 25 * 60, deadline: null, running: false };
}
const pomo = readPomo();
let timerPersisted = true;
function savePomo() {
  const { mode, seconds, total, deadline } = pomo;
  try {
    localStorage.setItem(POMO_KEY, JSON.stringify({ mode, seconds, total, deadline }));
    timerPersisted = true;
  } catch (_) {
    if (timerPersisted) toast("Таймер работает, но его состояние не сохранится после закрытия страницы.", false);
    timerPersisted = false;
  }
}
let pomoView = null;
function pomoRemaining() { return pomo.deadline ? Math.max(0, (pomo.deadline - Date.now()) / 1000) : pomo.seconds; }
function setMode(m) { pomo.mode = m; pomo.total = pomo.seconds = MODES[m][1] * 60; pomo.deadline = null; pomo.running = false; savePomo(); if (current === "pomodoro") rerender(); }
function pomoStart() { if (pomo.running || pomo.seconds <= 0) return; pomo.deadline = Date.now() + pomo.seconds * 1000; pomo.running = true; savePomo(); askNotifications(); if (current === "pomodoro") rerender(); }
function pomoPause() { if (!pomo.running) return; pomo.seconds = pomoRemaining(); if (pomo.seconds <= 0) return pomoFinish(); pomo.deadline = null; pomo.running = false; savePomo(); if (current === "pomodoro") rerender(); }
function pomoReset() { pomo.deadline = null; pomo.running = false; pomo.seconds = pomo.total; savePomo(); if (current === "pomodoro") rerender(); }
function startFocus() { if (pomo.running && pomo.mode === "focus") return; setMode("focus"); pomoStart(); }
let finishingPomo = false;
async function pomoFinish() {
  if (finishingPomo) return;
  finishingPomo = true;
  const deadline = pomo.deadline;
  const finish = () => {
    if (pomo.deadline !== deadline) return;
    if (timerPersisted && readPomo().deadline !== deadline) {
      Object.assign(pomo, readPomo());
      if (current === "pomodoro" || current === "home") rerender();
      return;
    }
    const wasFocus = pomo.mode === "focus";
    try {
      if (wasFocus) {
        CACHE = null;
        const day = dateKey(new Date(deadline));
        update((data) => { data.pomodoro[day] = (data.pomodoro[day] || 0) + 1; });
      }
    } catch (error) {
      if (!(error instanceof StorageWriteError)) throw error;
      toast(error.message, false);
    }
    pomo.deadline = null; pomo.running = false; pomo.seconds = 0; savePomo();
    notify("Pomodoro", wasFocus ? "Фокус-сессия завершена. Время отдохнуть." : "Отдых закончен. Можно возвращаться к делу.");
    if (current === "pomodoro" || current === "home") rerender();
  };
  try {
    if (navigator.locks) await navigator.locks.request(POMO_KEY, finish);
    else finish();
  } finally {
    finishingPomo = false;
  }
}
function renderPomodoro() {
  const [title, , hint, color] = MODES[pomo.mode];
  const R = 100, C = 2 * Math.PI * R;
  const fg = svg("circle", { class: "fg", cx: 120, cy: 120, r: R, "stroke-dasharray": C, "stroke-dashoffset": 0 });
  const ring = svg("svg", { class: "timer-ring", viewBox: "0 0 240 240", "aria-hidden": "true" }, svg("circle", { class: "bg", cx: 120, cy: 120, r: R }), fg);
  const display = h("div", { class: "timer-display", role: "timer", "aria-live": "off" });
  const phase = h("div", { class: "timer-phase" });
  const pct = h("div", { class: "muted small" });
  const timer = h("div", { class: `timer ${pomo.running ? "running" : ""}`, "--c": color }, h("div", { class: "timer-inner" }, ring, h("div", { class: "timer-text" }, phase, display, h("div", { class: "timer-hint" }, pomo.seconds <= 0 && !pomo.running ? "Выбери режим или сбрось таймер" : hint))));
  const paint = () => {
    const rem = pomoRemaining(), p = Math.max(0, Math.min(1, rem / (pomo.total || 1)));
    const s = Math.ceil(rem);
    display.textContent = `${pad(Math.floor(s / 60))}:${pad(s % 60)}`;
    fg.setAttribute("stroke-dashoffset", String(C * (1 - p)));
    pct.textContent = `${Math.round(p * 100)}% осталось`;
    phase.textContent = rem <= 0 ? "Готово" : pomo.running || pomo.seconds === pomo.total ? title : "Пауза";
    if (pomo.running) document.title = `${display.textContent} · ${title}`;
  };
  paint();
  pomoView = paint;
  cleanup.push(() => { pomoView = null; });
  const paused = pomo.seconds > 0 && pomo.seconds < pomo.total && !pomo.running;
  const start = btn(paused ? "Продолжить" : "Старт", pomoStart, { icon: "play", disabled: pomo.running || pomo.seconds <= 0, class: pomo.mode === "focus" ? "" : "accent" });
  start.style.minWidth = "150px";
  const pause = btn("Пауза", pomoPause, { kind: "outline", icon: "pause", disabled: !pomo.running }); pause.style.minWidth = "150px";
  const stats = load().pomodoro, today = new Date();
  const week = [];
  for (let o = 6; o >= 0; o--) {
    const day = addDays(today, -o), n = stats[dateKey(day)] || 0;
    week.push(h("div", { class: `day ${n ? "has" : ""} ${o === 0 ? "today" : ""}`, title: prettyDate(dateKey(day)), style: n ? { background: `color-mix(in srgb, var(--primary) ${Math.min(8 + 6 * n, 40)}%, transparent)` } : null },
      WD_SHORT[(day.getDay() + 6) % 7], h("b", null, n)));
  }
  return h("div", { class: "view narrow", style: { alignItems: "center", textAlign: "center" } },
    h("div", { style: { alignSelf: "stretch", textAlign: "left" } }, head("Pomodoro", "Рабочие блоки и отдых без лишнего шума")),
    h("div", { class: "modes" }, Object.entries(MODES).map(([k, [t, min, , c]]) => h("button", { type: "button", class: "mode", "--mc": c, "aria-pressed": String(k === pomo.mode), onclick: () => setMode(k) }, h("b", null, t), h("span", null, `${min} мин`)))),
    timer, pct,
    h("div", { class: "row center" }, start, pause, btn("Сброс", pomoReset, { kind: "quiet", icon: "reset" })),
    card("", h("b", { style: { fontSize: "15px" } }, `Фокус-сессий сегодня: ${stats[todayKey()] || 0}`), h("div", { class: "muted small" }, "Перерывы сюда не входят. Последние 7 дней:"), h("div", { class: "week" }, week)));
}

/* ================================================================ clock */
let lastDay = todayKey();
function tick() {
  if (pomo.running) {
    if (pomoRemaining() <= 0) pomoFinish();
    else if (pomoView) pomoView();
  }
  if (todayKey() !== lastDay) { lastDay = todayKey(); rerender(); }
}
setInterval(tick, 500);
setInterval(checkAlarms, 10000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { tick(); checkAlarms(); } });

/* ================================================================ start */
function start() {
  load();
  buildNav();
  applyTheme();
  if (!location.hash) history.replaceState(null, "", "#/home");
  render();
  checkAlarms();
  if (LAST_PROBLEM) toast(LAST_PROBLEM.message, false);
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
  window.addEventListener("storage", (e) => {
    if (e.key === KEY || e.key === null) {
      CACHE = null;
      pendingCorruptCopy = null;
      LAST_PROBLEM = null;
      applyTheme();
      rerender();
    }
    if (e.key === POMO_KEY && timerPersisted) {
      Object.assign(pomo, readPomo());
      if (current === "pomodoro" || current === "home") rerender();
    }
  });
}
start();
