// Asks the real sources what the catalog relies on. Run: node scripts/check_catalog.js
//  1. every book of the built-in shelf exists, has text and may be read by a browser (CORS);
//  2. status, speed and CORS of each source.
// A missing book of the shelf is an error; a slow or silent source is only reported.
"use strict";
const LC = require("../web/library-core.js");
const HEADERS = { Origin: "https://bahrom787.github.io", "User-Agent": "SelfDev catalog check" };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function get(url) {
  const started = Date.now();
  for (let attempt = 1; ; attempt++) {
    try {
      const res = await fetch(url, { headers: HEADERS, signal: AbortSignal.timeout(30000) });
      if ((res.status === 429 || res.status >= 500) && attempt < 3) { await sleep(1000 * Math.min(30, Number(res.headers.get("retry-after")) || 5 * attempt)); continue; }
      return { status: res.status, cors: res.headers.get("access-control-allow-origin"), retry: res.headers.get("retry-after"), exposed: res.headers.get("access-control-expose-headers"), body: await res.text(), ms: Date.now() - started };
    } catch (e) {
      if (attempt >= 3) return { status: 0, error: `${e.name}: ${e.cause?.code || e.message}`, body: "", ms: Date.now() - started };
      await sleep(3000 * attempt);
    }
  }
}
const textOf = (html) => html.replace(/<style[\s\S]*?<\/style>|<[^>]*>/g, " ").replace(/\s+/g, " ").trim();

(async () => {
  const bad = [];
  console.log("Built-in shelf");
  for (const book of LC.starterShelf()) {
    const [, , ...rest] = book.id.split(":");
    const answer = await get(book.formats.html);
    let line = `${answer.status}`;
    if (answer.status === 200) {
      const json = JSON.parse(answer.body);
      if (json.error) { bad.push(book.id); line = `MISSING (${json.error.code})`; } else {
        const html = json.parse.text, title = json.parse.title;
        const chapters = json.parse.links.filter((l) => l.ns === 0 && l.exists && l.title.startsWith(title + "/")).length;
        const length = textOf(html).length;
        line = `ok, text ${length}, chapters ${chapters}, CORS ${answer.cors}${title === rest.join(":") ? "" : `, now called «${title}»`}`;
        if (answer.cors !== "*") bad.push(`${book.id}: no CORS`);
        if (length < 6000 && !chapters) { bad.push(`${book.id}: almost empty`); line += ` ALMOST EMPTY: ${textOf(html).slice(0, 300)} | links: ${json.parse.links.filter((l) => l.ns === 0).map((l) => l.title).slice(0, 12).join("; ")}`; }
      }
    } else line = `no answer: ${answer.status || answer.error}, retry-after ${answer.retry}, exposed ${answer.exposed}`;
    console.log(`  ${book.id}: ${line}`);
    await sleep(1200);
  }
  // TEMPORARY: candidates
  for (const [site, lang, q] of [["wikibooks", "ru", "шахматы"], ["wikibooks", "ru", "английский язык"], ["wikibooks", "ru", "Linux"], ["wikibooks", "ru", "алгебра"], ["wikibooks", "ru", "история"], ["wikisource", "ru", "Марк Аврелий наедине с собой"], ["wikisource", "ru", "Сенека письма к Луцилию"], ["wikisource", "uz", "roman"], ["wikibooks", "uz", "dastur"]]) {
    const a = await get(LC.wikiSearchUrl(site, lang, q)); let t = a.status; try { t = JSON.parse(a.body).query.search.map((x) => `${x.title} (${x.wordcount})`).join("; "); } catch (_) {}
    console.log(`  ? ${site} ${lang} ${q}: ${t}`); await sleep(1200);
  }
  { const a = await get(LC.wikiRecord("wikisource", "ru", "Человек в футляре (Чехов)").formats.epub); console.log(`  ? ws-export: ${a.status || a.error}, CORS ${a.cors}, ${a.body.length} chars, ${a.ms} ms`); }
  console.log("Sources");
  const urls = [
    ["Gutendex list", LC.gutendexUrl("", 1, null, ["ru", "en"], "")],
    ["Gutendex search", LC.gutendexUrl("stoic", 1, null, ["en"], "")],
    ["Open Library", LC.openlibraryUrl("", 1, "self_dev", ["en"], "")],
    ["Google Books", LC.googleUrl("", 1, "philosophy", ["en"], "")],
    ["Wikisource", LC.wikisourceUrl("ru", "философия", 1)],
    ["Wikibooks", LC.wikibooksUrl("ru", "программирование", 1)],
  ];
  for (const [name, url] of urls) {
    const answer = await get(url);
    let found = "";
    try {
      const raw = JSON.parse(answer.body);
      const kept = { "Gutendex list": LC.normalizeGutendex, "Gutendex search": LC.normalizeGutendex, "Open Library": LC.normalizeOpenlibrary, "Google Books": LC.normalizeGoogle,
        Wikisource: (r) => LC.normalizeWikisource(r, "ru"), Wikibooks: (r) => LC.normalizeWikibooks(r, "ru") }[name](raw);
      const all = (raw.results || raw.docs || raw.items || raw.query?.search || []).length;
      found = `, ${all} answered, ${kept.length} are open: ${kept.slice(0, 3).map((r) => `${r.title} [${r.rights}]`).join("; ")}`;
    } catch (_) { /* not JSON */ }
    console.log(`  ${name}: ${answer.status || answer.error} in ${answer.ms} ms, CORS ${answer.cors}${found}`);
  }
  if (bad.length) { console.error(`\nFix the built-in shelf: ${bad.join("; ")}`); process.exit(1); }
})();
