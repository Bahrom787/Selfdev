/* SelfDev library (web): catalog of open libraries, personal shelves, reading goal,
 * recommendations and offline downloads. Data rules live in library-core.js and are
 * shared with the desktop app; book files and the catalog cache live in IndexedDB.
 * Uses the DOM helpers from app.js (h, icon, btn, card, toast, openDialog, update...). */
"use strict";

const LC = self.LibraryCore, LF = self.LibraryFormats;

/* ================================================================ IndexedDB */
// "files": book files (ArrayBuffer) and covers; "cache": catalog answers.
const LibDB = {
  db: null,
  open() {
    if (this.db) return Promise.resolve(this.db);
    if (!self.indexedDB) return Promise.reject(new Error("Браузер не даёт хранить файлы (нет IndexedDB)"));
    return new Promise((resolve, reject) => {
      const req = indexedDB.open("selfdev-library", 1);
      req.onupgradeneeded = () => { const db = req.result; for (const s of ["files", "cache"]) if (!db.objectStoreNames.contains(s)) db.createObjectStore(s); };
      req.onsuccess = () => { this.db = req.result; this.db.onversionchange = () => { this.db.close(); this.db = null; }; resolve(this.db); };
      req.onerror = () => reject(req.error || new Error("Хранилище файлов недоступно"));
      req.onblocked = () => reject(new Error("Закрой SelfDev в других вкладках и попробуй снова"));
    });
  },
  async run(store, mode, fn) {
    const db = await this.open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(store, mode), st = tx.objectStore(store);
      let out;
      const req = fn(st);
      if (req) req.onsuccess = () => { out = req.result; };
      tx.oncomplete = () => resolve(out);
      tx.onerror = () => reject(tx.error && tx.error.name === "QuotaExceededError" ? new Error("Не хватает места в хранилище браузера. Удали ненужные книги в разделе «Загрузки».") : tx.error);
      tx.onabort = () => reject(tx.error || new Error("Запись в хранилище прервана"));
    });
  },
  get(store, key) { return this.run(store, "readonly", (s) => s.get(key)); },
  put(store, key, value) { return this.run(store, "readwrite", (s) => s.put(value, key)); },
  del(store, key) { return this.run(store, "readwrite", (s) => s.delete(key)); },
  keys(store) { return this.run(store, "readonly", (s) => s.getAllKeys()); },
  clear(store) { return this.run(store, "readwrite", (s) => s.clear()); },
  async entries(store) {
    const db = await this.open();
    return new Promise((resolve, reject) => {
      const out = [], tx = db.transaction(store, "readonly");
      const req = tx.objectStore(store).openCursor();
      req.onsuccess = () => { const c = req.result; if (c) { out.push([c.key, c.value]); c.continue(); } };
      tx.oncomplete = () => resolve(out);
      tx.onerror = () => reject(tx.error);
    });
  },
};

/* ================================================================ network */
class LibError extends Error { constructor(message, kind = "") { super(message); this.kind = kind; } }
const HOST_GAP = { "gutendex.com": 700, "openlibrary.org": 700, "www.googleapis.com": 400, "standardebooks.org": 1000 };
const hostQueue = {}, hostPause = {};
const CACHE_HOURS = 24;

function hostOf(url) { try { return new URL(url).host; } catch (_) { return ""; } }
async function waitTurn(host) {
  const gap = HOST_GAP[host] ?? (/\.(wikisource|wikibooks)\.org$/.test(host) ? 900 : 500);
  const prev = hostQueue[host] || Promise.resolve();
  let release;
  const mine = new Promise((r) => (release = r));
  hostQueue[host] = prev.then(() => mine);
  await prev;
  setTimeout(release, gap);
}
/** GET with a 24-hour cache, a per-host rate limit, a timeout and plain-language errors.
 *  type: "json" | "text" | "bytes". Bytes are never put in the catalog cache. */
async function libFetch(url, options = {}) {
  // A book of many pages is worth waiting for: "patience" is how many times to wait when the source asks to slow down.
  for (let left = options.patience || 0, wait = 5000; ; left--, wait = Math.min(wait * 2, 40000)) {
    try { return await libFetchOnce(url, options); } catch (e) {
      if (e.kind !== "rate" || left <= 0) throw e;
      options.onWait?.();
      await new Promise((r) => setTimeout(r, wait));
      delete hostPause[hostOf(url)];
    }
  }
}
async function libFetchOnce(url, { type = "json", cacheHours = CACHE_HOURS, timeout = 25000, onProgress } = {}) {
  if (!/^https:\/\//.test(url)) throw new LibError("Небезопасный адрес источника");
  const host = hostOf(url);
  let cached = null;
  if (type !== "bytes" && cacheHours > 0) {
    try { cached = await LibDB.get("cache", url); } catch (_) { cached = null; }
    if (cached && Date.now() - cached.t < cacheHours * 3600e3) return cached.body;
  }
  if (hostPause[host] && hostPause[host] > Date.now()) {
    if (cached) return cached.body;
    throw new LibError("Источник временно ограничил запросы. Попробуй через минуту.", "rate");
  }
  if (!navigator.onLine) { if (cached) return cached.body; throw new LibError("Нет подключения к интернету", "offline"); }
  await waitTurn(host);
  const ctrl = new AbortController(), timer = setTimeout(() => ctrl.abort(), timeout);
  let res;
  try {
    res = await fetch(url, { signal: ctrl.signal, credentials: "omit", referrerPolicy: "no-referrer", redirect: "follow" });
  } catch (e) {
    clearTimeout(timer);
    if (cached) return cached.body;
    if (e.name === "AbortError") throw new LibError("Источник долго не отвечает. Попробуй ещё раз.", "timeout");
    throw new LibError(navigator.onLine ? "Источник не ответил или не разрешает загрузку прямо из браузера" : "Нет подключения к интернету", navigator.onLine ? "blocked" : "offline");
  }
  if (res.status === 429) { clearTimeout(timer); hostPause[host] = Date.now() + 60e3; if (cached) return cached.body; throw new LibError("Источник временно ограничил запросы. Попробуй через минуту.", "rate"); }
  if (!res.ok) { clearTimeout(timer); if (cached) return cached.body; throw new LibError(res.status === 404 ? "У источника нет этого файла" : `Источник ответил ошибкой ${res.status}`, "http"); }
  let body;
  try {
    if (type === "bytes") {
      const total = Number(res.headers.get("content-length")) || 0;
      if (total > LF.LIMITS.upload) throw new LibError("Файл книги больше 100 МБ");
      if (!res.body || !onProgress) body = new Uint8Array(await res.arrayBuffer());
      else {
        const reader = res.body.getReader(), parts = [];
        let got = 0;
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          parts.push(value); got += value.length;
          if (got > LF.LIMITS.upload) { reader.cancel(); throw new LibError("Файл книги больше 100 МБ"); }
          onProgress(got, total);
        }
        body = new Uint8Array(got);
        let at = 0;
        for (const p of parts) { body.set(p, at); at += p.length; }
      }
    } else body = type === "json" ? await res.json() : await res.text();
  } catch (e) {
    if (e instanceof LibError) throw e;
    throw new LibError(e.name === "AbortError" ? "Источник долго не отвечает. Попробуй ещё раз." : "Ответ источника не удалось прочитать", "parse");
  } finally { clearTimeout(timer); }
  if (type !== "bytes" && cacheHours > 0) LibDB.put("cache", url, { t: Date.now(), body }).catch(() => {});
  return body;
}
async function pruneCache() {
  try {
    const week = Date.now() - 7 * 86400e3;
    for (const [k, v] of await LibDB.entries("cache")) if (!v || v.t < week) await LibDB.del("cache", k);
  } catch (_) { /* nothing to clean */ }
}

/* ================================================================ catalog */
const libData = () => LC.lib(load());
const prefs = () => libData().prefs;

async function fetchStandardEbooks() {
  const text = await libFetch(LC.STANDARD_EBOOKS_FEED, { type: "text" });
  if (typeof text !== "string" || /<!ENTITY/i.test(text.slice(0, 5000))) return [];
  const doc = new DOMParser().parseFromString(text, "application/xml");
  if (doc.getElementsByTagName("parsererror").length) return [];
  return LC.normalizeStandardEbooks(doc);
}
// Standard Ebooks sends no CORS header on its feed, so a browser can't read it (the desktop app can).
const BROWSER_BLOCKED = new Set(["standardebooks"]);
const SOURCE_DEADLINE = 12000; // a slow source is reported, the others are shown without waiting for it
/** One page of results from every enabled source, merged without duplicates. */
async function searchCatalog({ query = "", category = "", languages = [], page = 1, sort = "", sources = LC.SOURCES }) {
  const jobs = [];
  const on = (s) => sources.includes(s) && !BROWSER_BLOCKED.has(s);
  if (on("gutenberg")) jobs.push(["gutenberg", libFetch(LC.gutendexUrl(query, page, category, languages, sort)).then((raw) => ({ items: LC.normalizeGutendex(raw), more: !!raw?.next }))]);
  const ol = LC.openlibraryUrl(query, page, category, languages, sort);
  if (on("openlibrary") && ol) jobs.push(["openlibrary", libFetch(ol).then((raw) => ({ items: LC.normalizeOpenlibrary(raw, languages), more: LC.openlibraryMore(raw, page) }))]);
  const gb = LC.googleUrl(query, page, category, languages, sort);
  if (on("google") && gb) jobs.push(["google", libFetch(gb).then((raw) => { const items = LC.normalizeGoogle(raw); return { items, more: LC.googleMore(raw, page, items.length) }; })]);
  const wikiWords = category && LC.CAT[category] ? LC.CAT[category].wikisource : null;
  for (const site of Object.keys(LC.WIKI).filter(on)) {
    for (const lang of (languages.length ? languages : ["ru", "en"]).filter((l) => LC.WIKI[site].langs.has(l)).slice(0, 2)) {
      const q = query || (wikiWords && (wikiWords[lang] || wikiWords.en));
      if (q) jobs.push([site, libFetch(LC.wikiSearchUrl(site, lang, q, page)).then((raw) => ({ items: LC.normalizeWiki(site, raw, lang), more: !!raw?.continue }))]);
    }
  }
  if (on("standardebooks") && page === 1 && (!languages.length || languages.includes("en"))) {
    jobs.push(["standardebooks", fetchStandardEbooks().then((items) => ({ items: items.filter((r) => LC.matches(r, query) && (!category || r.categories.includes(category))), more: false }))]);
  }
  // Gutendex answers its plain list fast, but a search or topic filter often takes 15+ seconds or fails;
  // the request keeps going in the background and fills the cache for the next try.
  const slow = (src) => src === "gutenberg" && (query || category);
  const settled = await Promise.allSettled(jobs.map(([src, job]) => withDeadline(job, slow(src) ? 7000 : SOURCE_DEADLINE)));
  const lists = [], errors = [];
  let more = false;
  settled.forEach((s, i) => {
    if (s.status === "fulfilled") { lists.push(s.value.items); more = more || s.value.more; }
    else errors.push(`${LC.SOURCE_LABELS[jobs[i][0]]}: ${s.reason?.message || "не ответил"}`);
  });
  // The built-in shelf needs no network, so a search shows something even while the sources are silent.
  const starter = page === 1 ? LC.starterShelf().filter((r) => sources.includes(r.source) && LC.matches(r, query) && (!category || r.categories.includes(category))) : [];
  let items = LC.merge([...starter, ...LC.interleave(lists)]).filter(LC.isOpen);
  if (languages.length) items = items.filter((r) => !r.lang || languages.includes(r.lang));
  const age = prefs().age;
  items = items.filter((r) => LC.ageOk(r, age));
  if (sort === "popular") items.sort((a, b) => (b.popularity || 0) - (a.popularity || 0));
  return { items, more, errors, failedAll: jobs.length > 0 && errors.length === jobs.length };
}

/* ================================================================ files */
const MAX_AUTO = 5; // recently opened books kept for offline reading without a download
async function storeFile(id, bytes, format, { auto = false, cover = null } = {}) {
  const rec = { bytes: bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength), format, size: bytes.byteLength, saved: Date.now(), auto, cover };
  await LibDB.put("files", id, rec);
  if (auto) {
    const autos = (await LibDB.entries("files")).filter(([, v]) => v && v.auto).sort((a, b) => b[1].saved - a[1].saved);
    for (const [k] of autos.slice(MAX_AUTO)) await LibDB.del("files", k);
  } else {
    update((d) => { const it = LC.lib(d).items[id]; if (it) it.downloaded = { format, size: bytes.byteLength, at: localIso(new Date()) }; });
  }
}
async function removeFile(id) {
  await LibDB.del("files", id);
  update((d) => { const it = LC.lib(d).items[id]; if (it) it.downloaded = null; });
}
/** Library items whose file disappeared (browser cleared storage) lose their "downloaded" mark. */
async function reconcileDownloads() {
  try {
    const keys = new Set(await LibDB.keys("files"));
    const stale = Object.values(libData().items).filter((it) => it.downloaded && !keys.has(it.id));
    if (stale.length) update((d) => { for (const it of stale) { const x = LC.lib(d).items[it.id]; if (x) x.downloaded = null; } });
  } catch (_) { /* storage unavailable */ }
}

/** Fetches a readable file for a record: tries each format the source offers. Returns {bytes, format, html?}. */
// Hosts checked to send book files without a CORS header: a page on another site (SelfDev on
// GitHub Pages) can link to these files but can't read them. The user downloads such a file and adds it.
const FILE_NO_CORS = /(^|\.)(gutenberg\.org|archive\.org|standardebooks\.org|google\.com|googleapis\.com|googleusercontent\.com)$/;
const fileBlocked = (url) => { try { return FILE_NO_CORS.test(new URL(url).hostname); } catch (_) { return true; } };
/** Opens inside SelfDev with one press; the other open books take one more step at the source. */
const opensHere = (rec) => LC.isWiki(rec) || !!rec.local || Object.values(rec.formats || {}).some((url) => url && !fileBlocked(url));
async function downloadBook(rec, onProgress) {
  const order = LC.isWiki(rec) ? ["html", "epub"] : ["epub", "fb2", "txt", "html", "pdf"];
  const errors = [];
  for (const fmt of order) {
    const url = rec.formats && rec.formats[fmt];
    if (!url) continue;
    if (!LC.isWiki(rec) && fileBlocked(url)) { errors.push(new LibError("Сайт источника не разрешает браузеру скачивать файл для другого сайта", "blocked")); continue; }
    try {
      if (LC.isWiki(rec) && fmt === "html") return { format: "html", bytes: new TextEncoder().encode(await wikiHtml(rec, onProgress)) };
      const bytes = await libFetch(url, { type: "bytes", onProgress });
      if (fmt === "html" || fmt === "txt") { const kind = LF.sniff(bytes, "x." + fmt); if (kind !== "html" && kind !== "txt") throw new LibError("Источник прислал не текст книги"); }
      return { format: fmt, bytes };
    } catch (e) { errors.push(e); }
  }
  const blocked = errors.find((e) => e.kind === "blocked");
  throw errors.find((e) => e.kind === "offline") || blocked || errors[0] || new LibError("У этой книги нет файла, который можно открыть");
}
const WIKI_PAGES = 400; // a very long book stops here and says so
/** Sub-pages of a wiki page in the order the page lists them. */
function wikiChapters(html, base) {
  const doc = new DOMParser().parseFromString(html, "text/html"), out = [];
  for (const a of doc.querySelectorAll("a[href]")) {
    if (a.classList.contains("new")) continue; // the chapter is not written yet
    const m = a.getAttribute("href").match(/^(?:\/wiki\/|\.\/)([^?#]+)/);
    if (!m) continue;
    let title;
    try { title = decodeURIComponent(m[1]).replace(/_/g, " "); } catch (_) { continue; }
    if (title.startsWith(base + "/") && title.length > base.length + 1 && !out.includes(title)) out.push(title);
  }
  return out;
}
/** A Wikisource or Wikibooks work: the page itself, or its chapters when the page is a table of contents. */
async function wikiHtml(rec, onProgress) {
  const [site, lang, ...rest] = rec.id.split(":");
  const get = async (title) => {
    const page = await libFetch(LC.wikiParseUrl(site, lang, title), { timeout: 30000, patience: 4, onWait: () => onProgress?.(0, 0, true) });
    if (!page?.parse) throw new LibError("Источник не нашёл эту страницу", "http");
    const html = page.parse.text || "", text = html.replace(/<style[\s\S]*?<\/style>|<[^>]*>/g, "").replace(/\s+/g, " ").trim();
    return { title: page.parse.title || title, html, text, length: text.length };
  };
  const top = await get(rest.join(":"));
  const head = `<h1>${LF.esc(rec.title)}</h1>`;
  const queue = wikiChapters(top.html, top.title);
  if (!queue.length) return head + top.html;
  const parts = [head], known = new Set(queue);
  // The page above the chapters is a list of them, or also a foreword worth keeping.
  if (top.length > (site === "wikibooks" ? 400 : 3000)) parts.push(top.html);
  let done = 0, failed = 0, cut = false;
  while (queue.length) {
    if (done >= WIKI_PAGES) { cut = true; break; }
    const title = queue.shift();
    onProgress && onProgress(++done, done + queue.length, true);
    const name = LF.esc(title.slice(top.title.length + 1).split("/").join(" · "));
    try {
      const page = await get(title);
      // A volume that only lists its chapters: they take its place.
      const inner = page.length < 6000 ? wikiChapters(page.html, page.title).filter((t) => !known.has(t)) : [];
      inner.forEach((t) => known.add(t));
      queue.unshift(...inner);
      const middle = page.text.slice(Math.floor(page.length / 2)).slice(0, 120); // some works also stand whole on the first page
      if (inner.length < 2 && !(page.length > 400 && top.text.includes(middle))) parts.push(`<h2>${name}</h2>` + page.html);
    } catch (e) {
      if (e.kind === "offline" || e.kind === "rate") throw e;
      failed++;
      parts.push(`<h2>${name}</h2><p>Эта глава не загрузилась. Открой её на сайте источника или скачай книгу ещё раз.</p>`);
    }
  }
  if (failed > done / 3) throw new LibError("Источник не отдал большую часть глав. Попробуй ещё раз позже.");
  if (cut) parts.push(`<h2>Продолжение на сайте источника</h2><p>Загружены первые ${WIKI_PAGES} страниц этой книги.</p>`);
  return parts.join("\n");
}
async function fetchCover(url) {
  if (!url) return null;
  try { const r = await fetch(url, { credentials: "omit", referrerPolicy: "no-referrer" }); if (!r.ok) return null; const b = await r.blob(); return /^image\//.test(b.type) && b.size < 2e6 ? b : null; } catch (_) { return null; }
}

/* ================================================================ covers and cards */
const coverUrls = new Map(); // id -> object URL of an offline cover
const COLORS = ["#0F766E", "#B45309", "#7C3AED", "#BE123C", "#1D4ED8", "#15803D", "#A16207", "#0E7490"];
function fallbackCover(rec) {
  const c = COLORS[(rec.title || "").length % COLORS.length];
  return h("div", { class: "cover-fallback", "--c": c }, h("b", null, (rec.title || "").slice(0, 60)), h("span", null, (rec.authors || [])[0] || ""));
}
function coverEl(rec, cls = "") {
  const box = h("div", { class: `cover ${cls}` });
  const local = coverUrls.get(rec.id);
  const src = local || (navigator.onLine ? LC.safeUrl(rec.cover) : "");
  if (!src) { box.append(fallbackCover(rec)); return box; }
  const img = h("img", { src, alt: "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer" });
  img.onerror = () => { img.remove(); box.append(fallbackCover(rec)); };
  img.onload = () => box.classList.add("loaded");
  box.append(img);
  return box;
}
const ACCESS_TONE = { full: "#15803D", partial: "#B45309", borrow: "#1D4ED8", none: "#64748B" };
const langLabel = (l) => (l ? (LC.LANGUAGE_LABELS[l] || l.toUpperCase()) : "");
const rightsOf = (rec) => LC.RIGHTS[rec.rights] || (LC.isWiki(rec) ? LC.RIGHTS[LC.WIKI[rec.source].rights] : null);
/** What may be done with the book; for books saved before rights were recorded, how it can be read. */
function rightsChip(rec) {
  if (rec.local) return chip("Мой файл", "#64748B");
  const rights = rightsOf(rec);
  return rights ? chip(rights.group === "open" ? "Открытая лицензия" : rights.label, rights.group === "open" ? "#1D4ED8" : "#15803D") : chip(LC.ACCESS_LABELS[rec.access] || "", ACCESS_TONE[rec.access]);
}
function bookCard(rec, opts = {}) {
  const item = libData().items[rec.id];
  const progressValue = item && item.progress;
  return h("button", { type: "button", class: `book ${opts.small ? "small" : ""}`, onclick: () => openBookDetail(rec), "aria-label": `${rec.title}${rec.authors?.[0] ? ", " + rec.authors[0] : ""}` },
    coverEl(rec),
    h("div", { class: "book-meta" },
      h("b", { class: "book-title" }, rec.title),
      rec.authors?.length ? h("span", { class: "book-author" }, rec.authors.slice(0, 2).join(", ")) : null,
      !opts.small && h("div", { class: "book-tags" }, rightsChip(rec), rec.lang && h("span", { class: "muted small" }, langLabel(rec.lang)),
        h("span", { class: "muted small" }, LC.SOURCE_LABELS[rec.source] || "")),
      progressValue ? progress(progressValue, "var(--primary)") : null));
}
const skeletonCards = (n = 6, small) => Array.from({ length: n }, () => h("div", { class: `book skeleton ${small ? "small" : ""}`, "aria-hidden": "true" }, h("div", { class: "cover" }), h("div", { class: "book-meta" }, h("i"), h("i"))));
const shelfRow = (title, sub, nodes) => h("section", { class: "stack" }, h("div", { class: "row between" }, h("h2", { class: "section" }, title), sub), h("div", { class: "shelf-row" }, nodes));

/* ================================================================ book detail */
function openBookDetail(rec0) {
  const d = libData();
  const item = d.items[rec0.id];
  const rec = item ? { ...rec0, ...item, rights: item.rights || rec0.rights || "" } : rec0;
  const rights = rec.local ? null : rightsOf(rec);
  const readable = LC.isReadable(rec) || rec.local;
  const where = (rec.sources && rec.sources.length ? rec.sources : [{ source: rec.source, url: rec.source_url, access: rec.access }]).filter((s) => LC.safeUrl(s.url));
  const body = h("div", { class: "stack" },
    h("div", { class: "row nowrap", style: { alignItems: "flex-start", gap: "14px" } }, coverEl(rec, "big"),
      h("div", { class: "stack tight grow" },
        rec.authors?.length ? h("b", null, rec.authors.join(", ")) : h("span", { class: "muted" }, "Автор не указан"),
        h("div", { class: "book-tags" }, rightsChip(rec), readable && !rec.local && opensHere(rec) ? chip("Открывается сразу", "#0F766E") : null),
        h("span", { class: "muted small" }, [rec.year, langLabel(rec.lang), LC.SOURCE_LABELS[rec.source]].filter(Boolean).join(" · ")),
        Object.keys(rec.formats || {}).length ? h("span", { class: "muted small" }, "Форматы: " + Object.keys(rec.formats).map((f) => LC.FORMAT_LABELS[f] || f).join(", ")) : null,
        (rec.categories || []).length ? h("div", { class: "book-tags" }, rec.categories.slice(0, 4).map((c) => LC.CAT[c] && h("span", { class: "tag" }, `${LC.CAT[c].icon} ${LC.CAT[c].label}`))) : null)),
    rec.description ? h("p", { class: "book-desc" }, rec.description) : null,
    !readable && h("div", { class: "note" }, icon("info"),
      rec.access === "borrow" ? "Книга защищена правообладателем. Её можно взять на время только на сайте Open Library, со своим аккаунтом там."
        : rec.access === "partial" ? "Доступен только ознакомительный фрагмент на сайте источника."
          : rec.access === "full" ? "Источник не дал файла, который открывается в читалке. Её можно читать на сайте источника."
            : "Источник не открывает эту книгу для чтения. Здесь только описание."),
    rights ? h("p", { class: "muted small", style: { margin: 0 } }, rights.note, rights.url ? [" ", h("a", { href: rights.url, target: "_blank", rel: "noopener noreferrer" }, "Текст лицензии")] : null) : null,
    where.length ? h("div", { class: "stack tight" }, h("span", { class: "muted small" }, "Где найдена:"),
      h("div", { class: "row" }, where.map((s) => h("a", { class: "src-link", href: LC.safeUrl(s.url), target: "_blank", rel: "noopener noreferrer" }, icon("external"), LC.SOURCE_LABELS[s.source] || s.source)))) : null,
    item && h("div", { class: "row" },
      h("select", { class: "input", style: { width: "auto" }, "aria-label": "Полка", onchange: (e) => { update((dd) => LC.setShelf(dd, rec.id, e.target.value)); checkAchievements(); refreshLibrary(); } },
        h("option", { value: "", selected: !item.shelf }, "Без полки"), Object.entries(LC.SHELVES).map(([k, v]) => h("option", { value: k, selected: item.shelf === k }, v))),
      btn(item.favorite ? "В избранном" : "В избранное", () => { update((dd) => { const it = LC.lib(dd).items[rec.id]; it.favorite = !it.favorite; }); openBookDetail(rec0); refreshLibrary(); }, { kind: "quiet", icon: "check" }),
      btn("Коллекции", () => collectionsDialog(rec.id), { kind: "quiet" })));
  const actions = [];
  if (readable) actions.push(btn(item && item.progress ? "Продолжить" : "Читать", () => { closeDialog(); openReader(rec); }, { icon: "book" }));
  if (readable && !rec.local && !(item && item.downloaded)) actions.push(btn("Скачать", () => downloadForOffline(rec), { kind: "outline", icon: "download" }));
  if (!item) actions.push(btn("Хочу прочитать", () => { update((dd) => LC.addToLibrary(dd, rec, "want")); toast("Книга на полке «Хочу прочитать»"); openBookDetail(rec0); refreshLibrary(); }, { kind: "outline", icon: "plus" }));
  else actions.push(btn("Убрать", () => removeFromLibrary(rec), { kind: "quiet danger" }));
  if (!readable && LC.safeUrl(rec.read_url || rec.source_url)) actions.push(h("a", { class: "btn", href: LC.safeUrl(rec.read_url || rec.source_url), target: "_blank", rel: "noopener noreferrer" }, icon("external"), "Открыть у источника"));
  actions.push(btn("Закрыть", closeDialog, { kind: "quiet" }));
  openDialog(rec.title, body, actions);
}
function removeFromLibrary(rec) {
  const it = libData().items[rec.id];
  const extra = it && (it.notes.length || it.highlights.length) ? " Заметки и выделения в ней тоже удалятся, конспекты останутся." : "";
  if (!confirm(`Убрать «${rec.title}» из библиотеки?${extra}`)) return;
  update((d) => { delete LC.lib(d).items[rec.id]; });
  LibDB.del("files", rec.id).catch(() => {});
  closeDialog(); refreshLibrary(); toast("Книга убрана из библиотеки");
}
function collectionsDialog(id) {
  const d = libData(), it = d.items[id];
  const name = input({ placeholder: "Например: Для работы" });
  const list = d.collections.map((c) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked: it.collections.includes(c.id), onchange: (e) => update((dd) => {
    const x = LC.lib(dd).items[id];
    x.collections = e.target.checked ? [...new Set([...x.collections, c.id])] : x.collections.filter((v) => v !== c.id);
  }) }), c.name));
  openDialog("Коллекции", h("div", { class: "stack" }, list.length ? h("div", { class: "stack tight" }, list) : h("p", { class: "muted" }, "Коллекций пока нет"),
    h("form", { class: "row nowrap", onsubmit: (e) => { e.preventDefault(); try { update((dd) => { const c = LC.createCollection(dd, name.value); LC.lib(dd).items[id].collections.push(c.id); }); collectionsDialog(id); } catch (err) { toast(err.message, false); } } },
      h("div", { class: "grow" }, field("Новая коллекция", name)), btn("Создать", null, { type: "submit", kind: "outline" }))),
    [btn("Готово", () => { closeDialog(); refreshLibrary(); })]);
}
async function downloadForOffline(rec) {
  const t = toastProgress("Скачиваю книгу…");
  try {
    update((d) => LC.addToLibrary(d, rec, ""));
    const file = await downloadBook(rec, (got, total, chapters) => t.set(chapters ? chapterProgress(got, total) : `Скачиваю: ${formatBytes(got)}${total ? " из " + formatBytes(total) : ""}`));
    const parsed = file.format === "pdf" ? null : LF.parseBook(file.bytes, `book.${file.format}`, file.format === "html" ? "html" : "");
    if (parsed) for (const u of parsed.urls || []) URL.revokeObjectURL(u);
    const cover = await fetchCover(LC.safeUrl(rec.cover));
    await storeFile(rec.id, file.bytes, file.format, { cover });
    t.done("Книга скачана, её можно читать без интернета");
    checkAchievements(); refreshLibrary();
    if (document.getElementById("dialog").open) openBookDetail(rec);
  } catch (e) {
    if (e.kind === "blocked" || e.kind === "http") { t.close(); manualFileDialog(rec); }
    else t.fail(e.message || "Не удалось скачать книгу");
  }
}
/** The source won't hand the file to the browser: offer to save it from the source and add it here. */
function manualFileDialog(rec) {
  const file = ["epub", "fb2", "txt", "pdf", "html"].map((f) => [f, LC.safeUrl(rec.formats && rec.formats[f])]).find(([, u]) => u);
  const online = LC.safeUrl(rec.read_url || rec.source_url);
  const src = LC.SOURCE_LABELS[rec.source] || "Источник";
  openDialog("Как открыть эту книгу", h("div", { class: "stack" },
    h("p", { style: { margin: 0 } }, `${src} не разрешает браузеру передавать файлы книг другим сайтам, поэтому SelfDev не может скачать её сам. Это ограничение источника, а не ошибка.`),
    h("ol", { class: "steps" },
      file ? h("li", null, `Нажми «Скачать ${file[0].toUpperCase()}» — файл сохранится на устройство.`) : null,
      h("li", null, "Нажми «Добавить файл» и выбери этот файл. Книга откроется здесь, а прогресс, закладки и заметки будут сохраняться как обычно."),
      online ? h("li", null, "Или читай сразу на сайте источника.") : null)),
    [file && h("a", { class: "btn", href: file[1], target: "_blank", rel: "noopener noreferrer", download: "" }, icon("download"), `Скачать ${file[0].toUpperCase()}`),
      btn("Добавить файл", () => { closeDialog(); uploadBook(rec); }, { kind: "outline", icon: "upload" }),
      online && h("a", { class: "btn quiet", href: online, target: "_blank", rel: "noopener noreferrer" }, icon("external"), "Читать у источника")]);
}
const chapterProgress = (n, total) => (total ? `Загружаю главы: ${n} из ${total}` : "Источник просит подождать, продолжу сам…");
function toastProgress(text) {
  const box = document.getElementById("toasts");
  const span = h("span", { class: "grow" }, text);
  const t = h("div", { class: "toast" }, h("span", { class: "spin", "aria-hidden": "true" }), span);
  box.append(t);
  const close = (delay) => setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 300); }, delay);
  return { set: (s) => { span.textContent = s; }, done: (s) => { t.replaceChildren(icon("check"), h("span", { class: "grow" }, s)); close(3000); },
    fail: (s) => { t.classList.add("bad"); t.replaceChildren(icon("info"), h("span", { class: "grow" }, s)); close(7000); }, close: () => close(0) };
}
const formatBytes = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} МБ` : `${Math.max(1, Math.round(n / 1024))} КБ`);

/* ================================================================ upload */
function uploadBook(target = null) {
  if (target && !(target.id)) target = null; // called from a click event
  const picker = h("input", { type: "file", accept: LF.ACCEPT, style: { display: "none" } });
  picker.onchange = async () => {
    const file = picker.files[0];
    picker.remove();
    if (!file) return;
    if (file.size > LF.LIMITS.upload) return toast("Файл больше 100 МБ", false);
    const t = toastProgress("Проверяю файл…");
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      const parsed = LF.parseBook(bytes, file.name);
      let meta = { title: file.name.replace(/\.[^.]+$/, ""), authors: [], lang: "" }, format = parsed.format;
      if (format === "pdf") {
        const pdf = await loadPdf(bytes.slice());
        const info = await pdf.getMetadata().catch(() => null);
        if (info?.info?.Title) meta.title = String(info.info.Title).slice(0, 200);
        if (info?.info?.Author) meta.authors = [String(info.info.Author).slice(0, 120)];
        pdf.destroy();
      } else {
        meta = { title: parsed.title && parsed.title !== "Без названия" ? parsed.title : meta.title, authors: parsed.authors, lang: parsed.lang };
        for (const u of parsed.urls || []) URL.revokeObjectURL(u);
      }
      if (target) {
        // A file saved from the source: it belongs to the catalog book, so its progress and notes stay together.
        update((d) => { LC.addToLibrary(d, target, "reading"); });
        await storeFile(target.id, bytes, format, { cover: await fetchCover(LC.safeUrl(target.cover)) });
        t.done(`Файл добавлен к «${target.title}»`);
        checkAchievements(); refreshLibrary();
        openReader(target);
        return;
      }
      const id = LC.newId("local");
      const rec = LC.record({ id, title: meta.title, authors: meta.authors, lang: LC.normalizeLang(meta.lang), source: "local", access: "full", local: true });
      update((d) => { const it = LC.addToLibrary(d, rec, "want"); it.local = true; it.source = "local"; });
      await storeFile(id, bytes, format);
      t.done(`«${meta.title}» в библиотеке`);
      libState.tab = "shelf"; libState.shelf = "local"; refreshLibrary();
    } catch (e) {
      t.fail(e instanceof LF.BookError || e instanceof LibError ? e.message : "Файл не удалось открыть: возможно, он повреждён");
    }
  };
  document.body.append(picker);
  picker.click();
}

/* ================================================================ page */
const libState = { tab: "home", shelf: "continue", query: "", category: "", lang: "", access: "", sort: "", results: [], page: 1, more: false, loading: false, errors: [], reqId: 0, searched: false, pool: [] };
const LIB_TABS = [["home", "Обзор"], ["catalog", "Каталог"], ["shelf", "Моя полка"], ["conspects", "Конспекты"], ["search", "Поиск"], ["stats", "Чтение"], ["files", "Загрузки"]];
function refreshLibrary() { if (typeof current !== "undefined" && ["books", "home"].includes(current) && !readerOpen()) rerender(); }

function renderLibrary() {
  if (!libStarted) startLibrary();
  const tabs = h("div", { class: "seg", role: "tablist", "aria-label": "Разделы библиотеки" }, LIB_TABS.map(([id, label]) =>
    h("button", { type: "button", role: "tab", "aria-selected": String(libState.tab === id), class: "seg-btn", onclick: () => { libState.tab = id; cState.open = null; rerender(); } }, label)));
  const view = { home: libHome, catalog: libCatalog, shelf: libShelf, conspects: libConspects, search: libSearch, stats: libStats, files: libFiles }[libState.tab] || libHome;
  setTimeout(() => tabs.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest", inline: "center" }));
  return h("div", { class: "view library" }, h("div", { class: "row between" }, head("Библиотека", "Свободные книги, свои файлы, конспекты и чтение каждый день"),
    btn("Загрузить книгу", uploadBook, { kind: "outline", icon: "upload" })), tabs, view());
}

/* ---------------------------------------------------------------- overview */
function goalCard(span = "s-6 m-6") {
  const d = load(), s = LC.stats(d), ratio = Math.min(1, s.today / s.goal);
  return card(`tint-primary ${span}`,
    h("div", { class: "row between" }, h("b", null, "Цель на сегодня"), h("span", { class: "muted small" }, `Серия: ${s.streak} ${plural(s.streak, "день", "дня", "дней")}`)),
    h("div", { class: "row nowrap" }, h("div", { class: "big-num" }, `${Math.floor(s.today / 60)}`), h("div", { class: "muted" }, `из ${Math.round(s.goal / 60)} мин`)),
    progress(ratio, "var(--primary)"),
    h("span", { class: "muted small" }, ratio >= 1 ? "Цель выполнена. Отличный день для чтения!" : "Время считается, только когда ты действительно читаешь"));
}
function continueCard(span = "s-6 m-6") {
  const it = LC.shelfItems(load(), "continue")[0];
  if (!it) return card(span, h("b", null, "Продолжить чтение"), h("p", { class: "muted", style: { margin: 0 } }, "Открой любую книгу, и она появится здесь."), h("div", null, btn("Найти книгу", () => { libState.tab = "catalog"; if (current === "books") rerender(); else go("books"); }, { kind: "outline" })));
  return card(span, h("b", null, "Продолжить чтение"), h("div", { class: "row nowrap" }, coverEl(it, "mini"),
    h("div", { class: "stack tight grow" }, h("b", null, it.title), h("span", { class: "muted small" }, (it.authors || []).join(", ")), progress(it.progress || 0), h("span", { class: "muted small" }, `${Math.round((it.progress || 0) * 100)}%`))),
    h("div", null, btn("Продолжить", () => openReader(it), { icon: "book" })));
}
/** Gives up on a slow promise after ms; the request itself may still finish and fill the cache. */
function withDeadline(promise, ms, message = "Источник долго не отвечает. Попробуй ещё раз.") {
  let timer;
  return Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(new LibError(message, "timeout")), ms); })]).finally(() => clearTimeout(timer));
}
const retryNote = (text, retry) => h("div", { class: "note retry-note" }, icon("info"), h("span", { class: "grow" }, text), btn("Повторить", retry, { kind: "outline", icon: "repeat" }));
function libHome() {
  const d = load(), p = LC.lib(d).prefs;
  const rows = h("div", { class: "stack" });
  const rowBox = (title) => { const box = h("div", { class: "shelf-row" }); rows.append(h("section", { class: "stack" }, h("h2", { class: "section" }, title), box)); return box; };
  const fill = (box, items, emptyText) => box.replaceChildren(...(items.length ? items.map((r) => bookCard(r, { small: true })) : [h("p", { class: "muted" }, emptyText)]));
  const dayBox = h("div", { class: "card s-12 day-book" });
  const recBox = rowBox("Рекомендовано для тебя");
  const top = LC.topCategories(LC.profile(d), 1)[0] || (p.categories || [])[0] || "self_dev";
  const intBox = rowBox(`По интересам: ${LC.CAT[top].label}`);
  const langs = p.languages && p.languages.length ? p.languages : ["ru", "en"];
  // The row loads on its own, so the rest of the overview never waits for it.
  const results = { interest: null };
  const srcs = p.sources || LC.SOURCES, quick = srcs.filter((s) => s !== "gutenberg");
  const rowsDef = {
    interest: [intBox, () => searchCatalog({ category: top, languages: langs, sources: quick.length ? quick : srcs })],
  };
  // Gutendex answers topic queries slowly or not at all, so its books join the row later and its silence shows no error.
  const lateGutenberg = () => {
    if (!quick.length || !srcs.includes("gutenberg")) return;
    withDeadline(searchCatalog({ category: top, languages: langs, sources: ["gutenberg"] }), 20000).then((r) => {
      if (!r.items.length || !intBox.isConnected) return;
      results.interest = LC.merge([...(results.interest || []), ...r.items]);
      fill(intBox, results.interest.slice(0, 15), "Пока пусто");
      refreshPicks();
    }).catch(() => {});
  };
  const pending = new Set();
  function refreshPicks() {
    const lists = Object.values(results).filter(Boolean);
    const pool = LC.merge(lists.flat());
    libState.pool = pool;
    if (pool.length) {
      fill(recBox, LC.recommend(load(), pool, 15), "Добавь книги на полку или выбери любимые темы во вкладке «Чтение», и здесь появятся советы");
      let { book: bod, changed } = LC.bookOfDay(load(), pool);
      if (changed) { try { update((dd) => { bod = LC.bookOfDay(dd, pool).book; }); } catch (_) { /* storage full: still show it */ } }
      if (bod) dayBox.replaceChildren(h("div", { class: "row nowrap", style: { alignItems: "flex-start" } }, coverEl(bod, "big"), h("div", { class: "stack tight grow" },
        h("span", { class: "eyebrow" }, "Книга дня"), h("b", { class: "book-title big" }, bod.title), h("span", { class: "muted" }, (bod.authors || []).join(", ")),
        bod.description && h("p", { class: "book-desc clamp" }, bod.description), h("div", { class: "row" }, btn("Подробнее", () => openBookDetail(bod), { kind: "outline" })))));
    } else if (!pending.size) {
      const again = () => { for (const k of Object.keys(rowsDef)) if (!results[k] || !results[k].length) loadRow(k); };
      dayBox.replaceChildren(retryNote("Каталог сейчас не загрузился. Проверь интернет или попробуй ещё раз.", again));
      recBox.replaceChildren(h("p", { class: "muted" }, "Советы появятся, когда загрузится каталог"));
    }
  }
  async function loadRow(key) {
    const [box, run] = rowsDef[key];
    pending.add(key);
    if (box.nextElementSibling) box.nextElementSibling.remove();
    box.replaceChildren(...skeletonCards(6, true));
    if (!pool0()) { dayBox.replaceChildren(h("div", { class: "skeleton-line" })); recBox.replaceChildren(...skeletonCards(6, true)); }
    try {
      const r = await withDeadline(run(), 20000);
      if (!r.items.length && r.errors.length) throw new LibError(r.errors.length > 1 ? "Источники сейчас не ответили. Проверь интернет или попробуй ещё раз." : r.errors[0] || "Источник не ответил");
      results[key] = r.items;
      fill(box, r.items.slice(0, 15), "Пока пусто");
      // No network: the built-in shelf is shown, and it is said why there is nothing else.
      if (r.failedAll) box.after(retryNote("Источники сейчас не ответили, показаны встроенные книги.", () => loadRow(key)));
      if (key === "interest") lateGutenberg();
    } catch (e) {
      results[key] = null;
      box.replaceChildren(retryNote(e.message || "Не удалось загрузить", () => loadRow(key)));
    } finally {
      pending.delete(key);
      refreshPicks();
    }
  }
  const pool0 = () => Object.values(results).some((x) => x && x.length);
  for (const k of Object.keys(rowsDef)) loadRow(k);
  const cats = h("div", { class: "cat-grid" }, LC.CATEGORIES.map((c) => h("button", { type: "button", class: "cat", onclick: () => { Object.assign(libState, { tab: "catalog", category: c.id, query: "", results: [], searched: false }); rerender(); } }, h("span", { class: "cat-ic" }, c.icon), h("span", { class: "cat-label" }, c.label))));
  return h("div", { class: "stack" },
    h("div", { class: "grid" }, continueCard(), goalCard(), dayBox),
    h("div", { class: "row" }, btn("Случайная книга", randomBook, { kind: "outline", icon: "repeat" })),
    rows, h("h2", { class: "section" }, "Категории"), cats);
}
async function randomBook() {
  let pool = libState.pool.filter((r) => LC.isReadable(r));
  if (!pool.length) {
    try { pool = (await searchCatalog({ languages: prefs().languages, sort: "popular", page: 1 + Math.floor(Math.random() * 10), sources: ["gutenberg"] })).items; }
    catch (e) { return toast(e.message, false); }
  }
  pool = LC.filterAllowed(load(), pool);
  if (!pool.length) return toast("Каталог пока не загрузился", false);
  openBookDetail(pool[Math.floor(Math.random() * pool.length)]);
}

/* ---------------------------------------------------------------- catalog */
let searchTimer = null;
function libCatalog() {
  const p = prefs();
  const results = h("div", { class: "book-grid", "aria-live": "polite" });
  const status = h("div");
  const sentinel = h("div", { class: "sentinel" });
  const q = input({ type: "search", placeholder: "Название, автор или тема", value: libState.query, "aria-label": "Поиск книг", enterkeyhint: "search" });
  q.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { libState.query = q.value.trim(); newSearch(); }, 450); });
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(searchTimer); libState.query = q.value.trim(); newSearch(); } });
  const sel = (label, key, options) => h("select", { class: "input compact", "aria-label": label, onchange: (e) => { libState[key] = e.target.value; newSearch(); } },
    options.map(([v, t]) => h("option", { value: v, selected: libState[key] === v }, t)));
  const langOptions = [["", "Мои языки: " + (p.languages || []).map((l) => l.toUpperCase()).join(", ")], ...["ru", "en", "uz", "de", "fr", "es", "it", "uk", "la", "zh", "ja", "ar", "tr"].map((l) => [l, langLabel(l)]), ["*", "Все языки"]];
  const filters = h("div", { class: "filters" },
    sel("Категория", "category", [["", "Все категории"], ...LC.CATEGORIES.map((c) => [c.id, `${c.icon} ${c.label}`])]),
    sel("Язык", "lang", langOptions),
    sel("Права и чтение", "access", [["", "Все открытые книги"], ["here", "Открываются сразу"], ...Object.entries(LC.RIGHTS_GROUPS)]),
    sel("Порядок", "sort", [["", "Сначала подходящие"], ["popular", "Популярные"], ["new", "Новые"]]));
  const draw = () => {
    const items = libState.access ? libState.results.filter((r) => (libState.access === "here" ? opensHere(r) : rightsOf(r)?.group === libState.access)) : libState.results;
    results.replaceChildren(...items.map((r) => bookCard(r)), ...(libState.loading ? skeletonCards(libState.results.length ? 4 : 8) : []));
    setKids(status,
      !libState.loading && libState.errors.length && items.length ? h("p", { class: "muted small", style: { margin: 0 } }, "Не все источники ответили: " + libState.errors.map((e) => e.split(":")[0]).join(", ") + ". Показано то, что пришло.") : null,
      !libState.loading && libState.searched && !items.length && libState.errors.length ? retryNote(libState.errors.length > 1 ? "Источники сейчас не ответили. Проверь интернет или попробуй ещё раз." : libState.errors[0], newSearch) : null,
      !libState.loading && libState.searched && !items.length && !libState.errors.length ? empty("book", "Ничего не нашлось. Попробуй другие слова или язык.") : null,
      !libState.loading && libState.more ? h("div", { class: "row center" }, btn("Показать ещё", loadMore, { kind: "outline" })) : null);
  };
  const languages = () => (libState.lang === "*" ? [] : libState.lang ? [libState.lang] : p.languages || []);
  async function loadPage() {
    const id = ++libState.reqId;
    libState.loading = true; draw();
    try {
      const r = await searchCatalog({ query: libState.query, category: libState.category, languages: languages(), page: libState.page, sort: libState.sort, sources: p.sources });
      if (id !== libState.reqId) return;
      libState.results = LC.merge([...libState.results, ...r.items]);
      libState.more = r.more; libState.errors = r.errors;
    } catch (e) {
      if (id !== libState.reqId) return;
      libState.errors = [e.message]; libState.more = false;
    }
    libState.loading = false; libState.searched = true;
    if (results.isConnected) draw();
  }
  function newSearch() { libState.results = []; libState.page = 1; libState.errors = []; loadPage(); }
  function loadMore() { if (libState.loading || !libState.more) return; libState.page++; loadPage(); }
  if (!libState.searched && !libState.loading) newSearch(); else draw();
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) loadMore(); }, { rootMargin: "600px" });
    setTimeout(() => io.observe(sentinel));
    cleanup.push(() => io.disconnect());
  }
  return h("div", { class: "stack" }, h("div", { class: "search-box" }, icon("search"), q), filters,
    h("p", { class: "muted small", style: { margin: 0 } }, "В каталоге только общественное достояние и книги под открытой лицензией: Викитека, Викиучебник, Project Gutenberg, Open Library и Google Books. Права указаны в карточке книги."),
    results, status, sentinel);
}

/* ---------------------------------------------------------------- shelves */
const SHELF_TABS = [["continue", "Продолжить"], ["reading", "Читаю сейчас"], ["want", "Хочу прочитать"], ["read", "Прочитанные"], ["favorites", "Избранное"],
  ["downloaded", "Скачанные"], ["local", "Мои файлы"], ["collections", "Коллекции"], ["history", "История"], ["manual", "Список без файлов"]];
function libShelf() {
  const d = load();
  const chips = h("div", { class: "chips-scroll", role: "tablist" }, SHELF_TABS.map(([id, label]) => {
    const n = ["collections", "history", "manual"].includes(id) ? null : LC.shelfItems(d, id).length;
    return h("button", { type: "button", role: "tab", class: "pill-btn", "aria-selected": String(libState.shelf === id), onclick: () => { libState.shelf = id; rerender(); } }, label, n ? h("span", { class: "count" }, n) : null);
  }));
  let body;
  if (libState.shelf === "collections") body = collectionsView(d);
  else if (libState.shelf === "history") body = historyView(d);
  else if (libState.shelf === "manual") { const v = renderBooks(); v.querySelector(".page-head")?.remove(); v.classList.remove("view"); body = h("div", { class: "stack" }, h("p", { class: "muted small", style: { margin: 0 } }, "Твой прежний список книг: можно вести учёт бумажных книг по страницам."), v); }
  else {
    const items = LC.shelfItems(d, libState.shelf);
    body = items.length ? h("div", { class: "book-grid" }, items.map((it) => bookCard(it)))
      : empty("book", libState.shelf === "local" ? "Загрузи свою книгу: EPUB, PDF, FB2, TXT или HTML" : "Здесь пока пусто", libState.shelf === "local" ? btn("Загрузить книгу", uploadBook, { icon: "upload" }) : btn("Открыть каталог", () => { libState.tab = "catalog"; rerender(); }, { kind: "outline" }));
  }
  return h("div", { class: "stack" }, chips, body);
}
function notesList(d) {
  const all = LC.allNotes(d);
  if (!all.length) return empty("diary", "Выделения и заметки из читалки появятся здесь");
  return h("div", { class: "list" }, all.slice(0, 300).map(({ item, mark, kind }) => h("div", { class: "item note-item" },
    h("div", { class: "grow stack tight" },
      mark.text && h("span", { class: `quote-mark hl-${mark.color || "yellow"}` }, kind === "highlights" ? mark.text : mark.text),
      kind === "highlights" && mark.note ? h("span", null, mark.note) : null,
      h("span", { class: "muted small" }, `${item.title} · ${mark.created ? prettyDate(mark.created.slice(0, 10)) : ""}`)),
    iconBtn("arrow", "Открыть в книге", () => openReader(item, { chapter: mark.chapter, block: mark.block })),
    iconBtn("trash", "Удалить", () => { if (confirm("Удалить запись?")) { update((dd) => LC.removeMark(dd, item.id, kind, mark.id)); rerender(); } }, true))));
}
function collectionsView(d) {
  const l = LC.lib(d);
  const name = input({ placeholder: "Новая коллекция" });
  const form = h("form", { class: "row nowrap", onsubmit: (e) => { e.preventDefault(); try { update((dd) => LC.createCollection(dd, name.value)); rerender(); } catch (err) { toast(err.message, false); } } },
    h("div", { class: "grow" }, name), btn("Создать", null, { type: "submit", icon: "plus" }));
  const groups = l.collections.map((c) => {
    const items = Object.values(l.items).filter((it) => (it.collections || []).includes(c.id));
    return h("section", { class: "stack" }, h("div", { class: "row between" }, h("h2", { class: "section" }, c.name),
      iconBtn("text", "Переименовать коллекцию", () => renameCollectionDialog(c)),
      iconBtn("trash", "Удалить коллекцию", () => { if (confirm(`Удалить коллекцию «${c.name}»? Книги останутся в библиотеке.`)) { update((dd) => LC.deleteCollection(dd, c.id)); rerender(); } }, true)),
      items.length ? h("div", { class: "shelf-row" }, items.map((it) => bookCard(it, { small: true }))) : h("p", { class: "muted small" }, "Добавь книги через карточку книги → «Коллекции»"));
  });
  return h("div", { class: "stack" }, card("", form), groups.length ? groups : empty("book", "Коллекций пока нет"));
}
function renameCollectionDialog(c) {
  const name = input({ value: c.name, maxlength: 80 }), f = field("Название", name);
  const submit = (e) => { e?.preventDefault(); try { update((d) => LC.renameCollection(d, c.id, name.value)); closeDialog(); rerender(); } catch (err) { if (err instanceof StorageWriteError) throw err; f.setError(err.message); } };
  openDialog("Коллекция", h("form", { onsubmit: submit }, f), [btn("Отмена", closeDialog, { kind: "quiet" }), btn("Сохранить", submit)]);
}
function historyView(d) {
  const l = LC.lib(d);
  if (!l.sessions.length) return empty("timer", "Здесь будет история твоих сессий чтения");
  return h("div", { class: "list" }, l.sessions.slice(0, 100).map((s) => {
    const it = l.items[s.book];
    return h("div", { class: "item" }, h("div", { class: "grow stack tight" }, h("b", null, it ? it.title : "Книга удалена"),
      h("span", { class: "muted small" }, `${prettyDate(s.start.slice(0, 10))}, ${s.start.slice(11, 16)}`)), h("b", null, LC.formatDuration(s.seconds)));
  }));
}

/* ---------------------------------------------------------------- reading stats & settings */
function libStats() {
  const d = load(), l = LC.lib(d), s = LC.stats(d), p = l.prefs;
  const stat = (label, value, color) => h("div", { class: "stat", "--sc": color }, h("b", null, value), label);
  const cal = LC.calendar(d, new Date(), 15);
  const heat = h("div", { class: "read-heat", role: "img", "aria-label": "Календарь чтения за 15 недель" },
    cal.flat().map((c) => h("i", { class: c.future ? "future" : "", title: `${prettyDate(c.date)}: ${LC.formatDuration(c.seconds)}`, "--a": c.ratio ? (0.25 + 0.75 * c.ratio).toFixed(2) : "0" })));
  const goal = input({ type: "number", min: 1, max: 600, value: l.goal_minutes, inputmode: "numeric" });
  const fGoal = field("Цель на день, минут", goal);
  const remTime = input({ type: "time", value: p.reminder.time });
  const setPref = (fn) => { update((dd) => fn(LC.lib(dd).prefs)); };
  const toggle = (checked, label, fn) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked, onchange: (e) => setPref((pp) => fn(pp, e.target.checked)) }), label);
  const multi = (values, chosen, labelOf, key) => h("div", { class: "row" }, values.map((v) => h("button", { type: "button", class: "pill-btn", "aria-pressed": String(chosen.includes(v)),
    onclick: (e) => { setPref((pp) => { pp[key] = pp[key].includes(v) ? pp[key].filter((x) => x !== v) : [...pp[key], v]; }); e.currentTarget.setAttribute("aria-pressed", String(prefs()[key].includes(v))); libState.searched = false; } }, labelOf(v))));
  const books = Object.values(l.items).filter((it) => it.seconds || it.progress).sort((a, b) => (b.last_opened || "").localeCompare(a.last_opened || ""));
  return h("div", { class: "stack" },
    h("div", { class: "grid" }, goalCard("m-6"), card("m-6", h("b", null, "Время чтения"),
      h("div", { class: "stats" }, stat("Неделя", LC.formatDuration(s.week), "#0F766E"), stat("Месяц", LC.formatDuration(s.month), "#2563EB"), stat("Год", LC.formatDuration(s.year), "#B45309")),
      h("div", { class: "stats" }, stat("Всего", LC.formatDuration(s.total), "#7C3AED"), stat("Прочитано", `${s.books_read}`, "#15803D"), stat("Серия", `${s.streak}`, "#BE123C")))),
    card("", h("div", { class: "row between" }, h("b", null, "Календарь чтения"), h("span", { class: "muted small" }, "чем темнее, тем ближе к цели")), heat,
      h("p", { class: "muted small", style: { margin: 0 } }, "Один пропущенный день в неделю не обнуляет серию. Накопленное время и прочитанные книги не сгорают никогда.")),
    books.length ? card("", h("b", null, "Прогресс по книгам"), h("div", { class: "list tight" }, books.slice(0, 20).map((it) => h("div", { class: "item compact" },
      h("div", { class: "grow stack tight" }, h("span", { class: "title" }, it.title), progress(it.progress || 0)), h("span", { class: "muted small" }, `${Math.round((it.progress || 0) * 100)}% · ${LC.formatDuration(it.seconds || 0)}`))))) : null,
    assistantCard(),
    card("", h("b", null, "Настройки чтения"),
      h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); const n = Number(goal.value); if (!Number.isInteger(n) || n < 1 || n > 600) return fGoal.setError("От 1 до 600 минут"); update((dd) => { LC.lib(dd).goal_minutes = n; }); toast("Цель сохранена"); rerender(); } },
        h("div", { style: { width: "220px" } }, fGoal), btn("Сохранить", null, { type: "submit", kind: "outline" })),
      toggle(p.reminder.enabled, "Напоминать почитать, если цель ещё не выполнена", (pp, v) => { pp.reminder.enabled = v; if (v) askNotifications(); }),
      h("div", { class: "row" }, h("span", { class: "muted" }, "Время напоминания"), h("div", { style: { width: "140px" } }, remTime), btn("Сохранить", () => { if (!validTime(remTime.value)) return toast("Укажи время", false); setPref((pp) => { pp.reminder.time = remTime.value; }); toast("Время напоминания сохранено"); }, { kind: "quiet" })),
      toggle(p.habit_link, "Отмечать привычку «📚 Чтение», когда цель выполнена", (pp, v) => { pp.habit_link = v; }),
      h("div", { class: "stack tight" }, h("span", { class: "muted small" }, "Возраст читателя"),
        h("select", { class: "input compact", style: { width: "auto" }, onchange: (e) => { setPref((pp) => { pp.age = e.target.value; }); libState.searched = false; } },
          [["adult", "Взрослый"], ["teen", "Подросток: без хорроров и 18+"], ["kids", "Ребёнок: только детские книги"]].map(([v, t]) => h("option", { value: v, selected: p.age === v }, t)))),
      h("div", { class: "stack tight" }, h("span", { class: "muted small" }, "Языки книг"), multi(["ru", "en", "uz", "de", "fr", "es", "uk", "it", "la", "tr"], p.languages, langLabel, "languages")),
      h("div", { class: "stack tight" }, h("span", { class: "muted small" }, "Любимые темы для рекомендаций"), multi(LC.CATEGORIES.map((c) => c.id), p.categories, (c) => `${LC.CAT[c].icon} ${LC.CAT[c].label}`, "categories")),
      h("div", { class: "stack tight" }, h("span", { class: "muted small" }, "Источники каталога"), multi(LC.SOURCES.filter((x) => !BROWSER_BLOCKED.has(x)), p.sources, (s) => LC.SOURCE_LABELS[s], "sources"))));
}

/* ---------------------------------------------------------------- downloads */
function libFiles() {
  const box = h("div", { class: "stack" }, h("div", { class: "skeleton-line" }));
  (async () => {
    let entries = [];
    try { entries = await LibDB.entries("files"); } catch (e) { box.replaceChildren(h("div", { class: "note bad" }, icon("info"), e.message)); return; }
    const est = navigator.storage?.estimate ? await navigator.storage.estimate().catch(() => null) : null;
    const items = libData().items;
    const used = entries.reduce((a, [, v]) => a + (v?.size || 0), 0);
    const row = ([id, v]) => h("div", { class: "item" }, h("div", { class: "grow stack tight" }, h("b", null, items[id]?.title || "Книга"),
      h("span", { class: "muted small" }, `${(v.format || "").toUpperCase()} · ${formatBytes(v.size || 0)} · ${v.auto ? "открывалась недавно" : "скачана"}`)),
      items[id] && iconBtn("book", "Читать", () => openReader(items[id])),
      iconBtn("trash", "Удалить файл", async () => { await removeFile(id); rerender(); toast("Файл удалён. Прогресс и заметки остались."); }, true));
    const saved = entries.filter(([, v]) => v && !v.auto), autos = entries.filter(([, v]) => v && v.auto);
    setKids(box,
      card("", h("div", { class: "row between" }, h("b", null, "Место на устройстве"), h("span", null, formatBytes(used))),
        est && est.quota ? h("div", { class: "stack tight" }, progress((est.usage || 0) / est.quota), h("span", { class: "muted small" }, `Всего у SelfDev в браузере: ${formatBytes(est.usage || 0)} из доступных ${formatBytes(est.quota)}`)) : null,
        h("p", { class: "muted small", style: { margin: 0 } }, "Файлы книг хранятся только в этом браузере. В резервную копию SelfDev входят прогресс, заметки и полки, но не сами файлы. Синхронизации между устройствами нет."),
        h("div", { class: "row" }, btn("Очистить кэш каталога", async () => { await LibDB.clear("cache"); toast("Кэш каталога очищен"); }, { kind: "quiet" }),
          autos.length ? btn("Удалить недавно открытые", async () => { for (const [k] of autos) await LibDB.del("files", k); rerender(); }, { kind: "quiet danger" }) : null)),
      h("h2", { class: "section" }, "Скачанные книги"), saved.length ? h("div", { class: "list" }, saved.map(row)) : empty("download", "Скачанных книг пока нет. Нажми «Скачать» в карточке книги."),
      autos.length ? h("h2", { class: "section" }, "Недавно открытые (хранятся автоматически, последние 5)") : null, autos.length ? h("div", { class: "list" }, autos.map(row)) : null);
  })();
  return box;
}

/* ================================================================ reminders, start */
function libraryReminder(hm, today, firedSet) {
  const d = load(), p = LC.lib(d).prefs;
  if (!p.reminder.enabled || p.reminder.time !== hm) return;
  const key = `${today}|library|${hm}`;
  if (firedSet.has(key) || LC.goalMet(d)) return;
  firedSet.add(key);
  const left = Math.max(1, Math.ceil((LC.goalSeconds(d) - LC.secondsOn(d, new Date())) / 60));
  notify("Время почитать", `До цели на сегодня осталось ${left} мин`);
}
let libStarted = false;
async function startLibrary() {
  libStarted = true;
  try {
    for (const [id, v] of await LibDB.entries("files")) if (v && v.cover instanceof Blob) coverUrls.set(id, URL.createObjectURL(v.cover));
  } catch (_) { /* no IndexedDB: the library works without offline files */ }
  reconcileDownloads();
  pruneCache();
}
