// Checks from a server what the catalog sources answer a browser on the published site:
// status, time, the CORS header and the size. Run: node scripts/check_sources.js
"use strict";
const LC = require("../web/library-core.js");
const ORIGIN = "https://bahrom787.github.io";
const langs = ["ru", "en"];
const urls = [
  ["Gutendex popular", LC.gutendexUrl("", 1, null, langs, "popular")],
  ["Gutendex new", LC.gutendexUrl("", 1, null, langs, "new")],
  ["Gutendex self_dev", LC.gutendexUrl("", 1, "self_dev", langs, "")],
  ["Open Library self_dev", LC.openlibraryUrl("", 1, "self_dev", langs, "")],
  ["Google self_dev", LC.googleUrl("", 1, "self_dev", langs, "")],
  ["Wikisource ru", LC.wikisourceUrl("ru", "саморазвитие", 1)],
  ["Standard Ebooks feed", LC.STANDARD_EBOOKS_FEED],
  ["Gutenberg EPUB file", "https://www.gutenberg.org/ebooks/2600.epub3.images"],
  ["Gutenberg TXT file", "https://www.gutenberg.org/ebooks/2600.txt.utf-8"],
  // Probes for a browser-readable copy of Gutenberg files (the main site sends no CORS header).
  ["Gutendex search+lang", "https://gutendex.com/books/?languages=ru&search=%D1%82%D0%BE%D0%BB%D1%81%D1%82%D0%BE%D0%B9"],
  ["Gutendex ids", "https://gutendex.com/books/?ids=2600,1342"],
  ["IA gutenberg search", "https://archive.org/advancedsearch.php?q=collection%3Agutenberg+AND+title%3A%28war+and+peace%29&fl%5B%5D=identifier&fl%5B%5D=title&rows=3&output=json"],
  ["IA OL public search", "https://openlibrary.org/search.json?q=tolstoy&has_fulltext=true&ebook_access=public&fields=key,title,ia,ebook_access&limit=3"],
  ["IA download (OL scan)", "https://archive.org/download/warandpeace00tols/warandpeace00tols.pdf"],
  ["IA download djvu txt", "https://archive.org/download/warandpeace00tols/warandpeace00tols_djvu.txt"],
];
(async () => {
  for (const [name, url] of urls) {
    if (!url) { console.log(`${name}: no URL`); continue; }
    const t0 = Date.now();
    try {
      const res = await fetch(url, { headers: { Origin: ORIGIN, "User-Agent": "Mozilla/5.0 SelfDev source check" }, signal: AbortSignal.timeout(25000) });
      const body = await res.arrayBuffer();
      console.log(`${name}: ${res.status} in ${Date.now() - t0} ms, CORS=${res.headers.get("access-control-allow-origin")}, type=${res.headers.get("content-type")}, ${body.byteLength} bytes, redirected=${res.redirected} -> ${res.url}`);
      if (res.ok && /json/.test(res.headers.get("content-type") || "")) {
        const j = JSON.parse(Buffer.from(body).toString("utf8"));
        console.log(`   keys: ${Object.keys(j).slice(0, 8).join(",")} count=${j.count ?? j.numFound ?? j.totalItems ?? (j.query && j.query.search ? j.query.search.length : "?")}`);
      }
    } catch (e) {
      console.log(`${name}: FAILED after ${Date.now() - t0} ms: ${e.name} ${e.message} ${e.cause ? e.cause.code || e.cause.message : ""}`);
    }
    console.log(`   ${url}`);
  }
})();
