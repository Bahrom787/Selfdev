/* SelfDev library: book files -> safe text blocks for the reader.
 * EPUB (fflate), FB2 and .fb2.zip, TXT, HTML. PDF is handed to pdf.js by library.js.
 * Nothing from a book is ever inserted as raw HTML: every block is rebuilt from a
 * whitelist of tags with escaped text, so scripts, styles, frames, forms and event
 * handlers inside a book cannot run. Images come only from inside the EPUB/FB2 itself. */
"use strict";
(function (root) {
  const LIMITS = { entries: 5000, entry: 64 * 1024 * 1024, total: 300 * 1024 * 1024, upload: 100 * 1024 * 1024, chapterBlocks: 400 };
  class BookError extends Error {}

  /* ------------------------------------------------------------- detection */
  const startsWith = (b, s) => s.split("").every((c, i) => b[i] === c.charCodeAt(0));
  function sniff(bytes, name = "") {
    const n = name.toLowerCase();
    if (startsWith(bytes, "%PDF")) return "pdf";
    if (startsWith(bytes, "PK\u0003\u0004")) {
      if (n.endsWith(".fb2.zip") || n.endsWith(".fbz")) return "fb2zip";
      return "zip";
    }
    const head = latin1(bytes.subarray(0, 4096)).toLowerCase();
    if (/[\x00-\x08\x0e-\x1a]/.test(head.replace(/^\xfe\xff|^\xff\xfe/, "")) && !/^\xfe\xff|^\xff\xfe/.test(head)) return null;
    if (head.includes("<fictionbook")) return "fb2";
    if (n.endsWith(".fb2")) return "fb2";
    if (/<!doctype html|<html[\s>]|<body[\s>]/.test(head) || /\.x?html?$/.test(n)) return "html";
    if (/\.(txt|text|md)$/.test(n) || !/\.[a-z0-9]{2,5}$/.test(n)) return "txt";
    return null;
  }
  const latin1 = (bytes) => { let s = ""; for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192)); return s; };

  /* -------------------------------------------------------------- encoding */
  function decodeText(bytes, declared) {
    if (bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) return new TextDecoder("utf-8").decode(bytes.subarray(3));
    if (bytes[0] === 0xff && bytes[1] === 0xfe) return new TextDecoder("utf-16le").decode(bytes.subarray(2));
    if (bytes[0] === 0xfe && bytes[1] === 0xff) return new TextDecoder("utf-16be").decode(bytes.subarray(2));
    if (declared && !/^utf-?8$/i.test(declared)) { try { return new TextDecoder(declared.toLowerCase()).decode(bytes); } catch (_) { /* unknown label: guess below */ } }
    try { return new TextDecoder("utf-8", { fatal: true }).decode(bytes); } catch (_) { /* not UTF-8 */ }
    let high = 0, cyr = 0;
    for (let i = 0; i < Math.min(bytes.length, 200000); i++) { const b = bytes[i]; if (b >= 0x80) { high++; if (b >= 0xc0) cyr++; } }
    return new TextDecoder(high && cyr / high > 0.6 ? "windows-1251" : "windows-1252").decode(bytes);
  }
  const declaredEncoding = (bytes) => (latin1(bytes.subarray(0, 300)).match(/encoding=["']([\w.-]+)["']/i) || [])[1];

  /* ------------------------------------------------------------------- XML */
  function parseXml(text, type = "application/xml") {
    if (/<!ENTITY/i.test(text.slice(0, 20000))) throw new BookError("Файл содержит небезопасные XML-объявления и не будет открыт");
    const P = root.DOMParser;
    const doc = new P().parseFromString(text, type);
    if (doc.getElementsByTagName("parsererror").length) {
      if (type !== "text/html") return parseXml(text, "text/html");
      throw new BookError("Файл повреждён: не удалось разобрать разметку");
    }
    return doc;
  }
  const local = (el) => (el.localName || el.nodeName || "").toLowerCase().replace(/^.*:/, "");
  const kids = (el) => Array.from(el.childNodes || []);
  const elems = (el, name) => Array.from(el.getElementsByTagNameNS ? el.getElementsByTagNameNS("*", name) : el.getElementsByTagName(name));
  const first = (el, name) => (el ? elems(el, name)[0] || null : null);
  const textOf = (el) => (el ? (el.textContent || "").replace(/\s+/g, " ").trim() : "");
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  /* ------------------------------------------------------------- sanitizer */
  const SKIP = new Set(["script", "style", "iframe", "object", "embed", "form", "input", "button", "select", "textarea", "noscript", "template", "head", "title",
    "meta", "link", "video", "audio", "canvas", "frame", "frameset", "applet", "base", "portal", "dialog", "source", "track", "map", "area"]);
  const BLOCK = new Set(["p", "div", "section", "article", "main", "header", "footer", "aside", "nav", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "li", "ul", "ol",
    "dl", "dt", "dd", "table", "thead", "tbody", "tfoot", "tr", "figure", "figcaption", "caption", "center", "hr", "body", "html", "address", "details", "summary",
    // FictionBook
    "section", "title", "subtitle", "epigraph", "poem", "stanza", "v", "cite", "text-author", "annotation", "empty-line", "date"]);
  const BLOCK_TYPE = { h1: "h1", h2: "h2", h3: "h3", h4: "h4", h5: "h4", h6: "h4", blockquote: "q", pre: "pre", li: "li", dt: "p", dd: "q", figcaption: "cap", caption: "cap",
    subtitle: "h4", v: "v", "text-author": "author", epigraph: "q", cite: "q", date: "cap" };
  const INLINE = { b: "b", strong: "b", i: "i", em: "i", emphasis: "i", cite: "i", dfn: "i", var: "i", u: "u", s: "s", strike: "s", del: "s", strikethrough: "s",
    sub: "sub", sup: "sup", code: "code", kbd: "code", tt: "code", samp: "code", small: "small", mark: "b" };

  /** Walks a parsed document and returns {blocks, anchors}. resolve(el) -> {img} | {link} for EPUB/FB2 resources. */
  function blocksFrom(rootEl, opts = {}) {
    const blocks = [], anchors = {};
    let buf = "", txt = "";
    const stack = []; // block types
    const flush = (type) => {
      const t = txt.replace(/\s+/g, " ").trim();
      if (t) blocks.push({ t: type || stack[stack.length - 1] || "p", h: buf.replace(/^(\s|<br>)+|(\s|<br>)+$/g, "").replace(/\s+/g, " ") });
      buf = ""; txt = "";
    };
    const flushPre = () => { if (txt.trim()) blocks.push({ t: "pre", h: buf.replace(/^\n+|\s+$/g, "") }); buf = ""; txt = ""; };
    const walk = (node, inPre) => {
      if (node.nodeType === 3 || node.nodeType === 4) { // text or CDATA
        const v = node.nodeValue || "";
        buf += esc(inPre ? v : v.replace(/[\r\n\t]+/g, " ")); txt += v; return;
      }
      if (node.nodeType !== 1) return;
      const tag = local(node);
      if (SKIP.has(tag) && !(opts.fb2 && tag === "title")) return;
      const id = node.getAttribute && (node.getAttribute("id") || node.getAttribute("name"));
      if (id && !(id in anchors)) anchors[id] = blocks.length;
      if (tag === "img" || tag === "image") {
        const r = opts.resolve && opts.resolve(node, "img");
        if (r && r.img) { flush(); blocks.push({ t: "img", src: r.img, alt: (node.getAttribute("alt") || "").slice(0, 200) }); }
        else if (node.getAttribute("alt")) { buf += esc(" " + node.getAttribute("alt") + " "); txt += node.getAttribute("alt"); }
        return;
      }
      if (tag === "svg") { for (const im of elems(node, "image")) walk(im, inPre); return; }
      if (tag === "br") { buf += inPre ? "\n" : "<br>"; txt += " "; return; }
      if (tag === "hr" || tag === "empty-line") { flush(); if (tag === "hr") blocks.push({ t: "hr", h: "" }); return; }
      if (tag === "pre") { flush(); stack.push("pre"); kids(node).forEach((k) => walk(k, true)); flushPre(); stack.pop(); return; }
      if (tag === "tr") { flush(); const cells = Array.from(node.children || []).map((c) => esc(textOf(c))).filter(Boolean); if (cells.length) blocks.push({ t: "p", h: cells.join(" · ") }); return; }
      if (BLOCK.has(tag) && !(inPre)) {
        if (tag === "title" && opts.fb2) { flush(); stack.push("h3"); kids(node).forEach((k) => walk(k, false)); flush(); stack.pop(); return; }
        flush();
        const top = stack[stack.length - 1];
        stack.push(BLOCK_TYPE[tag] || (top && top !== "p" && top !== "pre" && ["p", "div", "span", "stanza", "poem"].includes(tag) ? top : "p"));
        kids(node).forEach((k) => walk(k, false));
        flush();
        stack.pop();
        return;
      }
      if (tag === "a") {
        const href = node.getAttribute("href") || node.getAttributeNS?.("http://www.w3.org/1999/xlink", "href") || node.getAttribute("l:href") || "";
        const r = opts.resolve && opts.resolve(node, "link", href);
        if (r && r.link) buf += `<a data-link="${esc(r.link)}">`;
        else if (/^https:\/\/[^\s"'<>]+$/i.test(href)) buf += `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer nofollow">`;
        else { kids(node).forEach((k) => walk(k, inPre)); return; }
        kids(node).forEach((k) => walk(k, inPre));
        buf += "</a>";
        return;
      }
      const inl = INLINE[tag];
      if (inl) buf += `<${inl}>`;
      kids(node).forEach((k) => walk(k, inPre));
      if (inl) buf += `</${inl}>`;
    };
    walk(rootEl, false);
    flush();
    return { blocks, anchors };
  }

  /* --------------------------------------------------------------- chapters */
  function makeBook(meta) {
    return { title: meta.title || "Без названия", authors: meta.authors || [], lang: meta.lang || "", cover: meta.cover || "", format: meta.format, chapters: [], toc: [], urls: meta.urls || [], anchors: {} };
  }
  /** Adds a document's blocks as one or more chapters (long ones are split so the reader stays fast). */
  function addChapter(book, title, blocks, anchors, key) {
    if (!blocks.length) return;
    const start = book.chapters.length, size = LIMITS.chapterBlocks;
    for (let i = 0; i < blocks.length; i += size) book.chapters.push({ title: i ? `${title || "Глава"} · ${Math.floor(i / size) + 1}` : title || "", blocks: blocks.slice(i, i + size) });
    if (key != null) {
      book.anchors[key] = [start, 0];
      for (const [id, b] of Object.entries(anchors || {})) book.anchors[`${key}#${id}`] = [start + Math.floor(b / size), b % size];
    }
  }
  function finish(book) {
    if (!book.chapters.length) throw new BookError("В книге не нашлось текста");
    book.chapters.forEach((c, i) => {
      if (!c.title) { const hBlock = c.blocks.find((b) => /^h\d$/.test(b.t)); c.title = hBlock ? plain(hBlock.h).slice(0, 120) : `Часть ${i + 1}`; }
    });
    if (!book.toc.length) book.toc = book.chapters.map((c, i) => ({ title: c.title, chapter: i, block: 0, level: 0 })).filter((t, i) => !/ · \d+$/.test(book.chapters[i].title));
    book.counts = book.chapters.map((c) => c.blocks.length);
    return book;
  }
  const plain = (html) => html.replace(/<[^>]*>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&amp;/g, "&").trim();

  /* -------------------------------------------------------------------- zip */
  function unzip(bytes, want) {
    const fflate = root.fflate;
    if (!fflate) throw new BookError("Модуль распаковки не загрузился");
    let count = 0, total = 0;
    const names = [];
    try {
      fflate.unzipSync(bytes, { filter: (f) => {
        count++;
        if (count > LIMITS.entries) throw new BookError("В архиве слишком много файлов");
        if (f.name.includes("..") || f.name.startsWith("/")) throw new BookError("Архив содержит небезопасные пути к файлам");
        if (f.originalSize > LIMITS.entry) throw new BookError("Один из файлов в архиве слишком большой");
        total += f.originalSize;
        if (total > LIMITS.total) throw new BookError("Архив после распаковки слишком большой");
        names.push(f.name);
        return false;
      } });
    } catch (e) {
      if (e instanceof BookError) throw e;
      throw new BookError("Архив повреждён или не поддерживается");
    }
    let files;
    try { files = fflate.unzipSync(bytes, { filter: (f) => !want || want(f.name) }); } catch (_) { throw new BookError("Архив повреждён или не поддерживается"); }
    let real = 0;
    for (const v of Object.values(files)) { real += v.length; if (v.length > LIMITS.entry || real > LIMITS.total) throw new BookError("Архив после распаковки слишком большой"); }
    return { names, files };
  }

  /* ------------------------------------------------------------------ EPUB */
  const IMAGE_TYPES = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", gif: "image/gif", webp: "image/webp", svg: null, bmp: "image/bmp" };
  function joinPath(base, rel) {
    rel = decodeURIComponent(rel.split("#")[0].split("?")[0]);
    if (/^[a-z]+:/i.test(rel)) return null;
    const parts = (rel.startsWith("/") ? [] : base.split("/").slice(0, -1));
    for (const p of rel.replace(/^\//, "").split("/")) { if (p === "..") parts.pop(); else if (p && p !== ".") parts.push(p); }
    return parts.join("/");
  }
  function parseEpub(bytes) {
    const { files } = unzip(bytes, (n) => !/\.(mp3|mp4|m4a|ogg|webm|wav|ttf|otf|woff2?|js)$/i.test(n));
    const read = (p) => (files[p] ? decodeText(files[p], declaredEncoding(files[p])) : null);
    const container = read("META-INF/container.xml");
    if (!container) throw new BookError("Это не EPUB: нет описания содержимого");
    const opfPath = (parseXml(container).getElementsByTagNameNS("*", "rootfile")[0] || {}).getAttribute?.("full-path");
    if (!opfPath || !files[opfPath]) throw new BookError("EPUB повреждён: нет файла с описанием книги");
    const opf = parseXml(read(opfPath));
    const md = first(opf, "metadata") || opf;
    const urls = [];
    const blobFor = (path) => {
      const ext = (path.split(".").pop() || "").toLowerCase();
      const type = IMAGE_TYPES[ext];
      if (!type || !files[path] || typeof URL === "undefined" || !URL.createObjectURL) return "";
      const u = URL.createObjectURL(new Blob([files[path]], { type }));
      urls.push(u);
      return u;
    };
    const manifest = {};
    for (const it of elems(opf, "item")) manifest[it.getAttribute("id")] = { href: joinPath(opfPath, it.getAttribute("href") || ""), type: it.getAttribute("media-type") || "", props: it.getAttribute("properties") || "" };
    let coverPath = Object.values(manifest).find((m) => /cover-image/.test(m.props))?.href;
    if (!coverPath) { const meta = elems(opf, "meta").find((m) => m.getAttribute("name") === "cover"); if (meta && manifest[meta.getAttribute("content")]) coverPath = manifest[meta.getAttribute("content")].href; }
    const book = makeBook({ format: "epub", title: textOf(first(md, "title")), authors: elems(md, "creator").map(textOf).filter(Boolean).slice(0, 6),
      lang: textOf(first(md, "language")).slice(0, 2).toLowerCase(), cover: coverPath ? blobFor(coverPath) : "", urls });
    const spine = first(opf, "spine");
    const itemrefs = spine ? elems(spine, "itemref") : [];
    for (const ref of itemrefs) {
      if (ref.getAttribute("linear") === "no") continue;
      const item = manifest[ref.getAttribute("idref")];
      if (!item || !files[item.href] || !/x?html|xml/.test(item.type)) continue;
      const doc = parseXml(read(item.href), "application/xhtml+xml");
      const body = first(doc, "body") || doc.documentElement;
      const { blocks, anchors } = blocksFrom(body, { resolve: (el, kind, href) => {
        if (kind === "img") { const src = el.getAttribute("src") || el.getAttributeNS?.("http://www.w3.org/1999/xlink", "href") || el.getAttribute("href") || el.getAttribute("xlink:href"); const p = src && joinPath(item.href, src); return p ? { img: blobFor(p) } : null; }
        if (kind === "link" && href && !/^[a-z]+:/i.test(href)) { const p = href.startsWith("#") ? item.href : joinPath(item.href, href); const frag = href.includes("#") ? "#" + href.split("#")[1] : ""; return p ? { link: p + frag } : null; }
        return null;
      } });
      addChapter(book, "", blocks, anchors, item.href);
    }
    // Table of contents: EPUB 3 nav, then EPUB 2 NCX.
    const nav = Object.values(manifest).find((m) => /\bnav\b/.test(m.props));
    const ncxId = spine && spine.getAttribute("toc");
    const ncx = (ncxId && manifest[ncxId]) || Object.values(manifest).find((m) => /ncx/.test(m.type));
    const pushToc = (title, href, base, level) => {
      if (!title || !href) return;
      const p = href.startsWith("#") ? base : joinPath(base, href);
      if (!p) return;
      const frag = href.includes("#") ? "#" + href.split("#")[1] : "";
      const at = book.anchors[p + frag] || book.anchors[p];
      if (at) book.toc.push({ title: title.slice(0, 160), chapter: at[0], block: at[1], level: Math.min(level, 3) });
    };
    if (nav && files[nav.href]) {
      const doc = parseXml(read(nav.href), "application/xhtml+xml");
      const tocNav = elems(doc, "nav").find((n) => /toc/.test(n.getAttribute("epub:type") || n.getAttributeNS?.("http://www.idpf.org/2007/ops", "type") || "")) || first(doc, "nav");
      const walkOl = (ol, level) => { for (const li of Array.from(ol.children).filter((c) => local(c) === "li")) {
        const a = Array.from(li.children).find((c) => local(c) === "a" || local(c) === "span");
        if (a) pushToc(textOf(a), a.getAttribute("href") || "", nav.href, level);
        const sub = Array.from(li.children).find((c) => local(c) === "ol");
        if (sub) walkOl(sub, level + 1);
      } };
      const ol = tocNav && first(tocNav, "ol");
      if (ol) walkOl(ol, 0);
    }
    if (!book.toc.length && ncx && files[ncx.href]) {
      const doc = parseXml(read(ncx.href));
      const walkNp = (el, level) => { for (const np of Array.from(el.children).filter((c) => local(c) === "navpoint")) {
        pushToc(textOf(first(np, "text")), first(np, "content")?.getAttribute("src") || "", ncx.href, level);
        walkNp(np, level + 1);
      } };
      const map = first(doc, "navMap");
      if (map) walkNp(map, 0);
    }
    // Name each chapter after the first TOC entry that points into it.
    for (const t of book.toc) if (book.chapters[t.chapter] && !book.chapters[t.chapter].title) book.chapters[t.chapter].title = t.title;
    return finish(book);
  }

  /* ------------------------------------------------------------------- FB2 */
  function parseFb2(bytes) {
    const doc = parseXml(decodeText(bytes, declaredEncoding(bytes)));
    const urls = [];
    const binaries = {};
    for (const b of elems(doc, "binary")) binaries[b.getAttribute("id")] = b;
    const imgFor = (href) => {
      const id = (href || "").replace(/^#/, "");
      const bin = binaries[id];
      if (!bin || typeof atob === "undefined" || !URL.createObjectURL) return "";
      const type = bin.getAttribute("content-type") || "image/jpeg";
      if (!/^image\/(jpeg|png|gif|webp)$/.test(type)) return "";
      try {
        const raw = atob((bin.textContent || "").replace(/\s+/g, ""));
        const arr = new Uint8Array(raw.length);
        for (let i = 0; i < raw.length; i++) arr[i] = raw.charCodeAt(i);
        const u = URL.createObjectURL(new Blob([arr], { type }));
        urls.push(u);
        return u;
      } catch (_) { return ""; }
    };
    const hrefOf = (el) => el.getAttributeNS?.("http://www.w3.org/1999/xlink", "href") || el.getAttribute("l:href") || el.getAttribute("xlink:href") || el.getAttribute("href") || "";
    const info = first(doc, "title-info");
    const authors = info ? elems(info, "author").map((a) => ["first-name", "middle-name", "last-name"].map((n) => textOf(first(a, n))).filter(Boolean).join(" ") || textOf(first(a, "nickname"))).filter(Boolean) : [];
    const coverImg = info && first(first(info, "coverpage"), "image");
    const book = makeBook({ format: "fb2", title: textOf(first(info, "book-title")), authors, lang: textOf(first(info, "lang")).slice(0, 2).toLowerCase(), cover: coverImg ? imgFor(hrefOf(coverImg)) : "", urls });
    const resolve = (el, kind, href) => {
      if (kind === "img") { const u = imgFor(hrefOf(el)); return u ? { img: u } : null; }
      if (kind === "link" && href && href.startsWith("#")) return { link: "fb2" + href };
      return null;
    };
    const bodies = elems(doc, "body");
    for (const body of bodies) {
      const isNotes = /notes|comments/.test(body.getAttribute("name") || "");
      const sections = Array.from(body.children).filter((c) => local(c) === "section");
      const intro = Array.from(body.children).filter((c) => local(c) !== "section");
      if (intro.length && !isNotes) {
        const holder = doc.createElement("div");
        intro.forEach((n) => holder.append(n.cloneNode(true)));
        const r = blocksFrom(holder, { fb2: true, resolve });
        addChapter(book, "", r.blocks, r.anchors, null);
      }
      if (!sections.length && !intro.length) continue;
      for (const sec of sections) {
        const { blocks, anchors } = blocksFrom(sec, { fb2: true, resolve });
        const title = textOf(Array.from(sec.children).find((c) => local(c) === "title")) || (isNotes ? "Примечания" : "");
        const start = book.chapters.length;
        addChapter(book, title.slice(0, 160), blocks, {}, null);
        for (const [id, b] of Object.entries(anchors)) book.anchors[`fb2#${id}`] = [start + Math.floor(b / LIMITS.chapterBlocks), b % LIMITS.chapterBlocks];
        if (sec.getAttribute("id")) book.anchors[`fb2#${sec.getAttribute("id")}`] = [start, 0];
      }
    }
    return finish(book);
  }

  /* -------------------------------------------------------------- TXT, HTML */
  const HEADING = /^\s*((глава|часть|книга|том|раздел|chapter|part|book|volume|section)\s+([0-9ivxlcdm]+|[а-яa-z-]+)\b.{0,80}|[IVXLC]{1,7}\.?)\s*$/i;
  function parseTxt(bytes, title = "") {
    let text = decodeText(bytes).replace(/\r\n?/g, "\n");
    const start = text.search(/\*\*\* ?START OF (THE|THIS) PROJECT GUTENBERG[^\n]*\n/i);
    if (start >= 0) text = text.slice(text.indexOf("\n", start) + 1);
    const end = text.search(/\*\*\* ?END OF (THE|THIS) PROJECT GUTENBERG/i);
    if (end >= 0) text = text.slice(0, end);
    const paras = /\n[ \t]*\n/.test(text) ? text.split(/\n[ \t]*\n+/) : text.split("\n");
    const book = makeBook({ format: "txt", title });
    let chTitle = "", blocks = [];
    for (const p0 of paras) {
      const p = p0.replace(/\s*\n\s*/g, " ").trim();
      if (!p) continue;
      if (p.length < 90 && HEADING.test(p)) {
        if (blocks.length) addChapter(book, chTitle, blocks, {}, null);
        chTitle = p; blocks = [{ t: "h2", h: esc(p) }];
        continue;
      }
      blocks.push({ t: "p", h: esc(p) });
    }
    addChapter(book, chTitle, blocks, {}, null);
    return finish(book);
  }
  /** html: a string of HTML from a file, Project Gutenberg or Wikisource. */
  function parseHtml(html, title = "", format = "html") {
    if (typeof html !== "string") html = decodeText(html, (latin1(html.subarray(0, 2000)).match(/charset=["']?([\w-]+)/i) || [])[1]);
    const doc = parseXml(html, "text/html");
    const docTitle = textOf(first(doc, "title"));
    const body = first(doc, "body") || doc.documentElement;
    // Wikisource and Gutenberg pages carry navigation and editor notes: drop them.
    for (const sel of [".mw-editsection", ".noprint", ".ws-noexport", "#headerContainer", ".navbox", ".reference", ".mw-references-wrap", "#pg-header", "#pg-footer", "section.pg-boilerplate"]) {
      for (const el of Array.from(body.querySelectorAll ? body.querySelectorAll(sel) : [])) el.remove();
    }
    const { blocks, anchors } = blocksFrom(body, { resolve: (el, kind, href) => (kind === "link" && href && href.startsWith("#") ? { link: "html" + href } : null) });
    const book = makeBook({ format, title: title || docTitle });
    // Split at top-level headings so the table of contents is useful.
    let cur = [], curTitle = "", curAnchors = {}, offset = 0;
    const flush = () => {
      if (!cur.length) return;
      const start = book.chapters.length;
      addChapter(book, curTitle, cur, {}, null);
      for (const [id, b] of Object.entries(curAnchors)) book.anchors[`html#${id}`] = [start + Math.floor(b / LIMITS.chapterBlocks), b % LIMITS.chapterBlocks];
    };
    const byIndex = {};
    for (const [id, b] of Object.entries(anchors)) (byIndex[b] = byIndex[b] || []).push(id);
    blocks.forEach((b, i) => {
      if ((b.t === "h1" || b.t === "h2") && cur.length > 3) { flush(); cur = []; curAnchors = {}; offset = i; curTitle = plain(b.h).slice(0, 120); }
      else if ((b.t === "h1" || b.t === "h2") && !curTitle) curTitle = plain(b.h).slice(0, 120);
      for (const id of byIndex[i] || []) curAnchors[id] = i - offset;
      cur.push(b);
    });
    flush();
    return finish(book);
  }

  /* ----------------------------------------------------------------- entry */
  /** bytes: Uint8Array. Returns a book, or {format:"pdf", bytes} for PDF. Throws BookError with a message in Russian. */
  function parseBook(bytes, name = "", hint = "") {
    if (!(bytes instanceof Uint8Array)) bytes = new Uint8Array(bytes);
    if (bytes.length > LIMITS.upload) throw new BookError("Файл больше 100 МБ");
    if (!bytes.length) throw new BookError("Файл пустой");
    const kind = hint === "html" && !startsWith(bytes, "PK") && !startsWith(bytes, "%PDF") ? "html" : sniff(bytes, name);
    if (kind === "pdf") return { format: "pdf", bytes };
    if (kind === "zip" || kind === "fb2zip") {
      const { names, files } = unzip(bytes, (n) => n === "META-INF/container.xml" || n === "mimetype" || /\.fb2$/i.test(n));
      if (files["META-INF/container.xml"] || files.mimetype) return parseEpub(bytes);
      const fb2 = names.find((n) => /\.fb2$/i.test(n));
      if (fb2) return parseFb2(files[fb2]);
      throw new BookError("В архиве нет книги в формате EPUB или FB2");
    }
    if (kind === "fb2") return parseFb2(bytes);
    if (kind === "html") return parseHtml(bytes, "", "html");
    if (kind === "txt") return parseTxt(bytes, name.replace(/\.[^.]+$/, ""));
    throw new BookError("Этот формат не поддерживается. Подойдут EPUB, PDF, FB2, TXT и HTML");
  }
  const ACCEPT = ".epub,.pdf,.fb2,.fbz,.zip,.txt,.htm,.html,.xhtml,application/epub+zip,application/pdf,text/plain,text/html";

  const api = { LIMITS, BookError, sniff, decodeText, parseBook, parseEpub, parseFb2, parseTxt, parseHtml, blocksFrom, plain, ACCEPT, esc };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.LibraryFormats = api;
})(typeof self !== "undefined" ? self : this);
