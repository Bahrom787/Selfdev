/* SelfDev library (web): conspects and the search over everything the reader keeps:
 * own books, conspects, highlights, notes and the full text of the books stored on this device.
 * Data rules live in library-core.js; uses the helpers of app.js and library.js. */
"use strict";

/* ================================================================ conspects */
const cState = { open: null }; // id of the conspect on screen, "" for a new one
const conspectById = (id) => libData().conspects.find((c) => c.id === id);
const firstLine = (text) => String(text).split("\n").map((l) => l.replace(/^[#>\s*-]+/, "").trim()).filter(Boolean).slice(0, 3).join(" · ").slice(0, 180);
const dayOf = (iso) => (/^\d{4}-\d{2}-\d{2}/.test(iso || "") ? prettyDate(iso.slice(0, 10)) : "");

function openConspect(id, book = "") {
  closeDialog();
  Object.assign(cState, { open: id, book });
  libState.tab = "conspects";
  if (current === "books") rerender(); else go("books");
  window.scrollTo(0, 0);
}
function libConspects() {
  if (cState.open !== null) {
    if (cState.open === "" || conspectById(cState.open)) return conspectEditor(cState.open, cState.book || "");
    cState.open = null;
  }
  const d = load(), l = LC.lib(d), list = LC.conspectsOf(d);
  const marked = Object.values(l.items).filter((i) => LC.bookMarks(i).length);
  const notes = notesList(d);
  return h("div", { class: "stack" },
    h("div", { class: "row" }, btn("Новый конспект", () => openConspect(""), { icon: "plus" }),
      marked.length ? btn("Собрать из выделений", () => collectDialog(marked), { kind: "outline", icon: "note" }) : null),
    list.length ? h("div", { class: "list" }, list.map((c) => h("button", { type: "button", class: "item conspect-row", onclick: () => openConspect(c.id) },
      h("span", { class: "grow stack tight" }, h("b", { class: "title" }, c.title), h("span", { class: "muted small conspect-line" }, firstLine(c.text) || "Пока пусто"),
        h("span", { class: "muted small" }, [l.items[c.book]?.title !== c.title && l.items[c.book]?.title, dayOf(c.updated)].filter(Boolean).join(" · "))), icon("right"))))
      : empty("note", "Конспект — это твои выводы о книге или теме. Напиши его с нуля или собери из выделений и заметок."),
    h("h2", { class: "section" }, "Выделения и заметки"), notes);
}
function collectDialog(items) {
  openDialog("Из какой книги собрать?", h("div", { class: "list tight toc-list" }, items.map((it) => {
    const n = LC.bookMarks(it).length, have = LC.conspectsOf(load(), it.id)[0], fresh = LC.freshMarks(it, have).length;
    return h("button", { type: "button", class: "item compact toc-link", onclick: () => { let c; update((d) => { c = LC.collectMarks(d, it.id, have?.id || ""); }); openConspect((c || have).id); } },
      h("span", { class: "grow stack tight" }, h("b", null, it.title), h("span", { class: "muted small" }, have ? (fresh ? `В конспект добавятся новые: ${fresh}` : "Всё уже в конспекте") : `Выделений и заметок: ${n}`)));
  })), [btn("Закрыть", closeDialog, { kind: "quiet" })]);
}
function conspectEditor(id, book) {
  const c = id ? conspectById(id) : { title: "", text: "", book };
  const item = libData().items[c.book];
  const title = input({ value: c.title, placeholder: "Название", maxlength: 200, "aria-label": "Название конспекта" });
  const text = h("textarea", { class: "input conspect-text", placeholder: "Главные мысли, вопросы, выводы…", "aria-label": "Текст конспекта", maxlength: LC.CONSPECT_LIMIT, spellcheck: "true" }, c.text);
  const status = h("span", { class: "muted small", role: "status" }, id ? `Изменён ${dayOf(c.updated)}` : "Сохранится сам, как только начнёшь писать");
  let timer = null, dirty = false;
  const saveNow = () => {
    clearTimeout(timer);
    if (!dirty) return true;
    if (!id && !title.value.trim() && !text.value.trim()) return true;
    try {
      update((d) => { const kept = LC.saveConspect(d, { id, book: c.book, title: title.value, text: text.value }); id = kept.id; });
      if (cState.open !== null) cState.open = id; dirty = false; status.textContent = "Сохранено"; status.classList.remove("bad-text");
      return true;
    } catch (e) { status.textContent = e.message; status.classList.add("bad-text"); return false; }
  };
  const onEdit = () => { dirty = true; status.textContent = "Сохраняю…"; clearTimeout(timer); timer = setTimeout(saveNow, 700); };
  title.addEventListener("input", onEdit); text.addEventListener("input", onEdit);
  const onHide = () => { if (document.hidden) saveNow(); };
  document.addEventListener("visibilitychange", onHide); window.addEventListener("pagehide", saveNow);
  // Leaving the screen saves what the timer has not saved yet.
  cleanup.push(() => { document.removeEventListener("visibilitychange", onHide); window.removeEventListener("pagehide", saveNow); if (!saveNow()) toast("Последние правки конспекта не сохранились: не хватает места в браузере", false); });
  const back = () => { if (saveNow()) { cState.open = null; rerender(); } };
  const fresh = item && id ? LC.freshMarks(item, conspectById(id)).length : 0;
  const download = () => {
    const url = URL.createObjectURL(new Blob([text.value], { type: "text/markdown;charset=utf-8" }));
    h("a", { href: url, download: `${(title.value.trim() || "Конспект").replace(/[\\/:*?"<>|\n]+/g, " ").slice(0, 80)}.md` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  };
  return h("div", { class: "stack conspect" },
    h("div", { class: "row between" }, btn("Все конспекты", back, { kind: "quiet", icon: "left" }), status),
    title,
    item ? h("div", { class: "row" }, h("span", { class: "muted small grow" }, `К книге «${item.title}»`), btn("Открыть книгу", () => { if (saveNow()) openReader(item); }, { kind: "quiet", icon: "book" })) : null,
    fresh ? h("div", { class: "note" }, icon("info"), h("span", { class: "grow" }, `Новых выделений и заметок: ${fresh}. Они встанут в конец, твой текст не изменится.`),
      btn("Добавить", () => { if (saveNow()) { update((d) => LC.collectMarks(d, c.book, id)); rerender(); } }, { kind: "outline", icon: "plus" })) : null,
    text,
    h("div", { class: "row conspect-actions" }, btn("Скачать .md", download, { kind: "outline", icon: "download" }),
      btn("Копировать", () => navigator.clipboard?.writeText(text.value).then(() => toast("Скопировано")).catch(() => toast("Браузер не дал скопировать", false)), { kind: "quiet", icon: "copy" }),
      aiReady() ? btn("Ассистент", () => {
        if (!saveNow()) return;
        const list = [{ key: "conspect", label: "Конспект", title: title.value.trim(), text: text.value }];
        assistantDialog({ materials: list, tasks: ["gaps", "summary", "questions"], keep: (d, label, answer) => { const kept = LC.keepAnswer(d, { id, book: c.book, label, text: answer }); id = cState.open = kept.id; text.value = kept.text; } });
      }, { kind: "quiet", icon: "spark" }) : null,
      h("span", { class: "grow" }),
      btn("Удалить", () => {
        if (!confirm(`Удалить конспект «${title.value.trim() || "Без названия"}»?`)) return;
        clearTimeout(timer); dirty = false;
        if (id) update((d) => LC.deleteConspect(d, id));
        cState.open = null; rerender(); toast("Конспект удалён");
      }, { kind: "quiet danger", icon: "trash" })));
}
/** The conspect of the book that is open in the reader. */
function readerConspectDialog() {
  const bookId = RD.item.id, names = RD.kind === "text" ? RD.book.chapters.map((c) => c.title) : [];
  const have = LC.conspectsOf(load(), bookId)[0], fresh = LC.freshMarks(libData().items[bookId], have).length;
  const text = h("textarea", { class: "input conspect-text in-dialog", placeholder: "Главные мысли, вопросы, выводы…", "aria-label": "Текст конспекта", maxlength: LC.CONSPECT_LIMIT }, have?.text || "");
  const keep = (d) => ((text.value.trim() || have) ? LC.saveConspect(d, { id: have?.id || "", book: bookId, title: have?.title || "", text: text.value }) : null);
  openDialog("Конспект книги", h("div", { class: "stack" }, text,
    fresh ? btn(`Добавить выделения и заметки: ${fresh}`, () => { update((d) => { const c = keep(d); LC.collectMarks(d, bookId, c?.id || "", names); }); readerConspectDialog(); }, { kind: "outline", icon: "plus" }) : null),
  [btn("Закрыть", () => { if (text.value !== (have?.text || "") && !confirm("Закрыть без сохранения?")) return; closeDialog(); }, { kind: "quiet" }),
    btn("Сохранить", () => { update(keep); closeDialog(); toast("Конспект сохранён"); }, { icon: "check" })]);
}

/* ================================================================ search */
const sState = { query: "", run: 0 };
/** The text of a stored book by chapters, for search. It is read from the file once and kept with the catalog cache. */
async function bookTexts(id) {
  const file = await LibDB.get("files", id);
  if (!file || !file.bytes) return null;
  const key = `text:${id}`, kept = await LibDB.get("cache", key).catch(() => null);
  if (kept?.body?.saved === file.saved) return kept.body.chapters;
  const bytes = new Uint8Array(file.bytes);
  let chapters;
  if (file.format === "pdf") {
    const pdf = await loadPdf(bytes.slice());
    chapters = [];
    try {
      for (let n = 1; n <= pdf.numPages; n++) chapters.push([(await (await pdf.getPage(n)).getTextContent()).items.map((i) => i.str + (i.hasEOL ? " " : "")).join("").replace(/\s+/g, " ")]);
    } finally { pdf.destroy(); }
  } else {
    const book = LF.parseBook(bytes, `book.${file.format}`, file.format === "html" ? "html" : "");
    for (const u of book.urls || []) URL.revokeObjectURL(u);
    chapters = book.chapters.map((c) => c.blocks.map((b) => (b.t === "img" ? "" : LF.plain(b.h))));
  }
  LibDB.put("cache", key, { t: Date.now(), body: { saved: file.saved, chapters } }).catch(() => {});
  return chapters;
}
function libSearch() {
  const q = input({ type: "search", value: sState.query, placeholder: "Слово, мысль, автор", "aria-label": "Поиск по моей библиотеке", enterkeyhint: "search" });
  const own = h("div", { class: "stack" }), texts = h("div", { class: "stack", "aria-live": "polite" });
  const line = (s) => h("span", null, s.before, s.hit ? h("b", { class: "found" }, s.hit) : null, s.after);
  const row = (main, sub, fn) => h("button", { type: "button", class: "item compact toc-link", onclick: fn }, h("span", { class: "grow stack tight" }, main, h("span", { class: "muted small" }, sub)));
  const group = (title, rows) => (rows.length ? h("section", { class: "stack tight" }, h("h2", { class: "section" }, title), h("div", { class: "list tight" }, rows)) : null);
  const run = async () => {
    const query = sState.query, mine = ++sState.run;
    texts.replaceChildren();
    if (query.length < 2) { own.replaceChildren(h("p", { class: "muted" }, "Ищу сразу везде: в названиях и авторах твоих книг, в конспектах, выделениях, заметках и в тексте книг, которые сохранены на этом устройстве.")); return; }
    const d = load(), found = LC.searchLibrary(d, query), items = LC.lib(d).items;
    setKids(own,
      group("Книги", found.books.slice(0, 30).map((b) => row(line(LC.snippet(b.title, query)), (b.authors || []).join(", ") || "Автор не указан", () => openBookDetail(b)))),
      group("Конспекты", found.conspects.slice(0, 30).map((c) => row(line(LC.snippet(c.text, query)), c.title, () => openConspect(c.id)))),
      group("Выделения и заметки", found.marks.slice(0, 50).map(({ item, mark }) => row(line(LC.snippet(LC.searchText([[mark.text]], query).count ? mark.text : `${mark.text} — ${mark.note || ""}`, query)), item.title, () => openReader(item, { chapter: mark.chapter, block: mark.block })))));
    let ids = [];
    try { ids = (await LibDB.keys("files")).filter((id) => items[id]); } catch (_) { /* no storage for files */ }
    let total = 0, unread = 0, n = 0;
    const note = h("p", { class: "muted small", style: { margin: 0 } });
    if (ids.length) texts.append(h("h2", { class: "section" }, "В тексте книг"), note);
    for (const id of ids) {
      if (mine !== sState.run || !texts.isConnected) return;
      note.textContent = `Читаю книгу ${++n} из ${ids.length}: ${items[id].title}`;
      let chapters = null;
      try { chapters = await bookTexts(id); } catch (_) { unread++; }
      if (mine !== sState.run) return;
      const r = chapters && LC.searchText(chapters, query);
      if (!r || !r.count) continue;
      total += r.count;
      const pdf = "page" in (items[id].position || {});
      texts.append(h("div", { class: "stack tight" }, h("b", null, items[id].title, h("span", { class: "muted small" }, ` · ${r.count}`)),
        h("div", { class: "list tight" }, r.hits.map((x) => row(line(x), pdf ? `Страница ${x.chapter + 1}` : `Глава ${x.chapter + 1}`, () => openReader(items[id], { chapter: x.chapter, block: x.block }))))));
    }
    note.textContent = (total ? `Найдено мест: ${total}` : ids.length ? "В тексте сохранённых книг совпадений нет" : "") + (unread ? `. Не удалось прочитать книг: ${unread}` : "");
    if (!own.children.length && !total) own.replaceChildren(empty("search", ids.length ? "Ничего не нашлось" : "Ничего не нашлось. Текст книг ищется только в тех, что сохранены на устройстве."));
  };
  let timer = null;
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { sState.query = q.value.trim(); run(); }, 350); });
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(timer); sState.query = q.value.trim(); run(); } });
  cleanup.push(() => { clearTimeout(timer); sState.run++; });
  setTimeout(run);
  return h("div", { class: "stack" }, h("div", { class: "search-box" }, icon("search"), q), own, texts);
}
