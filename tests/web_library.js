// The library in a real Chrome, on a phone and on a computer. The sources are stand-ins, so nothing depends on the network.
//   books, notes and places kept since December open as before; the catalog holds only open books;
//   TXT, EPUB and PDF open; highlights, conspects, collections, search and offline reading work; the copy moves everything.
// npm install --no-save playwright-core && node tests/web_library.js     SHOTS=folder also saves the screens.
"use strict";
const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { readFileSync, mkdirSync } = require("node:fs");
const { extname, join, normalize } = require("node:path");
const { chromium } = require("playwright-core");
const fflate = require("../web/vendor/fflate.min.js");

const ROOT = join(__dirname, "..", "web"), SHOTS = process.env.SHOTS;
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".webmanifest": "application/manifest+json" };
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

/* ---------------------------------------------------------------- books made here */
const para = (n, extra = "") => `<p>Абзац ${n}. Тихий вечер опустился на долину, и путник остановился у реки. ${extra}${"Он долго смотрел на воду и думал о дороге. ".repeat(4)}</p>`;
function epub(title = "Дорога домой") {
  const x = (s) => fflate.strToU8(s);
  const chapter = (name, body) => x(`<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>${name}</title></head><body><h1>${name}</h1>${body}<script>window.HACKED = 1</script></body></html>`);
  return Buffer.from(fflate.zipSync({
    mimetype: [x("application/epub+zip"), { level: 0 }],
    "META-INF/container.xml": x('<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="b.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'),
    "b.opf": x(`<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>${title}</dc:title><dc:creator>Иван Петров</dc:creator><dc:language>ru</dc:language></metadata><manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/><item id="c" href="c.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="a"/><itemref idref="c"/></spine></package>`),
    "a.xhtml": chapter("Начало пути", Array.from({ length: 30 }, (_, i) => para(i + 1)).join("")),
    "c.xhtml": chapter("Возвращение", para(31, "Янтарная башня стояла на холме. ") + para(32)),
  }));
}
function pdf(pages) {
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", `<< /Type /Pages /Kids [${pages.map((_, i) => `${4 + i * 2} 0 R`).join(" ")}] /Count ${pages.length} >>`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
  pages.forEach((lines, i) => {
    const stream = `BT /F1 18 Tf 60 720 Td 26 TL ${lines.map((l) => `(${l}) Tj T*`).join(" ")} ET`;
    objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents ${5 + i * 2} 0 R >>`, `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
  });
  let out = "%PDF-1.4\n";
  const at = objects.map((o, i) => { const p = out.length; out += `${i + 1} 0 obj\n${o}\nendobj\n`; return p; });
  const start = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${at.map((p) => `${String(p).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}
const TXT = Buffer.from("Глава 1\n\nЗаметки о чтении. Книга лежит на столе.\n\nВторой абзац про медленное чтение.\n\nГлава 2\n\nЗдесь спрятан редкий гиацинт.\n", "utf8");
const PDF = pdf([["Slow reading is a skill.", "Notes help to remember."], ["The second page speaks about lanterns."]]);

/* ---------------------------------------------------------------- stand-ins for the sources */
const chapterLink = (t) => `<li><a href="/wiki/${encodeURIComponent(t.replace(/ /g, "_"))}" title="${t}">x</a></li>`;
const WIKI_TEXT = { "Python": `<p>${"Учебник по языку Python для начинающих. ".repeat(12)}</p><ul>${chapterLink("Python/Введение")}${chapterLink("Python/Циклы")}</ul>`,
  "Python/Введение": "<p>Первая программа печатает приветствие.</p>", "Python/Циклы": "<p>Цикл for перебирает значения.</p>" };
function answer(url) {
  const u = new URL(url), q = u.searchParams;
  if (u.host === "gutendex.com") return { next: null, results: [
    { id: 2600, title: "Война и мир", languages: ["ru"], authors: [{ name: "Толстой, Лев" }], subjects: ["Fiction"], bookshelves: [], media_type: "Text", copyright: false, download_count: 500, formats: { "application/epub+zip": "https://www.gutenberg.org/ebooks/2600.epub3.images" } },
    { id: 9, title: "Чужая книга по разрешению", languages: ["ru"], authors: [], subjects: [], bookshelves: [], media_type: "Text", copyright: true, formats: {} }] };
  if (u.host === "openlibrary.org") return { numFound: 1, docs: [{ key: "/works/OL1W", title: "Книга только на время", ebook_access: "borrowable", ia: ["x"], first_publish_year: 1999, language: ["rus"] }] };
  if (u.host === "www.googleapis.com") return { totalItems: 1, items: [{ id: "g1", volumeInfo: { title: "Книга с отрывком", language: "ru" }, accessInfo: { viewability: "PARTIAL", publicDomain: false } }] };
  if (q.get("action") === "parse") return WIKI_TEXT[q.get("page")] ? { parse: { title: q.get("page"), text: WIKI_TEXT[q.get("page")], links: [] } } : { error: { code: "missingtitle" } };
  if (u.host.startsWith("en.")) return { query: { search: [] } };
  if (/wikibooks/.test(u.host)) return { query: { search: [{ title: "Python/Циклы", wordcount: 900 }] } };
  if (/wikisource/.test(u.host)) return { query: { search: [{ title: "Обломов (Гончаров)", snippet: "Роман", wordcount: 90000 }] } };
  return null;
}

/* ---------------------------------------------------------------- what was kept since December */
const OLD = {
  theme: "light", schedule: [{ text: "Задача", date: "2026-12-20", done: false }], habits: [], diary: [{ date: "2026-12-10 09:00", mood: "🙂", text: "Запись", tags: [] }], goals: [],
  books: [{ title: "Бумажная книга", author: "Автор", status: "📖 Читаю", pages: 40, total: 200 }],
  library: { version: 1, goal_minutes: 35, collections: [{ id: "c-1", name: "Вечерние" }], days: { "2026-12-13": 1260 }, sessions: [{ book: "local-old", start: "2026-12-13T20:00:00", seconds: 1260 }], book_of_day: null,
    items: {
      "local-old": { id: "local-old", title: "Дорога домой", authors: ["Иван Петров"], lang: "ru", source: "local", access: "full", formats: {}, local: true, shelf: "reading", favorite: true, collections: ["c-1"], added_at: "2026-12-13T19:00:00", last_opened: "2026-12-13T20:00:00", progress: 0.33, position: { chapter: 0, block: 10 }, seconds: 1260, downloaded: { format: "epub", size: 1, at: "2026-12-13T19:00:00" },
        bookmarks: [{ id: "b-1", chapter: 1, block: 1, label: "Башня", created: "2026-12-13T19:30:00" }], highlights: [{ id: "h-1", chapter: 0, block: 10, start: 0, end_block: 10, end: 9, text: "Абзац 10.", color: "blue", note: "Перечитать", created: "2026-12-13T19:40:00" }], notes: [] },
      "openlibrary:OLD": { id: "openlibrary:OLD", title: "Старая запись о платной книге", authors: ["Кто-то"], source: "openlibrary", access: "borrow", formats: {}, shelf: "want", read_url: "https://openlibrary.org/works/OLD" },
    },
    prefs: { categories: [], languages: ["ru", "en"], age: "adult", sources: ["gutenberg", "openlibrary", "google", "wikisource", "standardebooks"], reminder: { enabled: false, time: "21:00" }, habit_link: false, reader: { theme: "light", font: "serif", size: 18, line: 1.6, width: 680, mode: "paged" } } },
};

(async () => {
  const server = createServer((request, response) => {
    const path = request.url.split("?")[0];
    if (path === "/blank") return response.writeHead(200, { "content-type": "text/html" }).end("<!doctype html>");
    try {
      const file = join(ROOT, normalize(path === "/" ? "/index.html" : path));
      response.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" }).end(readFileSync(file));
    } catch (_) { response.writeHead(404).end(); }
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  const url = `http://127.0.0.1:${server.address().port}/`;
  const layout = []; // screens that do not fit; reported together at the end
  const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || "chrome" });
  try {
    for (const [name, viewport, extra] of [["phone", { width: 360, height: 740 }, { isMobile: true, hasTouch: true, deviceScaleFactor: 2 }], ["computer", { width: 1366, height: 768 }, {}]]) {
      const context = await browser.newContext({ viewport, locale: "ru-RU", timezoneId: "Asia/Tashkent", ...extra });
      const outside = [];
      await context.route((u) => u.hostname !== "127.0.0.1", (route) => {
        outside.push(route.request().url());
        const body = answer(route.request().url());
        return body ? route.fulfill({ status: 200, headers: { "access-control-allow-origin": "*" }, contentType: "application/json", body: JSON.stringify(body) }) : route.abort();
      });
      const page = await context.newPage(), errors = [];
      page.on("pageerror", (error) => errors.push(String(error)));
      page.on("dialog", (d) => d.accept());
      const button = (text, root = page) => root.getByRole("button", { name: text, exact: true });
      const dialog = page.locator("dialog[open]");
      const stored = () => page.evaluate(() => JSON.parse(localStorage.getItem("selfdev.data")));
      const tab = async (text) => { await page.getByRole("tab", { name: text, exact: true }).click(); };
      let shots = 0;
      const shot = async (what, full = true) => {
        const wide = await page.evaluate(() => {
          const over = (box, right) => Array.from(box.querySelectorAll("*")).filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > right + 1 && !e.closest(".shelf-row, .seg, .chips-scroll, .r-viewport, .toasts, .drawer"); }).slice(0, 4).map((e) => `${e.tagName}.${e.className} ${Math.round(e.getBoundingClientRect().right)}`);
          const d = document.querySelector("dialog[open]");
          return [...(document.documentElement.scrollWidth > innerWidth ? [`page ${document.documentElement.scrollWidth}`, ...over(document.body, innerWidth)] : []), ...(d ? over(d, d.getBoundingClientRect().right) : []),
            ...(d && (d.getBoundingClientRect().right > innerWidth + 1 || d.getBoundingClientRect().bottom > innerHeight + 1) ? [`dialog ${JSON.stringify(d.getBoundingClientRect())} in ${innerWidth}x${innerHeight}, seen ${visualViewport.width}x${visualViewport.height}+${visualViewport.offsetLeft}+${visualViewport.offsetTop}`] : [])];
        });
        if (wide.length) layout.push(`${name}, ${what}: ${wide.join(" | ")}`);
        if (SHOTS) { await page.waitForTimeout(350); const file = `${name}-${String(++shots).padStart(2, "0")}-${what}`; await page.screenshot({ path: join(SHOTS, `${file}.png`), fullPage: full });
          if (process.env.SHOTS_LOG) for (const part of (await page.screenshot({ type: "jpeg", quality: 55, scale: "css", fullPage: full })).toString("base64").match(/.{1,4000}/g)) console.log(`SHOT ${file} ${part}`); }
      };

      // The browser as it was left in December: records in localStorage, a book file in IndexedDB.
      await page.goto(url + "blank");
      await page.evaluate(async ([data, file]) => {
        localStorage.setItem("selfdev.data", JSON.stringify(data));
        const bytes = Uint8Array.from(atob(file), (c) => c.charCodeAt(0));
        await new Promise((resolve, reject) => {
          const open = indexedDB.open("selfdev-library", 1);
          open.onupgradeneeded = () => { open.result.createObjectStore("files"); open.result.createObjectStore("cache"); };
          open.onerror = () => reject(open.error);
          open.onsuccess = () => { const tx = open.result.transaction("files", "readwrite"); tx.objectStore("files").put({ bytes: bytes.buffer, format: "epub", size: bytes.length, saved: 1765600000000, auto: false, cover: null }, "local-old"); tx.oncomplete = () => { open.result.close(); resolve(); }; };
        });
      }, [OLD, epub().toString("base64")]);
      await page.goto(url);
      await page.getByText("Дорога домой").first().waitFor(); // «Продолжить чтение» on the home screen
      await shot("home");
      await page.evaluate(() => { location.hash = "#/library"; });
      await page.locator(".library .shelf-row .book:not(.skeleton)").first().waitFor();
      await shot("overview");
      for (const gone of ["Популярные", "Новые поступления"]) assert.equal(await page.getByRole("heading", { name: gone }).count(), 0, gone);

      // Old records: the book opens where it was left, with its highlight; nothing else changed.
      await tab("Моя полка");
      await shot("shelf");
      await page.locator(".book", { hasText: "Дорога домой" }).first().click();
      await button("Продолжить", dialog).click();
      await page.locator("mark.hl-blue", { hasText: "Абзац 10." }).waitFor();
      assert.match(await page.locator(".r-pos").innerText(), /Глава 1 из 2/);
      assert.equal(await page.evaluate(() => window.HACKED), undefined, "scripts of a book never run");
      await shot("reader", false);
      const kept = await stored();
      assert.deepEqual([kept.schedule, kept.diary, kept.books], [OLD.schedule, OLD.diary, OLD.books]);
      const book = kept.library.items["local-old"], before = OLD.library.items["local-old"];
      for (const key of ["title", "bookmarks", "highlights", "collections", "favorite", "seconds", "downloaded"]) assert.deepEqual(book[key], before[key], key);
      assert.deepEqual(kept.library.items["openlibrary:OLD"], OLD.library.items["openlibrary:OLD"], "an old record is not rewritten");
      const box = await page.evaluate(() => { const m = document.querySelector("mark.hl-blue").getBoundingClientRect(); return m.left >= 0 && m.right <= innerWidth; });
      assert.ok(box && book.position.chapter === 0 && Math.abs(book.position.block - 10) < 6, "the same page is open");
      assert.equal(kept.library.goal_minutes, 35);
      assert.ok(kept.library.prefs.sources.includes("wikibooks"));

      // A new highlight, then the conspect right in the reader.
      const select = (selector, from, to) => page.evaluate(([css, a, b]) => {
        const box = document.querySelector(".r-viewport").getBoundingClientRect();
        const el = Array.from(document.querySelectorAll(css)).find((x) => { const r = x.getClientRects()[0]; return r && r.width && r.left >= box.left - 1 && r.left < box.right && !x.querySelector("mark"); });
        const range = document.createRange(), text = document.createTreeWalker(el, NodeFilter.SHOW_TEXT).nextNode();
        range.setStart(text, a); range.setEnd(text, b); getSelection().removeAllRanges(); getSelection().addRange(range);
      }, [selector, from, to]);
      await select(".r-page p", 0, 8);
      await page.locator(".r-selbar .sw.hl-green").click();
      assert.equal((await stored()).library.items["local-old"].highlights.length, 2);
      await page.locator(".r-top").getByRole("button", { name: "Ещё" }).click();
      await button("Конспект книги", dialog).click();
      await button("Добавить выделения и заметки: 2", dialog).click();
      const draft = dialog.getByLabel("Текст конспекта");
      assert.match(await draft.inputValue(), /^# Дорога домой\n\nИван Петров\n\n## Начало пути\n\n> [\s\S]*Перечитать/);
      await shot("reader-conspect", false);
      await button("Сохранить", dialog).click();
      await page.keyboard.press("Escape");
      await page.locator(".reader").waitFor({ state: "detached" });

      // The conspect screen: own words are saved by themselves and survive a reload.
      await tab("Конспекты");
      await shot("conspects");
      await page.locator(".conspect-row").click();
      await page.locator(".conspect").getByLabel("Текст конспекта").fill("Мой вывод: янтарь светится изнутри.");
      await page.getByText("Сохранено", { exact: true }).waitFor();
      await shot("conspect-editor");
      await page.reload();
      assert.equal((await stored()).library.conspects[0].text, "Мой вывод: янтарь светится изнутри.");

      // The catalog: only open books, each with its rights.
      await page.evaluate(() => { location.hash = "#/books"; });
      await tab("Каталог");
      await page.locator(".book", { hasText: "Война и мир" }).first().waitFor();
      await shot("catalog", false);
      const shown = (await page.locator(".book-grid .book-title").allInnerTexts()).join("|");
      for (const closed of ["по разрешению", "на время", "с отрывком"]) assert.ok(!shown.includes(closed), closed);
      assert.equal(await page.locator(".book-grid .book:not(.skeleton)").count(), await page.locator(".book-grid .book .chip").filter({ hasText: /Общественное достояние|Свободный текст|Открытая лицензия/ }).count(), "every book says why it is open");
      await page.getByLabel("Права и чтение").selectOption("open");
      assert.ok((await page.locator(".book-grid .book .chip").allInnerTexts()).every((t) => t === "Открытая лицензия"));
      await page.getByLabel("Права и чтение").selectOption("");
      await page.locator(".book", { hasText: "Война и мир" }).first().click();
      await button("Читать", dialog).click();
      await dialog.getByText("Как открыть эту книгу").waitFor(); // Gutenberg gives no file to another site: the way round is shown
      await shot("source-file", false);
      await page.keyboard.press("Escape");

      // A textbook under an open licence arrives whole and is kept for reading without a network.
      await page.getByLabel("Поиск книг").fill("Python");
      await page.locator(".book", { hasText: "Python" }).filter({ hasText: "Викиучебник" }).first().click();
      await dialog.getByText("Можно читать, копировать и менять", { exact: false }).waitFor();
      await shot("open-licence", false);
      await button("Скачать", dialog).click();
      await page.getByText("Книга скачана, её можно читать без интернета").waitFor();
      await page.keyboard.press("Escape");

      // Own files: TXT, EPUB, PDF.
      const upload = async (file, mimeType, buffer, title) => {
        const [chooser] = await Promise.all([page.waitForEvent("filechooser"), button("Загрузить книгу").first().click()]);
        await chooser.setFiles({ name: file, mimeType, buffer });
        await page.locator(".book", { hasText: title }).first().waitFor();
      };
      await upload("Заметки о чтении.txt", "text/plain", TXT, "Заметки о чтении");
      await upload("second.epub", "application/epub+zip", epub("Вторая книга"), "Вторая книга");
      await upload("Slow reading.pdf", "application/pdf", PDF, "Slow reading");
      await shot("my-files");
      await page.locator(".book", { hasText: "Заметки о чтении" }).first().click();
      await button("Читать", dialog).click();
      await page.locator(".r-page", { hasText: "медленное чтение" }).waitFor();
      await page.keyboard.press("Escape");

      // PDF: a highlight on the page picture is kept and comes back.
      await page.locator(".book", { hasText: "Slow reading" }).first().click();
      await button("Читать", dialog).click();
      await page.locator(".textLayer span", { hasText: "Slow reading is a skill." }).waitFor();
      const fits = await page.evaluate(() => { const c = document.querySelector(".pdf-slot canvas").getBoundingClientRect(), t = document.querySelector(".textLayer").getBoundingClientRect(), s = document.querySelector(".textLayer span").getBoundingClientRect(); return [Math.abs(c.width - t.width), Math.abs(c.height - t.height), (s.left - c.left) / c.width, (s.top - c.top) / c.height]; });
      assert.ok(fits[0] < 2 && fits[1] < 2 && Math.abs(fits[2] - 60 / 595) < 0.01 && fits[3] > 0.1 && fits[3] < 0.16, `text lies over the picture: ${fits}`);
      await select(".textLayer span", 0, 12);
      await page.locator(".r-selbar .sw.hl-pink").click();
      await shot("pdf-highlight", false);
      await page.keyboard.press("ArrowRight");
      await page.locator(".textLayer span", { hasText: "lanterns" }).waitFor();
      await page.keyboard.press("ArrowLeft");
      await page.locator(".textLayer mark.hl-pink", { hasText: "Slow reading" }).waitFor();
      const pdfItem = Object.values((await stored()).library.items).find((i) => i.title === "Slow reading");
      assert.deepEqual([pdfItem.highlights[0].text, pdfItem.highlights[0].chapter], ["Slow reading", 0]);
      await page.keyboard.press("Escape");

      // Collections.
      await tab("Моя полка");
      await page.getByRole("tab", { name: "Коллекции" }).click();
      await button("Переименовать коллекцию").click();
      await dialog.getByLabel("Название").fill("Для тихих вечеров");
      await button("Сохранить", dialog).click();
      assert.deepEqual((await stored()).library.collections, [{ id: "c-1", name: "Для тихих вечеров" }]);
      await shot("collections");

      // One search over titles, conspects, notes and the text of stored books, with no network at all.
      await context.setOffline(true);
      const asked = outside.length;
      await tab("Поиск");
      const find = async (words) => { await page.getByLabel("Поиск по моей библиотеке").fill(words); await page.getByText(/Найдено мест|совпадений нет/).waitFor(); };
      await find("янтарная башня");
      await page.getByText("Найдено мест: 2").waitFor(); // the same text in two books
      await find("янтарь");
      await page.locator(".toc-link", { hasText: "светится изнутри" }).waitFor();
      await find("lanterns");
      await page.locator(".toc-link", { hasText: "Страница 2" }).waitFor();
      await find("вечер");
      await shot("search");
      await find("гиацинт");
      await page.locator(".toc-link", { hasText: "гиацинт" }).click();
      await page.locator(".r-page", { hasText: "редкий гиацинт" }).waitFor();
      await page.keyboard.press("Escape");
      await tab("Загрузки");
      await page.locator(".item", { hasText: "Python" }).getByRole("button", { name: "Читать" }).click();
      await page.locator(".reader").waitFor();
      assert.match(await page.evaluate(() => RD.book.chapters.flatMap((c) => c.blocks).map((b) => b.h).join(" ")), /Первая программа[\s\S]*Цикл for/);
      await page.keyboard.press("Escape");
      assert.equal(outside.length, asked, "reading and searching ask nobody");
      await context.setOffline(false);
      await tab("Чтение");
      await shot("reading");

      // The copy carries the library to a clean browser; a copy made before the library still restores.
      await page.evaluate(() => { location.hash = "#/settings"; });
      const [file] = await Promise.all([page.waitForEvent("download"), button("Экспортировать копию").click()]);
      const copy = readFileSync(await file.path(), "utf8");
      const clean = await browser.newContext({ viewport, locale: "ru-RU" }), other = await clean.newPage();
      other.on("pageerror", (error) => errors.push(String(error)));
      await other.goto(url);
      const restored = await other.evaluate((text) => { save(parseBackup(text)); return load().library; }, copy);
      const mine = (await stored()).library;
      for (const key of ["items", "conspects", "collections", "days", "goal_minutes", "prefs"]) assert.deepEqual(restored[key], mine[key], `copy: ${key}`);
      const older = await other.evaluate(() => { save(parseBackup('{"habits":[],"books":[{"title":"Старая"}],"theme":"dark"}')); return load(); });
      assert.deepEqual([older.books, Object.keys(older.library.items)], [[{ title: "Старая" }], []]);
      // A library damaged while nothing checked it: it moves aside and the diary still opens.
      await other.evaluate(() => { localStorage.setItem("selfdev.data", JSON.stringify({ diary: [{ date: "2026-12-10 09:00", text: "Цела", mood: "🙂", tags: [] }], library: { items: [] } })); });
      await other.reload();
      const damaged = await other.evaluate(() => load());
      assert.deepEqual([damaged.diary[0].text, damaged.library_damaged, damaged.library.items], ["Цела", [{ items: [] }], {}]);
      await clean.close();

      // Removing a book leaves the conspect.
      await page.evaluate(() => { location.hash = "#/books"; });
      await tab("Моя полка");
      await page.getByRole("tab", { name: /Избранное/ }).click();
      await page.locator(".book", { hasText: "Дорога домой" }).first().click();
      await button("Убрать", dialog).click();
      await page.getByText("Книга убрана из библиотеки").waitFor();
      const last = (await stored()).library;
      assert.ok(!last.items["local-old"] && last.conspects.length === 1);

      if (name === "phone") { // the dark theme
        await page.evaluate(() => { toggleTheme(); location.hash = "#/books"; });
        await tab("Каталог");
        await page.locator(".book-grid .book:not(.skeleton)").first().waitFor();
        await shot("catalog-dark", false);
      }
      assert.deepEqual(errors, []);
      await context.close();
      console.log(`library on a ${name}: ok`);
    }
    assert.deepEqual(layout, [], "every screen fits");
  } finally {
    await browser.close();
    server.close();
  }
})().catch((error) => { console.error(error); process.exit(1); });
