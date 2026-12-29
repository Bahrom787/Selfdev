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
  // Can a browser read Project Gutenberg books from the Internet Archive copy?
  const H = { headers: { Origin: ORIGIN }, signal: AbortSignal.timeout(25000) };
  for (const q of ["collection:gutenberg AND title:(war and peace)", "collection:gutenberg AND title:(pride and prejudice)", "collection:gutenberg AND creator:(Толстой)"]) {
    try {
      const sr = await (await fetch("https://archive.org/advancedsearch.php?" + new URLSearchParams({ q, "fl[]": "identifier", rows: "3", output: "json" }), H)).json();
      const ids = (sr.response?.docs || []).map((x) => x.identifier);
      console.log(`IA ${q}: ${ids.join(", ")}`);
      if (!ids[0]) continue;
      const meta = await (await fetch(`https://archive.org/metadata/${ids[0]}`, H)).json();
      console.log(`   meta keys: ${Object.keys(meta).join(",")}, gutenberg id fields: ${JSON.stringify({ source: meta.metadata?.source, identifier: meta.metadata?.identifier, ext: meta.metadata?.["external-identifier"] })}`);
      const files = (meta.files || []).map((f) => f.name);
      console.log(`   files: ${files.slice(0, 15).join(" | ")}`);
      const pick = files.find((f) => /\.epub$/i.test(f)) || files.find((f) => /\.txt$/i.test(f));
      if (pick) {
        const t0 = Date.now();
        const res = await fetch(`https://archive.org/download/${ids[0]}/${encodeURIComponent(pick)}`, H);
        const b = await res.arrayBuffer();
        console.log(`   download ${pick}: ${res.status} in ${Date.now() - t0} ms, CORS=${res.headers.get("access-control-allow-origin")}, ${b.byteLength} bytes -> ${res.url}`);
      }
    } catch (e) { console.log(`IA ${q}: FAILED ${e.message}`); }
  }
  // Public CORS relays (third parties), only to see whether any would work.
  for (const relay of ["https://api.allorigins.win/raw?url=", "https://corsproxy.io/?url=", "https://api.codetabs.com/v1/proxy/?quest="]) {
    const target = "https://www.gutenberg.org/cache/epub/2600/pg2600-images-3.epub";
    const t0 = Date.now();
    try {
      const res = await fetch(relay + encodeURIComponent(target), H);
      const b = await res.arrayBuffer();
      console.log(`relay ${relay}: ${res.status} in ${Date.now() - t0} ms, CORS=${res.headers.get("access-control-allow-origin")}, ${b.byteLength} bytes, type=${res.headers.get("content-type")}`);
    } catch (e) { console.log(`relay ${relay}: FAILED after ${Date.now() - t0} ms ${e.message}`); }
  }
})();
