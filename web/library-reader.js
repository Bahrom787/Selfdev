/* SelfDev reader (web): EPUB, FB2, TXT and HTML as reflowable text, PDF through pdf.js.
 * Pages or scroll, contents, search, themes, fonts, bookmarks, highlights, notes,
 * dictionary and translation of a word, reading aloud, and a timer that counts only
 * real reading. Depends on app.js helpers and library.js. */
"use strict";

let RD = null; // the open book
const readerOpen = () => !!RD;
const READER_FONTS = { serif: "Чтение с засечками", sans: "Без засечек", mono: "Моноширинный" };
const READER_THEMES = { light: "Светлая", sepia: "Сепия", dark: "Тёмная" };
const HL_COLORS = { yellow: "Жёлтый", green: "Зелёный", blue: "Голубой", pink: "Розовый" };
const rprefs = () => LC.lib(load()).prefs.reader;

/* ================================================================ open & close */
async function openReader(rec, at = null) {
  if (RD) closeReader(true);
  let item = libData().items[rec.id];
  const before = item ? { shelf: item.shelf, last_opened: item.last_opened } : null;
  update((d) => {
    const it = LC.addToLibrary(d, rec, "reading");
    if (!it.shelf || it.shelf === "want") it.shelf = "reading";
    it.last_opened = LC.nowIso();
  });
  item = libData().items[rec.id];
  const t = toastProgress("Открываю книгу…");
  try {
    let stored = null;
    try { stored = await LibDB.get("files", rec.id); } catch (_) { stored = null; }
    let bytes, format;
    if (stored && stored.bytes) { bytes = new Uint8Array(stored.bytes); format = stored.format; }
    else {
      if (item.local) throw new LibError("Файл этой книги не найден в браузере. Загрузи его ещё раз через «Загрузить книгу».");
      const got = await downloadBook(item, (n, total, chapters) => t.set(chapters ? chapterProgress(n, total) : `Загружаю: ${formatBytes(n)}${total ? " из " + formatBytes(total) : ""}`));
      bytes = got.bytes; format = got.format;
      storeFile(rec.id, bytes, format, { auto: true }).catch(() => {});
    }
    if (format === "pdf") await startPdf(item, bytes.slice(), at);
    else startText(item, LF.parseBook(bytes, `book.${format}`, format === "html" ? "html" : ""), at);
    t.done("Приятного чтения");
  } catch (e) {
    const msg = e instanceof LibError || e instanceof LF.BookError ? e.message : "Книгу не удалось открыть";
    if (e.kind === "blocked" || e.kind === "http") t.close(); else t.fail(msg);
    try {
      update((d) => {
        const items = LC.lib(d).items, it = items[rec.id];
        if (!it) return;
        if (!before) delete items[rec.id]; else Object.assign(it, before);
      });
    } catch (_) { /* storage full: leave it as it is */ }
    if (e.kind === "blocked" || e.kind === "http") manualFileDialog(item);
  }
}

function buildShell(item, kind) {
  const p = rprefs();
  const el = h("div", { class: `reader theme-${p.theme} font-${p.font} mode-${p.mode} kind-${kind}`, role: "dialog", "aria-modal": "true", "aria-label": `Читалка: ${item.title}`, tabindex: "-1" });
  const title = h("div", { class: "r-title" }, h("b", null, item.title), h("span", { class: "r-sub" }, ""));
  const top = h("header", { class: "r-bar r-top" },
    iconBtn("left", "Закрыть книгу", () => closeReader()),
    title,
    iconBtn("list", "Содержание и закладки", () => tocDialog()),
    iconBtn("search", "Поиск в книге", () => searchDialog()),
    iconBtn("text", "Оформление", () => settingsDialog()),
    h("button", { type: "button", class: "icon-btn r-mark", "aria-label": "Закладка", title: "Закладка", onclick: () => toggleBookmark() }, icon("bookmark")),
    iconBtn("menu", "Ещё", () => moreDialog()));
  const viewport = h("div", { class: "r-viewport", tabindex: "0" });
  const stage = h("div", { class: "r-stage" }, viewport,
    h("button", { type: "button", class: "r-zone prev", "aria-label": "Предыдущая страница", onclick: () => turn(-1) }),
    h("button", { type: "button", class: "r-zone next", "aria-label": "Следующая страница", onclick: () => turn(1) }));
  const pos = h("span", { class: "r-pos" }), today = h("span", { class: "r-today" });
  const tts = h("div", { class: "r-tts", hidden: true });
  const bottom = h("footer", { class: "r-bar r-bottom" }, pos, tts, today);
  el.append(top, stage, bottom);
  return { el, top, title, viewport, stage, pos, today, tts, bottom };
}
function mountReader(item, kind, parts) {
  RD = { item, kind, ...parts, timer: new LC.ReadingTimer(), sessionStart: LC.nowIso(), pending: 0, urls: [], cleanup: [], chapter: 0, page: 0, pages: 1, block: 0 };
  document.body.append(parts.el);
  document.getElementById("app").inert = true;
  document.body.classList.add("reading");
  history.pushState({ reader: 1 }, "");
  const touch = () => RD && RD.timer.touch();
  for (const ev of ["pointerdown", "keydown", "wheel", "touchstart"]) parts.el.addEventListener(ev, touch, { passive: true });
  parts.viewport.addEventListener("scroll", () => { touch(); if (RD.kind === "text" && rprefs().mode === "scroll") scheduleSave(); }, { passive: true });
  const vis = () => RD && RD.timer.setVisible(!document.hidden);
  document.addEventListener("visibilitychange", vis);
  const onKey = (e) => {
    if (document.getElementById("dialog").open || e.target.closest?.("input,textarea,select")) return;
    if (["ArrowRight", "PageDown", " "].includes(e.key) && (rprefs().mode === "paged" || RD.kind === "pdf")) { e.preventDefault(); turn(1); }
    else if (["ArrowLeft", "PageUp"].includes(e.key) && (rprefs().mode === "paged" || RD.kind === "pdf")) { e.preventDefault(); turn(-1); }
    else if (e.key === "Escape") closeReader();
  };
  document.addEventListener("keydown", onKey);
  const onResize = () => { clearTimeout(RD.resizeT); RD.resizeT = setTimeout(() => RD && relayout(), 200); };
  window.addEventListener("resize", onResize);
  const tick = setInterval(commitTime, 15000), clock = setInterval(showToday, 5000);
  RD.cleanup.push(() => { document.removeEventListener("visibilitychange", vis); document.removeEventListener("keydown", onKey); window.removeEventListener("resize", onResize); clearInterval(tick); clearInterval(clock); });
  // Swipe to turn pages; a tap in the middle hides the bars.
  let sx = null, sy = 0;
  parts.stage.addEventListener("touchstart", (e) => { sx = e.touches[0].clientX; sy = e.touches[0].clientY; }, { passive: true });
  parts.stage.addEventListener("touchend", (e) => {
    if (sx == null) return;
    const dx = e.changedTouches[0].clientX - sx, dy = Math.abs(e.changedTouches[0].clientY - sy);
    if ((rprefs().mode === "paged" || RD.kind === "pdf") && Math.abs(dx) > 50 && dy < 60 && !hasSelection() && !(RD.kind === "pdf" && parts.viewport.scrollWidth > parts.viewport.clientWidth + 4)) turn(dx < 0 ? 1 : -1);
    sx = null;
  }, { passive: true });
  parts.viewport.addEventListener("click", (e) => {
    if (e.target.closest("a, mark, button, img")) return;
    if (hasSelection()) return;
    parts.el.classList.toggle("chrome-off");
  });
  RD.timer.touch();
  parts.el.focus({ preventScroll: true });
  showToday();
}
function closeReader(fromCode = false) {
  if (!RD) return;
  commitTime();
  savePosition(true);
  ttsStop();
  RD.cleanup.forEach((fn) => { try { fn(); } catch (_) { /* already gone */ } });
  for (const u of RD.urls) URL.revokeObjectURL(u);
  if (RD.pdf) RD.pdf.destroy();
  RD.el.remove();
  RD = null;
  document.getElementById("app").inert = false;
  document.body.classList.remove("reading");
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  closeDialog();
  if (!fromCode && history.state && history.state.reader) history.back();
  checkAchievements();
  refreshLibrary();
}
window.addEventListener("popstate", () => { if (RD) closeReader(true); });

/* ================================================================ time */
function commitTime() {
  if (!RD) return;
  const { seconds } = RD.timer.flush();
  RD.pending += seconds;
  if (RD.pending <= 0) return;
  let recorded = false, met = false;
  try {
    update((d) => {
      recorded = LC.recordSession(d, RD.item.id, RD.sessionStart, RD.pending, true);
      if (recorded) met = LC.afterReading(d).goal_met;
    });
  } catch (_) { return; }
  if (!recorded) return;
  RD.pending = 0;
  const key = `selfdev.goal-toast.${todayKey()}`;
  if (met && !sessionStorage.getItem(key)) { sessionStorage.setItem(key, "1"); toast("Цель чтения на сегодня выполнена 🎉"); }
  checkAchievements();
}
function showToday() {
  if (!RD) return;
  const d = load(), s = LC.secondsOn(d, new Date()) + RD.pending + Math.floor(RD.timer.seconds), goal = LC.goalSeconds(d);
  RD.today.textContent = `Сегодня ${Math.floor(s / 60)} из ${Math.round(goal / 60)} мин${RD.timer.active ? "" : " · пауза"}`;
}

/* ================================================================ text books */
function startText(item, book, at) {
  const parts = buildShell(item, "text");
  mountReader(item, "text", parts);
  RD.book = book;
  RD.urls = book.urls || [];
  RD.counts = book.counts;
  RD.article = h("article", { class: "r-page", lang: book.lang || item.lang || "" });
  parts.viewport.append(RD.article);
  parts.viewport.addEventListener("click", onBookClick);
  setupSelection();
  const pos = at || item.position || { chapter: 0, block: 0 };
  applyLook();
  showChapter(Math.max(0, Math.min((pos.chapter | 0), book.chapters.length - 1)), pos.block | 0);
}
const blockTag = { h1: "h2", h2: "h3", h3: "h4", h4: "h5", q: "blockquote", pre: "pre", li: "p", v: "p", author: "p", cap: "p", p: "p" };
function renderBlock(b, i) {
  if (b.t === "img") return h("figure", { "data-b": i, class: "r-img" }, h("img", { src: b.src, alt: b.alt || "", loading: "lazy" }));
  if (b.t === "hr") return h("hr", { "data-b": i });
  const el = document.createElement(blockTag[b.t] || "p");
  el.dataset.b = i;
  if (["li", "v", "author", "cap"].includes(b.t)) el.className = `b-${b.t}`;
  el.innerHTML = b.h; // b.h is rebuilt by LibraryFormats from a tag whitelist with escaped text
  return el;
}
function showChapter(ch, block = 0, { end = false } = {}) {
  const book = RD.book;
  RD.chapter = ch;
  const blocks = book.chapters[ch].blocks;
  RD.article.replaceChildren(...blocks.map(renderBlock));
  if (ch === book.chapters.length - 1) RD.article.append(h("div", { class: "r-end", "data-end": "1" }, h("b", null, "Конец книги"),
    btn("Отметить прочитанной", () => markFinished(), { icon: "check" })));
  else if (rprefs().mode === "scroll") RD.article.append(h("div", { class: "r-end" }, btn("Следующая глава", () => showChapter(ch + 1), { kind: "outline", icon: "right" })));
  applyMarks();
  RD.title.querySelector(".r-sub").textContent = book.chapters[ch].title || "";
  requestAnimationFrame(() => {
    if (!RD) return;
    measure();
    if (end) goPage(RD.pages - 1);
    else goBlock(block);
    savePosition();
  });
}
function applyLook() {
  const p = rprefs();
  const el = RD.el;
  el.className = `reader theme-${p.theme} font-${p.font} mode-${p.mode} kind-${RD.kind}${el.classList.contains("chrome-off") ? " chrome-off" : ""}`;
  el.style.setProperty("--r-size", `${p.size}px`);
  el.style.setProperty("--r-leading", String(p.line));
  el.style.setProperty("--r-width", `${p.width}px`);
}
function measure() {
  if (RD.kind !== "text") return;
  const vp = RD.viewport, W = vp.clientWidth, Hh = vp.clientHeight;
  if (rprefs().mode === "scroll") { RD.pages = 1; RD.article.style.cssText = ""; return; }
  const pad = Math.max(18, Math.floor((W - Math.min(rprefs().width, W - 36)) / 2));
  RD.W = W; RD.pad = pad;
  Object.assign(RD.article.style, { width: `${W - 2 * pad}px`, marginLeft: `${pad}px`, height: `${Hh}px`, columnWidth: `${W - 2 * pad}px`, columnGap: `${2 * pad}px` });
  const last = RD.article.lastElementChild;
  const rects = last ? last.getClientRects() : [];
  const r = rects.length ? rects[rects.length - 1] : null;
  const x = r ? r.left - vp.getBoundingClientRect().left + vp.scrollLeft : 0;
  RD.pages = Math.max(1, Math.floor(x / W) + 1);
}
function goPage(n) {
  RD.page = Math.max(0, Math.min(n, RD.pages - 1));
  RD.viewport.scrollLeft = RD.page * RD.W;
  updatePos();
}
function blockEl(i) { return RD.article.querySelector(`[data-b="${i}"]`); }
function goBlock(i, flash = false) {
  const el = blockEl(i) || blockEl(0);
  if (!el) return;
  if (rprefs().mode === "scroll") { el.scrollIntoView({ block: "start" }); RD.viewport.scrollTop -= 8; }
  else {
    const rect = el.getClientRects()[0] || el.getBoundingClientRect();
    const x = rect.left - RD.viewport.getBoundingClientRect().left + RD.viewport.scrollLeft;
    goPage(Math.floor((x + 2) / RD.W));
  }
  if (flash) { el.classList.add("r-flash"); setTimeout(() => el.classList.remove("r-flash"), 1600); }
  updatePos();
}
function visibleBlock() {
  // The first block that starts on the screen, so going back to it lands on this same page;
  // a block carried over from the page before counts only when nothing starts here.
  const vr = RD.viewport.getBoundingClientRect();
  const scroll = RD.el.classList.contains("mode-scroll"); // the layout on screen, which may lag a just-changed setting
  let carried = null;
  for (const el of RD.article.querySelectorAll("[data-b]")) {
    const rects = el.getClientRects();
    if (!rects.length) continue;
    const first = rects[0];
    const starts = scroll ? first.top >= vr.top - 4 && first.top < vr.bottom : first.left >= vr.left - 2 && first.left < vr.right - 2;
    if (starts) return Number(el.dataset.b);
    if (carried === null) for (const r of rects) if (scroll ? r.bottom > vr.top + 4 && r.top < vr.bottom : r.right > vr.left + 2 && r.left < vr.right - 2) { carried = Number(el.dataset.b); break; }
    if (scroll ? first.top >= vr.bottom : first.left >= vr.right) break;
  }
  return carried ?? 0;
}
function turn(dir) {
  if (!RD) return;
  RD.timer.touch();
  if (RD.kind === "pdf") return pdfTurn(dir);
  if (rprefs().mode === "scroll") { RD.viewport.scrollBy({ top: dir * RD.viewport.clientHeight * 0.9, behavior: motionOn() ? "smooth" : "auto" }); return; }
  const next = RD.page + dir;
  if (next >= RD.pages) { if (RD.chapter < RD.book.chapters.length - 1) showChapter(RD.chapter + 1); else markFinished(true); return; }
  if (next < 0) { if (RD.chapter > 0) showChapter(RD.chapter - 1, 0, { end: true }); return; }
  goPage(next);
  savePosition();
}
function relayout() {
  if (RD.kind === "pdf") return pdfRelayout();
  const b = visibleBlock();
  applyLook();
  measure();
  goBlock(b);
}
function updatePos() {
  if (!RD) return;
  if (RD.kind === "pdf") { RD.pos.textContent = `Стр. ${RD.pageNo} из ${RD.pdf.numPages} · ${Math.round((RD.pageNo / RD.pdf.numPages) * 100)}%`; markState(); return; }
  RD.block = visibleBlock();
  const pct = Math.round(LC.progressFromPosition(RD.counts, { chapter: RD.chapter, block: RD.block }) * 100);
  const pageText = rprefs().mode === "paged" ? `Стр. ${RD.page + 1} из ${RD.pages} · ` : "";
  RD.pos.textContent = `${pageText}Глава ${RD.chapter + 1} из ${RD.book.chapters.length} · ${pct}%`;
  markState();
}
let saveTimer = null;
function scheduleSave() { clearTimeout(saveTimer); saveTimer = setTimeout(() => savePosition(), 800); }
function savePosition(now = false) {
  if (!RD) return;
  if (!now) { clearTimeout(saveTimer); }
  updatePos();
  const pos = RD.kind === "pdf" ? { page: RD.pageNo } : { chapter: RD.chapter, block: RD.block };
  const counts = RD.counts;
  try {
    update((d) => {
      const it = LC.lib(d).items[RD.item.id];
      if (!it) return;
      it.position = pos;
      it.progress = Math.max(LC.progressFromPosition(counts, pos), it.shelf === "read" ? 1 : 0);
      it.last_opened = LC.nowIso();
    });
  } catch (_) { /* storage full: the reading goes on */ }
}
function markFinished(ask = false) {
  if (ask && !confirm("Это конец книги. Отметить её прочитанной?")) return;
  update((d) => { LC.setShelf(d, RD.item.id, "read"); });
  checkAchievements();
  toast("Книга на полке «Прочитанные» 🏁");
}
function onBookClick(e) {
  const a = e.target.closest("a[data-link]");
  if (a) {
    e.preventDefault();
    const key = a.dataset.link, at = RD.book.anchors[key] || RD.book.anchors[key.split("#")[0]];
    if (at) { RD.backStack = { chapter: RD.chapter, block: RD.block }; if (at[0] !== RD.chapter) showChapter(at[0], at[1]); else goBlock(at[1], true); toastBack(); }
    return;
  }
  const m = e.target.closest("mark[data-h]");
  if (m) { e.preventDefault(); highlightDialog(m.dataset.h); }
}
function toastBack() {
  const box = document.getElementById("toasts");
  const t = h("div", { class: "toast" }, h("span", { class: "grow" }, "Перешёл по ссылке"), btn("Назад", () => { const b = RD && RD.backStack; t.remove(); if (b) goTo(b.chapter, b.block); }, { kind: "quiet" }));
  box.append(t);
  setTimeout(() => t.remove(), 6000);
}
function goTo(chapter, block, flash = false) {
  if (RD.kind === "pdf") return pdfGo(chapter + 1);
  if (chapter !== RD.chapter) { showChapter(chapter, block); if (flash) setTimeout(() => RD && goBlock(block, true), 60); }
  else goBlock(block, flash);
  savePosition();
}

/* ================================================================ highlights & notes */
/** Where the marks of a chapter live on screen: the text of the open chapter, or the text layer of a PDF page. */
const markRoot = (chapter) => (RD.kind === "pdf" ? RD.viewport.querySelector(`.pdf-slot[data-p="${chapter + 1}"] .textLayer`)?.parentElement : chapter === RD.chapter ? RD.article : null);
const hasSelection = () => { const s = getSelection(); return s && !s.isCollapsed && String(s).trim().length > 0; };
function offsetIn(block, node, offset) { const r = document.createRange(); r.setStart(block, 0); r.setEnd(node, offset); return r.toString().length; }
function selectionInfo() {
  const sel = getSelection();
  if (!sel || sel.isCollapsed || !RD) return null;
  const range = sel.getRangeAt(0);
  const b1 = (range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement)?.closest("[data-b]");
  const b2 = (range.endContainer.nodeType === 1 ? range.endContainer : range.endContainer.parentElement)?.closest("[data-b]");
  if (!b1 || !RD.viewport.contains(b1)) return null;
  const pdf = RD.kind === "pdf", start = offsetIn(b1, range.startContainer, range.startOffset);
  // A PDF selection that runs onto the next page is kept up to the end of its first page.
  const whole = b2 && (!pdf || b2 === b1);
  if (!whole && !pdf) return null;
  const end = whole ? offsetIn(b2, range.endContainer, range.endOffset) : b1.textContent.length;
  const text = (pdf ? b1.textContent.slice(start, end).replace(/\s+/g, " ") : String(sel)).trim();
  if (!text) return null;
  return { chapter: pdf ? Number(b1.closest(".pdf-slot").dataset.p) - 1 : RD.chapter, block: Number(b1.dataset.b), start, end_block: pdf ? 0 : Number(b2.dataset.b), end, text: text.slice(0, 2000) };
}
/** Wraps the text between two (block, offset) points in <mark>. */
function wrapMarks(b1, o1, b2, o2, attrs, root = RD.article) {
  for (let b = b1; b <= b2; b++) {
    const el = root?.querySelector(`[data-b="${b}"]`);
    if (!el) continue;
    const from = b === b1 ? o1 : 0, to = b === b2 ? o2 : Infinity;
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const nodes = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) nodes.push(n);
    let pos = 0;
    for (const n of nodes) {
      const len = n.nodeValue.length, s = Math.max(from, pos), e = Math.min(to, pos + len);
      if (e > s) {
        let target = n;
        if (e - pos < len) target.splitText(e - pos);
        if (s - pos > 0) target = target.splitText(s - pos);
        const mark = document.createElement("mark");
        for (const [k, v] of Object.entries(attrs)) mark.setAttribute(k, v);
        target.parentNode.insertBefore(mark, target);
        mark.append(target);
      }
      pos += len;
    }
  }
}
function applyMarks(chapter = RD.chapter, root = RD.article) {
  const it = libData().items[RD.item.id];
  if (!it) return;
  for (const m of it.highlights.filter((x) => x.chapter === chapter)) {
    try { wrapMarks(m.block, m.start, m.end_block ?? m.block, m.end, { "data-h": m.id, class: `hl hl-${m.color || "yellow"}${m.note ? " has-note" : ""}` }, root); } catch (_) { /* text changed */ }
  }
  if (RD.kind === "text") for (const n of it.notes.filter((x) => x.chapter === RD.chapter)) blockEl(n.block)?.classList.add("r-noted");
}
function setupSelection() {
  const bar = h("div", { class: "r-selbar", hidden: true, role: "toolbar", "aria-label": "Действия с выделенным" },
    ...Object.keys(HL_COLORS).map((c) => h("button", { type: "button", class: `sw hl-${c}`, "aria-label": `Выделить: ${HL_COLORS[c]}`, title: HL_COLORS[c], onmousedown: (e) => e.preventDefault(), onclick: () => addHighlightFromSelection(c) })),
    selBtn("note", "Заметка", () => { const s = selectionInfo(); if (s) noteDialog(s); }),
    selBtn("info", "Словарь", () => { const s = selectionInfo(); if (s) lookupDialog(s.text, "dict"); }),
    selBtn("quote", "Перевод", () => { const s = selectionInfo(); if (s) lookupDialog(s.text, "translate"); }),
    aiReady() && selBtn("spark", "Спросить ассистента", () => { const s = selectionInfo(); if (s) readerAssistant(s.text); }),
    selBtn("sound", "Озвучить", () => { const s = selectionInfo(); if (s) speakText(s.text); }),
    selBtn("copy", "Копировать", () => { navigator.clipboard?.writeText(String(getSelection())).then(() => toast("Скопировано")).catch(() => {}); }));
  RD.el.append(bar);
  RD.selbar = bar;
  const place = () => {
    if (!RD) return;
    const s = getSelection();
    if (!s || s.isCollapsed || !RD.viewport.contains(s.anchorNode)) { bar.hidden = true; return; }
    const r = s.getRangeAt(0).getBoundingClientRect();
    bar.hidden = false;
    const bw = bar.offsetWidth || 320;
    bar.style.left = `${Math.max(8, Math.min(innerWidth - bw - 8, r.left + r.width / 2 - bw / 2))}px`;
    bar.style.top = `${r.top > 70 ? r.top - 52 : r.bottom + 10}px`;
  };
  const onSel = () => { clearTimeout(RD?.selT); if (RD) RD.selT = setTimeout(place, 180); };
  document.addEventListener("selectionchange", onSel);
  RD.cleanup.push(() => document.removeEventListener("selectionchange", onSel));
}
const selBtn = (ic, label, fn) => h("button", { type: "button", class: "icon-btn", "aria-label": label, title: label, onmousedown: (e) => e.preventDefault(), onclick: fn }, icon(ic));
function clearSelection() { getSelection()?.removeAllRanges(); if (RD?.selbar) RD.selbar.hidden = true; }
function addHighlightFromSelection(color, note = "") {
  const s = selectionInfo();
  if (!s) return;
  let mark;
  update((d) => { mark = LC.addHighlight(d, RD.item.id, { ...s, color, note }); });
  clearSelection();
  wrapMarks(mark.block, mark.start, mark.end_block, mark.end, { "data-h": mark.id, class: `hl hl-${color}${note ? " has-note" : ""}` }, markRoot(mark.chapter));
  return mark;
}
function rerenderChapter() {
  if (RD.kind === "pdf") { for (const slot of RD.viewport.querySelectorAll(".pdf-slot[data-done]")) { delete slot.dataset.done; pdfRender(Number(slot.dataset.p), slot); } return; }
  const b = visibleBlock();
  showChapter(RD.chapter, b);
}
function highlightDialog(id) {
  const it = libData().items[RD.item.id], m = it.highlights.find((x) => x.id === id);
  if (!m) return;
  const note = h("textarea", { class: "input", rows: 3, placeholder: "Твоя мысль об этом месте" }, m.note || "");
  const colors = h("div", { class: "row" }, Object.entries(HL_COLORS).map(([c, label]) => h("button", { type: "button", class: `sw big hl-${c}`, "aria-pressed": String(m.color === c), "aria-label": label,
    onclick: () => { update((d) => { LC.lib(d).items[RD.item.id].highlights.find((x) => x.id === id).color = c; }); closeDialog(); rerenderChapter(); } })));
  openDialog("Выделение", h("div", { class: "stack" }, h("blockquote", { class: "quote-mark" }, m.text), colors, field("Заметка", note)), [
    btn("Удалить", () => { update((d) => LC.removeMark(d, RD.item.id, "highlights", id)); closeDialog(); rerenderChapter(); }, { kind: "quiet danger" }),
    btn("Сохранить", () => { update((d) => { LC.lib(d).items[RD.item.id].highlights.find((x) => x.id === id).note = note.value.trim().slice(0, 5000); }); closeDialog(); rerenderChapter(); })]);
}
function noteDialog(sel) {
  const ta = h("textarea", { class: "input", rows: 4, placeholder: "Что важно запомнить?" });
  const f = field("Заметка", ta);
  const quote = sel ? sel.text : "";
  openDialog("Заметка", h("div", { class: "stack" }, quote ? h("blockquote", { class: "quote-mark" }, quote.slice(0, 400)) : h("p", { class: "muted small", style: { margin: 0 } }, "Заметка привяжется к текущему месту в книге"), f), [
    btn("Отмена", closeDialog, { kind: "quiet" }),
    btn("Сохранить", () => {
      const text = ta.value.trim();
      if (!text) return f.setError("Напиши заметку");
      if (sel) { addHighlightFromSelection("yellow", text.slice(0, 5000)); }
      else {
        const pos = RD.kind === "pdf" ? { chapter: RD.pageNo - 1, block: 0 } : { chapter: RD.chapter, block: RD.block };
        update((d) => LC.addNote(d, RD.item.id, pos.chapter, pos.block, text));
        if (RD.kind === "text") blockEl(pos.block)?.classList.add("r-noted");
      }
      closeDialog(); toast("Заметка сохранена");
    })]);
  setTimeout(() => ta.focus(), 50);
}

/* ================================================================ bookmarks, contents, search */
function currentMark() {
  const it = libData().items[RD.item.id];
  if (!it) return null;
  if (RD.kind === "pdf") return it.bookmarks.find((b) => b.chapter === RD.pageNo - 1);
  const shown = new Set(Array.from(RD.article.querySelectorAll("[data-b]")).filter((el) => {
    const vr = RD.viewport.getBoundingClientRect();
    return Array.from(el.getClientRects()).some((r) => (rprefs().mode === "scroll" ? r.bottom > vr.top && r.top < vr.bottom : r.right > vr.left + 2 && r.left < vr.right - 2));
  }).map((el) => Number(el.dataset.b)));
  return it.bookmarks.find((b) => b.chapter === RD.chapter && shown.has(b.block));
}
function markState() { const b = RD.el.querySelector(".r-mark"); if (b) b.setAttribute("aria-pressed", String(!!currentMark())); }
function toggleBookmark() {
  const have = currentMark();
  if (have) { update((d) => LC.removeMark(d, RD.item.id, "bookmarks", have.id)); toast("Закладка убрана"); }
  else {
    const label = RD.kind === "pdf" ? `Страница ${RD.pageNo}` : LF.plain(RD.book.chapters[RD.chapter].blocks[RD.block]?.h || "").slice(0, 80);
    update((d) => LC.addBookmark(d, RD.item.id, RD.kind === "pdf" ? RD.pageNo - 1 : RD.chapter, RD.kind === "pdf" ? 0 : RD.block, label));
    toast("Закладка добавлена");
  }
  markState();
}
function tocDialog(tab = "toc") {
  const it = libData().items[RD.item.id];
  const tabs = h("div", { class: "seg small" }, [["toc", "Содержание"], ["marks", "Закладки"], ["notes", "Заметки"]].map(([id, label]) =>
    h("button", { type: "button", class: "seg-btn", "aria-selected": String(tab === id), onclick: () => tocDialog(id) }, label)));
  let list;
  const row = (title, sub, fn, del) => h("div", { class: "item compact toc-row" }, h("button", { type: "button", class: "grow toc-link", onclick: () => { closeDialog(); fn(); } }, h("span", null, title), sub && h("span", { class: "muted small" }, sub)), del);
  if (tab === "toc") {
    const toc = RD.kind === "pdf" ? (RD.outline || []) : RD.book.toc;
    list = toc.length ? toc.map((t) => h("div", { style: { paddingLeft: `${(t.level || 0) * 14}px` } }, row(t.title, null, () => (RD.kind === "pdf" ? pdfGo(t.page) : goTo(t.chapter, t.block)))))
      : [h("p", { class: "muted" }, RD.kind === "pdf" ? "В этом PDF нет оглавления. Используй поиск или закладки." : "Оглавления нет")];
  } else if (tab === "marks") {
    list = it.bookmarks.length ? it.bookmarks.map((b) => row(b.label || "Закладка", RD.kind === "pdf" ? `Страница ${b.chapter + 1}` : `Глава ${b.chapter + 1}`, () => goTo(b.chapter, b.block),
      iconBtn("trash", "Удалить закладку", () => { update((d) => LC.removeMark(d, RD.item.id, "bookmarks", b.id)); tocDialog("marks"); markState(); }, true))) : [h("p", { class: "muted" }, "Закладок пока нет. Нажми на значок закладки вверху.")];
  } else {
    const all = [...it.highlights.map((m) => ({ m, kind: "highlights" })), ...it.notes.map((m) => ({ m, kind: "notes" }))].sort((a, b) => a.m.chapter - b.m.chapter || a.m.block - b.m.block);
    list = all.length ? all.map(({ m, kind }) => row(kind === "notes" ? m.text : m.text.slice(0, 160), kind === "highlights" && m.note ? m.note.slice(0, 120) : (RD.kind === "pdf" ? `Страница ${m.chapter + 1}` : `Глава ${m.chapter + 1}`), () => goTo(m.chapter, m.block, true),
      iconBtn("trash", "Удалить", () => { update((d) => LC.removeMark(d, RD.item.id, kind, m.id)); tocDialog("notes"); rerenderChapter(); }, true)))
      : [h("p", { class: "muted" }, "Выдели текст, чтобы сделать выделение или заметку")];
  }
  openDialog(RD.item.title, h("div", { class: "stack" }, tabs, h("div", { class: "list tight toc-list" }, list)), [
    tab === "notes" ? btn("Новая заметка", () => noteDialog(null), { kind: "outline", icon: "plus" }) : null, btn("Закрыть", closeDialog, { kind: "quiet" })]);
}
function searchDialog() {
  const q = input({ type: "search", placeholder: "Слово или фраза", enterkeyhint: "search" });
  const out = h("div", { class: "list tight toc-list" });
  const run = async () => {
    const term = q.value.trim().toLowerCase();
    if (term.length < 2) { out.replaceChildren(h("p", { class: "muted" }, "Введи хотя бы 2 буквы")); return; }
    out.replaceChildren(h("p", { class: "muted" }, "Ищу…"));
    const found = RD.kind === "pdf" ? await pdfSearch(term) : textSearch(term);
    out.replaceChildren(...(found.length ? [h("p", { class: "muted small", style: { margin: 0 } }, found.length >= 200 ? "Показаны первые 200 совпадений" : `Найдено: ${found.length}`),
      ...found.map((f) => h("button", { type: "button", class: "item compact toc-link", onclick: () => { closeDialog(); goTo(f.chapter, f.block, true); } },
        h("span", { class: "grow" }, f.before, h("b", null, f.hit), f.after), h("span", { class: "muted small" }, f.where)))] : [h("p", { class: "muted" }, "Ничего не нашлось")]));
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
  openDialog("Поиск в книге", h("div", { class: "stack" }, h("div", { class: "row nowrap" }, h("div", { class: "grow" }, q), btn("Найти", run)), out), [btn("Закрыть", closeDialog, { kind: "quiet" })]);
  setTimeout(() => q.focus(), 50);
}
function snippet(text, at, len) { return { before: (at > 40 ? "…" : "") + text.slice(Math.max(0, at - 40), at), hit: text.slice(at, at + len), after: text.slice(at + len, at + len + 60) + "…" }; }
function textSearch(term) {
  const out = [];
  RD.book.chapters.forEach((c, ci) => c.blocks.forEach((b, bi) => {
    if (out.length >= 200 || b.t === "img") return;
    const text = LF.plain(b.h).replace(/\s+/g, " ");
    const at = text.toLowerCase().indexOf(term);
    if (at >= 0) out.push({ chapter: ci, block: bi, where: `Гл. ${ci + 1}`, ...snippet(text, at, term.length) });
  }));
  return out;
}

/* ================================================================ settings */
function settingsDialog() {
  const p = rprefs();
  const set = (fn) => { update((d) => fn(LC.lib(d).prefs.reader)); relayout(); };
  const seg = (options, value, fn) => h("div", { class: "seg small" }, Object.entries(options).map(([k, label]) => h("button", { type: "button", class: "seg-btn", "aria-selected": String(value === k), onclick: (e) => {
    fn(k); e.currentTarget.parentElement.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b === e.currentTarget)));
  } }, label)));
  const range = (label, min, max, step, value, fmt, fn) => {
    const out = h("b", null, fmt(value));
    const r = input({ type: "range", min, max, step, value });
    r.addEventListener("input", () => { out.textContent = fmt(Number(r.value)); fn(Number(r.value)); });
    return h("div", { class: "stack tight" }, h("div", { class: "row between" }, h("span", { class: "muted small" }, label), out), r);
  };
  const isPdf = RD.kind === "pdf";
  openDialog("Оформление", h("div", { class: "stack" },
    seg(READER_THEMES, p.theme, (v) => set((r) => { r.theme = v; })),
    !isPdf && seg(READER_FONTS, p.font, (v) => set((r) => { r.font = v; })),
    seg({ paged: "Страницы", scroll: "Прокрутка" }, p.mode, (v) => { set((r) => { r.mode = v; }); if (!isPdf) rerenderChapter(); else pdfRelayout(); }),
    range(isPdf ? "Масштаб" : "Размер шрифта", 14, 32, 1, p.size, (v) => (isPdf ? `${Math.round((v / 18) * 100)}%` : `${v}px`), (v) => set((r) => { r.size = v; })),
    !isPdf && range("Межстрочный интервал", 1.2, 2.2, 0.1, p.line, (v) => v.toFixed(1), (v) => set((r) => { r.line = Math.round(v * 10) / 10; })),
    !isPdf && range("Ширина текста", 420, 960, 20, p.width, (v) => `${v}px`, (v) => set((r) => { r.width = v; })),
    isPdf ? h("p", { class: "muted small", style: { margin: 0 } }, "В PDF шрифт задан самой страницей, меняется только масштаб. Если в файле есть текст, а не скан, его можно выделять.") : null),
    [btn("Готово", closeDialog)]);
}
function moreDialog() {
  const fsOk = !!(document.fullscreenEnabled && RD.el.requestFullscreen);
  const it = libData().items[RD.item.id];
  openDialog("Ещё", h("div", { class: "list tight" },
    h("button", { type: "button", class: "item compact toc-link", onclick: () => { closeDialog(); ttsStart(); } }, icon("sound"), "Читать вслух"),
    h("button", { type: "button", class: "item compact toc-link", onclick: () => { closeDialog(); noteDialog(null); } }, icon("note"), "Заметка к этому месту"),
    h("button", { type: "button", class: "item compact toc-link", onclick: () => readerConspectDialog() }, icon("diary"), "Конспект книги"),
    aiReady() && h("button", { type: "button", class: "item compact toc-link", onclick: () => readerAssistant() }, icon("spark"), "Спросить ассистента"),
    fsOk && h("button", { type: "button", class: "item compact toc-link", onclick: () => { closeDialog(); (document.fullscreenElement ? document.exitFullscreen() : RD.el.requestFullscreen()).catch(() => toast("Полноэкранный режим недоступен", false)); } }, icon("expand"), document.fullscreenElement ? "Выйти из полноэкранного режима" : "Во весь экран"),
    h("button", { type: "button", class: "item compact toc-link", onclick: () => { RD.el.classList.add("chrome-off"); closeDialog(); } }, icon("motion"), "Скрыть панели (вернуть: коснись центра страницы)"),
    !it.local && !it.downloaded && h("button", { type: "button", class: "item compact toc-link", onclick: () => { closeDialog(); downloadForOffline(it); } }, icon("download"), "Скачать для чтения без интернета"),
    h("button", { type: "button", class: "item compact toc-link", onclick: () => { closeDialog(); markFinished(); } }, icon("check"), "Отметить прочитанной")),
    [btn("Закрыть", closeDialog, { kind: "quiet" })]);
}

/* ================================================================ dictionary & translation */
const scriptLang = (s) => (/[а-яё]/i.test(s) ? "ru" : /[ўқғҳ]/i.test(s) ? "uz" : "en");
async function lookupDialog(text, mode) {
  clearSelection();
  const word = text.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "").slice(0, 80);
  if (!word) return;
  const lang = (RD.book && RD.book.lang) || RD.item.lang || scriptLang(word);
  const out = h("div", { class: "stack" }, h("p", { class: "muted" }, "Ищу…"));
  const wiki = `https://${LC.WIKISOURCE_LANGS.has(lang) ? lang : "en"}.wiktionary.org/wiki/${encodeURIComponent(word.toLowerCase())}`;
  openDialog(word, out, [h("a", { class: "btn quiet", href: wiki, target: "_blank", rel: "noopener noreferrer" }, icon("external"), "Викисловарь"), btn("Закрыть", closeDialog)]);
  try {
    if (mode === "translate" || word.split(/\s+/).length > 3) {
      const target = lang === "ru" ? "en" : "ru";
      const res = await libFetch(`https://api.mymemory.translated.net/get?q=${encodeURIComponent(word.slice(0, 200))}&langpair=${lang}|${target}`, { cacheHours: 720 });
      const tr = LC.plainText(res?.responseData?.translatedText || "", 500);
      if (!tr || /INVALID|LIMIT/i.test(tr)) throw new LibError("Сервис перевода сейчас не ответил");
      out.replaceChildren(h("p", { class: "quote-big" }, tr), h("p", { class: "muted small", style: { margin: 0 } }, `Перевод ${lang.toUpperCase()} → ${target.toUpperCase()} от бесплатного сервиса MyMemory. Ему отправляется только выделенное слово.`));
      return;
    }
    const data = await libFetch(`https://en.wiktionary.org/api/rest_v1/page/definition/${encodeURIComponent(word.toLowerCase())}`, { cacheHours: 720 });
    const entries = (data && (data[lang] || data.en || Object.values(data)[0])) || [];
    const items = [];
    for (const e of entries.slice(0, 3)) for (const def of (e.definitions || []).slice(0, 3)) { const t = LC.plainText(def.definition, 300); if (t) items.push(h("li", null, h("i", { class: "muted" }, e.partOfSpeech || ""), " ", t)); }
    if (!items.length) throw new LibError("В словаре нет этого слова");
    out.replaceChildren(h("ol", { class: "defs" }, items), h("p", { class: "muted small", style: { margin: 0 } }, "Определения из Wiktionary (на английском). Подробнее на твоём языке — в Викисловаре."),
      btn("Перевести", () => lookupDialog(word, "translate"), { kind: "outline" }));
  } catch (e) {
    setKids(out, h("p", { class: "muted" }, e.message || "Не удалось найти"), mode !== "translate" ? btn("Перевести", () => lookupDialog(word, "translate"), { kind: "outline" }) : null);
  }
}

/* ================================================================ reading aloud */
const TTS = { on: false, paused: false, rate: 1, at: null };
function ttsVoice(lang) {
  const voices = speechSynthesis.getVoices();
  return voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(lang) && v.localService) || voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(lang)) || null;
}
function speakText(text, onend) {
  if (!("speechSynthesis" in window)) { toast("Этот браузер не умеет читать вслух", false); return; }
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.slice(0, 4000));
  const lang = (RD && ((RD.book && RD.book.lang) || RD.item.lang)) || scriptLang(text);
  u.lang = lang; u.rate = TTS.rate;
  const v = ttsVoice(lang);
  if (v) u.voice = v;
  if (onend) { u.onend = onend; u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") ttsStop(); }; }
  speechSynthesis.speak(u);
}
function ttsStart() {
  if (!("speechSynthesis" in window)) return toast("Этот браузер не умеет читать вслух", false);
  TTS.on = true; TTS.paused = false;
  TTS.at = RD.kind === "pdf" ? { page: RD.pageNo } : { chapter: RD.chapter, block: RD.block };
  drawTts();
  ttsNext();
}
async function ttsNext() {
  if (!TTS.on || !RD) return;
  RD.timer.touch();
  if (RD.kind === "pdf") {
    if (TTS.at.page > RD.pdf.numPages) return ttsStop();
    pdfGo(TTS.at.page);
    const text = await pdfPageText(TTS.at.page);
    TTS.at.page++;
    return text.trim() ? speakText(text, ttsNext) : ttsNext();
  }
  const { chapter, block } = TTS.at;
  const ch = RD.book.chapters[chapter];
  if (!ch) return ttsStop();
  if (block >= ch.blocks.length) { TTS.at = { chapter: chapter + 1, block: 0 }; if (RD.book.chapters[chapter + 1]) showChapter(chapter + 1); return ttsNext(); }
  if (chapter !== RD.chapter) showChapter(chapter, block);
  RD.article.querySelectorAll(".r-speaking").forEach((e) => e.classList.remove("r-speaking"));
  const el = blockEl(block);
  if (el) { el.classList.add("r-speaking"); goBlock(block); }
  TTS.at = { chapter, block: block + 1 };
  const b = ch.blocks[block];
  const text = b.t === "img" ? "" : LF.plain(b.h);
  if (!text.trim()) return ttsNext();
  speakText(text, ttsNext);
}
function ttsStop() {
  TTS.on = false;
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  RD?.article?.querySelectorAll(".r-speaking").forEach((e) => e.classList.remove("r-speaking"));
  if (RD) drawTts();
}
function drawTts() {
  RD.tts.hidden = !TTS.on;
  if (!TTS.on) return RD.tts.replaceChildren();
  RD.tts.replaceChildren(
    iconBtn(TTS.paused ? "play" : "pause", TTS.paused ? "Продолжить" : "Пауза", () => { if (TTS.paused) speechSynthesis.resume(); else speechSynthesis.pause(); TTS.paused = !TTS.paused; drawTts(); }),
    iconBtn("stop", "Остановить", ttsStop),
    h("button", { type: "button", class: "pill-btn", "aria-label": "Скорость чтения", onclick: () => { const r = [0.8, 1, 1.25, 1.5]; TTS.rate = r[(r.indexOf(TTS.rate) + 1) % r.length]; drawTts(); } }, `${TTS.rate}×`));
}

/* ================================================================ PDF */
let pdfjsLib = null;
async function loadPdf(bytes) {
  if (!pdfjsLib) {
    try { pdfjsLib = await import(new URL("vendor/pdfjs/pdf.min.mjs", document.baseURI).href); }
    catch (_) { throw new LibError("Модуль PDF не загрузился. Нужен интернет при первом открытии PDF."); }
    pdfjsLib.GlobalWorkerOptions.workerSrc = new URL("vendor/pdfjs/pdf.worker.min.mjs", document.baseURI).href;
  }
  try { return await pdfjsLib.getDocument({ data: bytes, isEvalSupported: false, enableXfa: false, useSystemFonts: true }).promise; }
  catch (e) { throw new LF.BookError(e && e.name === "PasswordException" ? "PDF защищён паролем" : "PDF повреждён или не поддерживается"); }
}
async function startPdf(item, bytes, at) {
  const pdf = await loadPdf(bytes);
  const parts = buildShell(item, "pdf");
  mountReader(item, "pdf", parts);
  RD.pdf = pdf;
  RD.counts = new Array(pdf.numPages).fill(1);
  RD.textCache = {};
  RD.canvases = new Map();
  const start = (at && (at.page || (at.chapter != null ? at.chapter + 1 : 0))) || (item.position && item.position.page) || 1;
  RD.pageNo = Math.max(1, Math.min(start, pdf.numPages));
  RD.outline = [];
  parts.viewport.addEventListener("click", onBookClick);
  setupSelection();
  pdf.getOutline().then(async (outline) => {
    const flat = [];
    const walk = async (nodes, level) => { for (const n of nodes || []) {
      if (flat.length > 300) return;
      let page = null;
      try { const dest = typeof n.dest === "string" ? await pdf.getDestination(n.dest) : n.dest; if (dest) page = (await pdf.getPageIndex(dest[0])) + 1; } catch (_) { page = null; }
      if (page) flat.push({ title: String(n.title || "").slice(0, 160), page, level: Math.min(level, 3) });
      await walk(n.items, level + 1);
    } };
    await walk(outline, 0);
    if (RD) RD.outline = flat;
  }).catch(() => {});
  applyLook();
  pdfRelayout();
}
function pdfRelayout() {
  applyLook();
  const vp = RD.viewport;
  vp.replaceChildren();
  RD.canvases.clear();
  if (RD.io) RD.io.disconnect();
  if (rprefs().mode === "scroll") {
    RD.io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) pdfRender(Number(e.target.dataset.p), e.target); }), { root: vp, rootMargin: "800px 0px" });
    for (let i = 1; i <= RD.pdf.numPages; i++) { const slot = h("div", { class: "pdf-slot", "data-p": i }); vp.append(slot); RD.io.observe(slot); }
    RD.pdf.getPage(1).then((pg) => { if (!RD) return; const v = pg.getViewport({ scale: 1 }); vp.style.setProperty("--pdf-ratio", `${v.width} / ${v.height}`); pdfGo(RD.pageNo); });
    const onScroll = () => {
      const top = vp.getBoundingClientRect().top;
      const slot = Array.from(vp.children).find((s) => s.getBoundingClientRect().bottom > top + 40);
      if (slot && Number(slot.dataset.p) !== RD.pageNo) { RD.pageNo = Number(slot.dataset.p); updatePos(); scheduleSave(); }
    };
    vp.onscroll = onScroll;
  } else {
    vp.onscroll = null;
    const slot = h("div", { class: "pdf-slot single", "data-p": RD.pageNo });
    vp.append(slot);
    pdfRender(RD.pageNo, slot);
  }
  updatePos();
}
async function pdfRender(n, slot) {
  if (!RD || slot.dataset.done === String(rprefs().size)) return;
  slot.dataset.done = String(rprefs().size);
  const page = await RD.pdf.getPage(n);
  if (!RD) return;
  const base = page.getViewport({ scale: 1 });
  const vp = RD.viewport, zoom = rprefs().size / 18;
  const fit = rprefs().mode === "scroll" ? (vp.clientWidth - 24) / base.width : Math.min((vp.clientWidth - 24) / base.width, (vp.clientHeight - 16) / base.height);
  const css = fit * zoom, dpr = Math.min(window.devicePixelRatio || 1, 2);
  let scale = css * dpr;
  if (base.width * base.height * scale * scale > 16e6) scale = Math.sqrt(16e6 / (base.width * base.height));
  const view = page.getViewport({ scale });
  const canvas = h("canvas", { width: Math.floor(view.width), height: Math.floor(view.height), "aria-label": `Страница ${n}` });
  canvas.style.width = `${Math.floor(base.width * css)}px`;
  slot.replaceChildren(canvas);
  slot.style.aspectRatio = `${base.width} / ${base.height}`;
  slot.style.width = canvas.style.width;
  await page.render({ canvasContext: canvas.getContext("2d"), viewport: view }).promise.catch(() => {});
  if (!RD || !canvas.isConnected) return;
  await pdfTextLayer(page, n, slot, Math.floor(base.width * css) / base.width);
  if (!RD) return;
  // Keep memory in check on phones: drop canvases far from the current page.
  RD.canvases.set(n, slot);
  for (const [k, s] of RD.canvases) if (Math.abs(k - RD.pageNo) > 6) { s.replaceChildren(); delete s.dataset.done; RD.canvases.delete(k); }
}
/** Invisible text over the picture of the page, so that it can be selected and highlighted. */
async function pdfTextLayer(page, n, slot, scale) {
  const layer = h("div", { class: "textLayer", "data-b": 0 });
  slot.style.setProperty("--scale-factor", String(scale));
  try {
    const content = await page.getTextContent();
    if (!content.items.length) return; // a scan: there is nothing to select
    await new pdfjsLib.TextLayer({ textContentSource: content, container: layer, viewport: page.getViewport({ scale }) }).render();
  } catch (_) { return; }
  if (!RD || Number(slot.dataset.p) !== n || !slot.isConnected) return;
  slot.querySelector(".textLayer")?.remove();
  slot.append(layer);
  applyMarks(n - 1, slot);
}
function pdfGo(n) {
  if (!RD) return;
  RD.pageNo = Math.max(1, Math.min(n, RD.pdf.numPages));
  if (rprefs().mode === "scroll") RD.viewport.querySelector(`[data-p="${RD.pageNo}"]`)?.scrollIntoView({ block: "start" });
  else { const slot = RD.viewport.firstElementChild; slot.dataset.p = RD.pageNo; delete slot.dataset.done; pdfRender(RD.pageNo, slot); }
  updatePos();
  scheduleSave();
}
function pdfTurn(dir) {
  if (rprefs().mode === "scroll") { RD.viewport.scrollBy({ top: dir * RD.viewport.clientHeight * 0.9 }); return; }
  if (RD.pageNo + dir > RD.pdf.numPages) return markFinished(true);
  pdfGo(RD.pageNo + dir);
}
async function pdfPageText(n) {
  if (RD.textCache[n] != null) return RD.textCache[n];
  try { const tc = await (await RD.pdf.getPage(n)).getTextContent(); RD.textCache[n] = tc.items.map((i) => i.str + (i.hasEOL ? "\n" : "")).join(" ").replace(/\s+/g, " "); }
  catch (_) { RD.textCache[n] = ""; }
  return RD.textCache[n];
}
async function pdfSearch(term) {
  const out = [];
  for (let n = 1; n <= RD.pdf.numPages && out.length < 200; n++) {
    const text = await pdfPageText(n);
    let at = text.toLowerCase().indexOf(term);
    while (at >= 0 && out.length < 200) { out.push({ chapter: n - 1, block: 0, where: `Стр. ${n}`, ...snippet(text, at, term.length) }); at = text.toLowerCase().indexOf(term, at + term.length); if (out.filter((o) => o.chapter === n - 1).length >= 3) break; }
  }
  if (!out.length && RD.pdf.numPages && !(await pdfPageText(1)).trim()) return [{ chapter: 0, block: 0, where: "", before: "В этом PDF нет текстового слоя (скан), поиск по нему невозможен", hit: "", after: "" }];
  return out;
}
