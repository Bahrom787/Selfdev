// Checks the web library's logic without a browser: node tests/library_core.test.js
"use strict";
const assert = require("assert");
const LC = require("../web/library-core.js");

const gutendex = { results: [
  { id: 2600, title: "Война и мир", languages: ["ru"], authors: [{ name: "Толстой, Лев" }], subjects: ["Napoleonic Wars -- Fiction"], bookshelves: [], media_type: "Text",
    download_count: 500, formats: { "application/epub+zip": "http://www.gutenberg.org/ebooks/2600.epub3.images", "text/plain; charset=utf-8": "https://www.gutenberg.org/ebooks/2600.txt.utf-8", "image/jpeg": "https://www.gutenberg.org/cache/epub/2600/cover.jpg" } },
  { id: 1, title: "Not a book", media_type: "Sound", formats: {} },
] };
const ol = { numFound: 1, docs: [
  { key: "/works/OL1W", title: "Война и мир", author_name: ["Лев Толстой"], language: ["rus"], ebook_access: "borrowable", ia: ["voina"] },
] };

const g = LC.normalizeGutendex(gutendex);
assert.strictEqual(g.length, 1, "non-text items are skipped");
assert.strictEqual(g[0].access, "full");
assert.ok(g[0].formats.epub.startsWith("https://"), "links are upgraded to https");
assert.deepStrictEqual(g[0].authors, ["Лев Толстой"]);

const merged = LC.merge([...g, ...LC.normalizeOpenlibrary(ol)]);
assert.strictEqual(merged.length, 1, "the same book from two sources is shown once");
assert.deepStrictEqual(merged[0].sources.map((s) => s.source).sort(), ["gutenberg", "openlibrary"]);
assert.strictEqual(merged[0].access, "full", "the best access wins");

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

console.log("library-core: all checks passed");
