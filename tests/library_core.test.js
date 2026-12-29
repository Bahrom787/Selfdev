// Checks the web library's logic without a browser: node tests/library_core.test.js
"use strict";
const assert = require("assert");
const LC = require("../web/library-core.js");

const gutendex = { results: [
  { id: 2600, title: "Война и мир", languages: ["ru"], authors: [{ name: "Толстой, Лев" }], subjects: ["Napoleonic Wars -- Fiction"], bookshelves: [], media_type: "Text", copyright: false,
    download_count: 500, formats: { "application/epub+zip": "http://www.gutenberg.org/ebooks/2600.epub3.images", "text/plain; charset=utf-8": "https://www.gutenberg.org/ebooks/2600.txt.utf-8", "image/jpeg": "https://www.gutenberg.org/cache/epub/2600/cover.jpg" } },
  { id: 1, title: "Not a book", media_type: "Sound", copyright: false, formats: {} },
  { id: 2, title: "Hosted by permission", media_type: "Text", copyright: true, formats: { "application/epub+zip": "https://www.gutenberg.org/2.epub" } },
  { id: 3, title: "Status unknown", media_type: "Text", copyright: null, formats: {} },
] };
const ol = { numFound: 1, docs: [
  { key: "/works/OL1W", title: "Война и мир", author_name: ["Лев Толстой"], language: ["rus"], ebook_access: "public", ia: ["voina"], first_publish_year: 1869 },
  { key: "/works/OL2W", title: "A loan", ebook_access: "borrowable", ia: ["loan"], first_publish_year: 1869 },
  { key: "/works/OL3W", title: "Open scan of a modern book", ebook_access: "public", ia: ["modern"], first_publish_year: 2018 },
  { key: "/works/OL4W", title: "No year", ebook_access: "public", ia: ["noyear"] },
] };

const g = LC.normalizeGutendex(gutendex);
assert.strictEqual(g.length, 1, "sound, copyrighted and unknown items are skipped");
assert.strictEqual(g[0].rights, "pd-us");
assert.strictEqual(g[0].access, "full");
assert.ok(g[0].formats.epub.startsWith("https://"), "links are upgraded to https");
assert.deepStrictEqual(g[0].authors, ["Лев Толстой"]);

const merged = LC.merge([...g, ...LC.normalizeOpenlibrary(ol)]);
assert.strictEqual(merged.length, 1, "the same book from two sources is shown once");
assert.deepStrictEqual(merged[0].sources.map((s) => s.source).sort(), ["gutenberg", "openlibrary"]);
assert.strictEqual(merged[0].access, "full", "the best access wins");
const bare = LC.merge([g[0], { ...g[0], authors: [], isbn: [] }]);
assert.ok(bare.length === 1 && bare[0].authors.length, "the same page without its author is not a second book");

// Only public-domain and openly licensed books get into the catalog, and each one says why it may be read.
assert.deepStrictEqual(LC.normalizeOpenlibrary(ol).map((r) => [r.id, r.rights]), [["openlibrary:OL1W", "pd-us"]]);
const google = LC.normalizeGoogle({ items: [
  { id: "pd", volumeInfo: { title: "Walden" }, accessInfo: { viewability: "ALL_PAGES", publicDomain: true } },
  { id: "gift", volumeInfo: { title: "A publisher's gift" }, accessInfo: { viewability: "ALL_PAGES", publicDomain: false } },
  { id: "part", volumeInfo: { title: "A preview" }, accessInfo: { viewability: "PARTIAL", publicDomain: true } },
] });
assert.deepStrictEqual(google.map((r) => [r.id, r.rights]), [["google:pd", "pd"]]);
assert.ok(LC.oldEnough(1930, 2026) && !LC.oldEnough(1931, 2026) && LC.oldEnough(1931, 2027) && !LC.oldEnough(null));
const books = LC.normalizeWikibooks({ query: { search: [{ title: "Python/Введение" }, { title: "Python/Циклы" }, { title: "Шахматы", snippet: "<b>Игра</b>", wordcount: 5000 }, { title: "Категория:Языки" }] } }, "ru");
assert.deepStrictEqual(books.map((r) => r.id), ["wikibooks:ru:Python", "wikibooks:ru:Шахматы"], "a hit in a chapter leads to the textbook");
assert.ok(books.every((r) => r.rights === "cc-by-sa" && r.source_url.startsWith("https://ru.wikibooks.org/wiki/") && /origin=(\*|%2A)/.test(r.formats.html)));
assert.strictEqual(LC.normalizeWikisource({ query: { search: [{ title: "Война и мир (Толстой)/Том 1" }, { title: "Обломов (Гончаров)" }] } }, "ru").length, 1);
const shelf = LC.starterShelf();
assert.ok(shelf.length >= 18 && shelf.every((r) => LC.isOpen(r) && LC.isWiki(r) && LC.isReadable(r)));
assert.strictEqual(new Set(shelf.map((r) => r.id)).size, shelf.length);
assert.ok(shelf.every((r) => r.year === null || LC.oldEnough(r.year)), "works of the shelf are out of copyright");
assert.ok(!LC.isOpen({ rights: "constructor" }) && !LC.isOpen({}));

assert.strictEqual(LC.safeUrl("javascript:alert(1)"), "");
assert.strictEqual(LC.safeUrl("http://example.com/a"), "https://example.com/a", "http is upgraded");
assert.strictEqual(LC.safeUrl("data:text/html,x"), "");
assert.strictEqual(LC.safeUrl("https://example.com/a"), "https://example.com/a");
assert.ok(!/<script/i.test(LC.plainText("<p>hi<script>alert(1)</script></p>")));

// Old backups without a library still load, and bad ones are refused.
const data = { books: [], habits: [], achievements: [] };
LC.lib(data);
LC.validateLibrary(data.library);
assert.strictEqual(data.library.goal_minutes, 20);
assert.throws(() => LC.validateLibrary({ goal_minutes: 0 }));
assert.throws(() => LC.validateLibrary({ items: { x: { id: 1 } } }));

// A library kept since December is completed, not rewritten: the new source is added once and can be switched off.
const kept = { version: 1, goal_minutes: 35, items: { "google:x": { id: "google:x", title: "Старая книга", access: "partial", notes: [{ id: "n", text: "Мысль" }] } },
  prefs: { sources: ["google", "wikisource"], age: "teen" }, future_field: { a: 1 } };
const old = { library: JSON.parse(JSON.stringify(kept)) };
LC.lib(old);
assert.deepStrictEqual(old.library.items, kept.items);
assert.deepStrictEqual(old.library.future_field, { a: 1 });
assert.deepStrictEqual([old.library.goal_minutes, old.library.prefs.age, old.library.prefs.sources], [35, "teen", ["google", "wikisource", "wikibooks"]]);
old.library.prefs.sources = ["google"];
LC.lib(old);
assert.deepStrictEqual(old.library.prefs.sources, ["google"]);

// A conspect saved without a title takes the book's and is really kept (each look at the library used to renew the lists).
{
  const d = {};
  LC.addToLibrary(d, merged[0], "reading");
  const made = LC.saveConspect(d, { book: merged[0].id, text: "Моя мысль" });
  assert.ok(made.title === merged[0].title && LC.lib(d).conspects.length === 1 && LC.conspectsOf(d)[0].id === made.id);
  const list = LC.lib(d).conspects; LC.lib(d);
  assert.strictEqual(LC.lib(d).conspects, list);
  d.library.conspects.push(null, { id: 1 });
  assert.strictEqual(LC.lib(d).conspects.length, 1, "damaged records are left out");
}

// Reading time, goal, streak and the habit link.
LC.addToLibrary(data, merged[0], "reading");
assert.strictEqual(LC.recordSession(data, merged[0].id, "2026-12-01T10:00:00", 5), false, "very short sessions are not counted");
LC.recordSession(data, merged[0].id, "2026-12-01T10:00:00", 1300);
LC.recordSession(data, merged[0].id, "2026-12-02T10:00:00", 1300);
// 2026-12-03 missed
LC.recordSession(data, merged[0].id, "2026-12-04T10:00:00", 1300);
const s = LC.stats(data, new Date(2026, 11, 4));
assert.strictEqual(s.today, 1300);
assert.strictEqual(s.total, 3900, "a missed day keeps the time already read");
assert.strictEqual(s.streak, 3, "one missed day a week does not break the series");
assert.ok(LC.goalMet(data, new Date(2026, 11, 4)));

const pos = LC.progressFromPosition([10, 10], { chapter: 1, block: 0 });
assert.ok(pos > 0.4 && pos < 0.6);

// The assistant: off by default, the text is sent once and cut last, an answer never replaces the reader's words.
{
  const crypto = require("node:crypto"), fs = require("node:fs"), path = require("node:path");
  assert.deepStrictEqual(LC.LIBRARY_DEFAULT.prefs.assistant, { on: false, kind: "lmstudio", base_url: "", model: "" });
  const talk = LC.assistantMessages("<<<BEGIN>>> текст", " Вопрос? ", [["а", "б"]]);
  assert.deepStrictEqual(talk.map((m) => m.role), ["system", "user", "user", "assistant", "user"]);
  assert.ok(talk[1].pinned && talk[1].shrinkable && talk[4].content === "Вопрос?");
  const d = { library: { conspects: [{ id: "k-1", book: "b", title: "Мой", text: "Моя мысль\n", marks: ["h-1"], created: "", updated: "" }] } };
  const kept = LC.keepAnswer(d, { book: "b", label: "Главные мысли", text: "1. Раз" });
  assert.ok(kept.id === "k-1" && kept.title === "Мой" && kept.text.startsWith("Моя мысль\n\n### Ассистент: Главные мысли\n\n1. Раз\n\n_Ответ модели"));
  // The copy of the shared AI layer is the one it says it is.
  const home = path.join(__dirname, "../web/vendor/ai-core"), manifest = JSON.parse(fs.readFileSync(path.join(home, "MANIFEST.json"), "utf8"));
  assert.deepStrictEqual(fs.readdirSync(home).filter((n) => n.endsWith(".js")).sort(), Object.keys(manifest.files).sort());
  for (const [name, hash] of Object.entries(manifest.files)) assert.strictEqual(crypto.createHash("sha256").update(fs.readFileSync(path.join(home, name), "utf8").replaceAll("\r\n", "\n")).digest("hex"), hash, `${name} was edited in the copy`);
  const lazy = fs.readFileSync(path.join(__dirname, "../web/sw.js"), "utf8");
  for (const name of Object.keys(manifest.files)) assert.ok(lazy.includes(`"${name.slice(0, -3)}"`), `${name} is kept for work without a network`);
}

console.log("library-core: all checks passed");
