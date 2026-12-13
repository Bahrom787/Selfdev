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
  ["Gutendex topic only", "https://gutendex.com/books/?topic=self-culture"],
  ["Gutendex topic+lang en", "https://gutendex.com/books/?languages=en&topic=philosophy"],
  ["Gutendex search", "https://gutendex.com/books/?search=tolstoy"],
  ["PG cache direct", "https://www.gutenberg.org/cache/epub/2600/pg2600-images-3.epub"],
  ["PG files dir", "https://www.gutenberg.org/files/2600/2600-0.txt"],
  ["pglaf mirror", "https://gutenberg.pglaf.org/cache/epub/2600/pg2600-images-3.epub"],
  ["aleph mirror", "https://aleph.gutenberg.org/cache/epub/2600/pg2600-images-3.epub"],
  ["readingroo.ms mirror", "https://gutenberg.readingroo.ms/cache/epub/2600/pg2600-images-3.epub"],
  ["uwaterloo mirror", "https://mirror.csclub.uwaterloo.ca/gutenberg/cache/epub/2600/pg2600-images-3.epub"],
  ["mirrors.xmission", "https://mirrors.xmission.com/gutenberg/cache/epub/2600/pg2600-images-3.epub"],
  ["archive.org metadata", "https://archive.org/metadata/warandpeace00tolsuoft"],
  ["archive.org advancedsearch", "https://archive.org/advancedsearch.php?q=title%3A%28war+and+peace%29&fl%5B%5D=identifier&rows=3&output=json"],
  ["jsdelivr gh", "https://cdn.jsdelivr.net/gh/GITenberg/War-and-Peace_2600@master/README.rst"],
  ["Standard Ebooks epub", "https://standardebooks.org/ebooks/leo-tolstoy/war-and-peace/louise-maude_aylmer-maude/downloads/leo-tolstoy_war-and-peace.epub"],
  ["Wikisource ws-export", "https://ws-export.wmcloud.org/?format=epub-3&lang=ru&page=%D0%92%D0%BE%D0%B9%D0%BD%D0%B0_%D0%B8_%D0%BC%D0%B8%D1%80_(%D0%A2%D0%BE%D0%BB%D1%81%D1%82%D0%BE%D0%B9)/%D0%A2%D0%BE%D0%BC_1"],
];
(async () => {
  for (const [name, url] of urls) {
    if (!url) { console.log(`${name}: no URL`); continue; }
    const t0 = Date.now();
    try {
      const res = await fetch(url, { headers: { Origin: ORIGIN, "User-Agent": "Mozilla/5.0 SelfDev source check" }, signal: AbortSignal.timeout(30000) });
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
