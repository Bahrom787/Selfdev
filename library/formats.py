"""Book files -> one simple document for the reader (docs/library.md, section 4).

Document::

    {"title": str, "authors": [str], "lang": str, "kind": "epub"|"fb2"|"txt"|"html"|"pdf",
     "chapters": [{"title": str, "blocks": [{"t": "h"|"p"|"q"|"v"|"pre", "text": str}]}],
     "toc": [{"title": str, "chapter": int}]}

A position in the book is (chapter, block), so it does not depend on the font.

Safety: no scripts or styles survive, XML with DOCTYPE/ENTITY is refused,
archives are checked before anything is read, files are limited to 100 MB.
"""

import base64
import io
import json
import posixpath
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser

MAX_UPLOAD = 100 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_ENTRY_SIZE = 64 * 1024 * 1024
MAX_TOTAL = 300 * 1024 * 1024
CHUNK_BLOCKS = 120
MAX_IMAGE = 5 * 1024 * 1024  # one picture inside a book
MAX_IMAGES_TOTAL = 40 * 1024 * 1024  # all pictures of one book  # a long text without headings is cut into parts of this many paragraphs

EXTENSIONS = ["epub", "pdf", "fb2", "zip", "txt", "html", "htm"]


class BookFormatError(ValueError):
    """The file cannot be opened as a book; the message can be shown as is."""


# --------------------------------------------------------------------- XML

def parse_xml(raw):
    """Parse XML that comes from a book or a feed. DOCTYPE and ENTITY are refused."""
    if isinstance(raw, bytes):
        head = raw[:4096].decode("ascii", errors="ignore")
        match = re.search(r'encoding=["\']([A-Za-z0-9_.-]+)["\']', head)
        encoding = match.group(1) if match else "utf-8"
        try:
            text = raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            text = raw.decode("utf-8", errors="replace")
    else:
        text = raw or ""
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.IGNORECASE):
        raise BookFormatError("Файл содержит небезопасные XML-объявления (DOCTYPE/ENTITY) и не будет открыт")
    text = re.sub(r"^﻿?\s*<\?xml[^>]*\?>", "", text, count=1)
    try:
        return ET.fromstring(text)
    except ET.ParseError as error:
        raise BookFormatError(f"Файл повреждён: {error}") from None


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _text(el):
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


# ------------------------------------------------------------------ archives

def check_zip(zf):
    """Refuse zip bombs and archives with too many files."""
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise BookFormatError(f"В архиве слишком много файлов (больше {MAX_ENTRIES})")
    total = 0
    for info in infos:
        if info.file_size > MAX_ENTRY_SIZE:
            raise BookFormatError("Файл внутри архива слишком большой (больше 64 МБ)")
        total += info.file_size
        if total > MAX_TOTAL:
            raise BookFormatError("Архив после распаковки больше 300 МБ")
    return infos


def _read_member(zf, name):
    """Read one archive member, never more than its declared size."""
    info = zf.getinfo(name)
    with zf.open(info) as f:
        data = f.read(min(info.file_size, MAX_ENTRY_SIZE) + 1)
    if len(data) > info.file_size or len(data) > MAX_ENTRY_SIZE:
        raise BookFormatError("Архив повреждён: размер файла не совпадает с заявленным")
    return data


def _open_zip(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise BookFormatError("Архив повреждён") from None
    check_zip(zf)
    return zf


# -------------------------------------------------------------- HTML -> blocks

_BLOCK_TAGS = {"p": "p", "div": "p", "li": "p", "dd": "p", "dt": "p", "td": "p", "figcaption": "p",
               "h1": "h", "h2": "h", "h3": "h", "h4": "h", "h5": "h", "h6": "h",
               "blockquote": "q", "pre": "pre", "section": "p", "article": "p", "tr": "p", "caption": "p"}
_SKIP = {"script", "style", "head", "noscript", "template", "svg", "math", "iframe", "object", "embed",
         "form", "button", "select", "textarea"}


def image_kind(data):
    """'png' | 'jpeg' | 'gif' | 'webp' by content, else None (SVG and anything else are not shown)."""
    if not isinstance(data, (bytes, bytearray)):
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


class _ImageBudget:
    """Pictures of one book: each up to MAX_IMAGE, all together up to MAX_IMAGES_TOTAL, bitmaps only."""

    def __init__(self):
        self.used = 0
        self.seen = {}

    def take(self, key, read):
        if key in self.seen:
            return self.seen[key]
        data = None
        try:
            data = read()
        except (BookFormatError, KeyError, ValueError, OSError):
            data = None
        if not data or len(data) > MAX_IMAGE or self.used + len(data) > MAX_IMAGES_TOTAL or not image_kind(data):
            data = None
        else:
            self.used += len(data)
        self.seen[key] = data
        return data


class _Blocks(HTMLParser):
    """Turn (X)HTML into text blocks. Only text and pictures from the book itself are kept:
    no tags, scripts, styles or links. ``load_image(src)`` returns picture bytes or None."""

    def __init__(self, load_image=None):
        super().__init__(convert_charrefs=True)
        self.load_image = load_image
        self.blocks = []
        self.buf = []
        self.kind = []  # stack of open block kinds
        self.skip = 0
        self.title = ""
        self._in_title = False
        self.anchors = {}  # id attribute -> block index (for TOC fragments)
        self.poem = 0

    def _flush(self):
        text = "".join(self.buf)
        self.buf = []
        kind = self.kind[-1][0] if self.kind else "p"
        if kind == "pre":
            text = text.strip("\n")
            if text.strip():
                self.blocks.append({"t": "pre", "text": text})
            return
        text = re.sub(r"[ \t\r\f\v]+", " ", text)
        text = re.sub(r" *\n *", "\n", text).strip()
        if not text:
            return
        if self.poem and kind == "p":
            kind = "v"
        self.blocks.append({"t": kind, "text": text})

    def _image(self, src, alt):
        data = self.load_image(src) if self.load_image and src and not re.match(r"^[a-z][a-z0-9+.-]*:", src, re.I) \
            else None
        if data:
            self._flush()
            self.blocks.append({"t": "img", "text": alt[:300], "data": data})
        elif alt and len(alt) > 2:
            self.buf.append(f"[{alt}]")

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "image" and self.load_image:  # <svg><image xlink:href="cover.jpg"/></svg>
            attrs = dict(attrs)
            self._image(attrs.get("xlink:href") or attrs.get("href") or "", "")
            return
        if tag in _SKIP:
            self.skip += 1
            return
        if tag == "title":
            self._in_title = True
            return
        if self.skip:
            return
        attrs = dict(attrs)
        if attrs.get("id"):
            self.anchors.setdefault(attrs["id"], len(self.blocks) + (1 if "".join(self.buf).strip() else 0))
        cls = (attrs.get("class") or "").lower()
        if tag in _BLOCK_TAGS:
            self._flush()
            kind = _BLOCK_TAGS[tag]
            if self.kind and self.kind[-1][0] in ("q", "pre", "h"):
                kind = self.kind[-1][0]  # a paragraph inside a quote stays a quote
            poem = any(word in cls for word in ("poem", "stanza", "verse"))
            self.poem += poem
            self.kind.append((kind, poem))
            return
        if tag == "br":
            self.buf.append("\n")
        elif tag == "img":
            self._image((attrs.get("src") or "").strip(), (attrs.get("alt") or "").strip())
        elif tag == "hr":
            self._flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP:
            if self.skip:
                self.skip -= 1
            return
        if tag == "title":
            self._in_title = False
            return
        if self.skip:
            return
        if tag in _BLOCK_TAGS:
            self._flush()
            if self.kind:
                _, poem = self.kind.pop()
                self.poem -= poem

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self.skip:
            return
        self.buf.append(data)

    def close(self):
        super().close()
        self._flush()


def html_blocks(text, load_image=None):
    """Sanitized blocks, the <title> and anchor positions from an HTML string.

    Pictures become {"t": "img", "text": alt, "data": bytes} only when ``load_image`` finds them
    inside the book; links to other sites are never fetched."""
    parser = _Blocks(load_image)
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # very broken markup: keep what was read
        parser._flush()
    # Mark lines of poems (paragraphs with line breaks that are short) as verse.
    for block in parser.blocks:
        if block["t"] == "p" and "\n" in block["text"]:
            lines = block["text"].split("\n")
            if len(lines) >= 2 and max(len(l) for l in lines) < 70:
                block["t"] = "v"
    return parser.blocks, re.sub(r"\s+", " ", parser.title).strip(), parser.anchors


def _decode_text(data):
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    for encoding in ("utf-8", "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _document(title, authors, lang, kind, chapters, toc=None, cover=None):
    chapters = [c for c in chapters if c["blocks"]]
    if not chapters:
        raise BookFormatError("В файле не нашлось текста")
    for i, chapter in enumerate(chapters):
        if not chapter.get("title"):
            heading = next((b["text"] for b in chapter["blocks"][:3] if b["t"] == "h"), "")
            chapter["title"] = heading[:120] or f"Часть {i + 1}"
    if toc is None:
        toc = [{"title": c["title"], "chapter": i} for i, c in enumerate(chapters)]
    from library.catalog import normalize_lang  # catalog imports this module

    return {"title": (title or "").strip() or "Без названия", "authors": [a for a in authors if a],
            "cover": cover if image_kind(cover) else None,
            "lang": normalize_lang(lang), "kind": kind, "chapters": chapters, "toc": toc}


def _chunk(blocks, title_prefix="Часть"):
    """Split a long list of blocks into chapters, at headings when there are some."""
    chapters, current = [], []
    heads = sum(1 for b in blocks if b["t"] == "h")
    for block in blocks:
        if heads >= 2 and block["t"] == "h" and current:
            chapters.append(current)
            current = []
        elif heads < 2 and len(current) >= CHUNK_BLOCKS:
            chapters.append(current)
            current = []
        current.append(block)
    if current:
        chapters.append(current)
    out = []
    for i, part in enumerate(chapters):
        heading = part[0]["text"][:120] if part[0]["t"] == "h" else f"{title_prefix} {i + 1}"
        out.append({"title": heading, "blocks": part})
    return out


# ----------------------------------------------------------------- formats

def parse_html(data, name=""):
    text = data if isinstance(data, str) else _decode_text(data)
    blocks, title, _ = html_blocks(text)
    return _document(title or _stem(name), [], "", "html", _chunk(blocks))


def parse_wikisource_json(data):
    try:
        payload = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        parsed = payload["parse"]
        html_text = parsed["text"]["*"] if isinstance(parsed["text"], dict) else parsed["text"]
    except (ValueError, KeyError, TypeError):
        raise BookFormatError("Викитека вернула неожиданный ответ") from None
    blocks, _, _ = html_blocks(html_text)
    # Drop navigation leftovers of Wikisource templates (very short lines with arrows).
    blocks = [b for b in blocks if not re.fullmatch(r"[←→<>|·\s]*", b["text"])]
    return _document(parsed.get("title", ""), [], "", "html", _chunk(blocks))


_GUTENBERG_START = re.compile(r"^\*\*\*\s*START OF (THE|THIS) PROJECT GUTENBERG.*$", re.I | re.M)
_GUTENBERG_END = re.compile(r"^\*\*\*\s*END OF (THE|THIS) PROJECT GUTENBERG.*$", re.I | re.M)
_ROMAN = r"[IVXLCDM]+"
_HEADING = re.compile(
    rf"^(?:(?:глава|chapter|часть|part|книга|book|раздел|act|акт|letter|письмо)\s+(?:[0-9]+|{_ROMAN}|[a-zа-яё-]+)\b.{{0,60}}"
    rf"|{_ROMAN}\.?|[0-9]{{1,3}}\.?|(?:пролог|эпилог|prologue|epilogue|preface|предисловие|введение|introduction|"
    rf"conclusion|заключение)\b.{{0,40}})$",
    re.IGNORECASE,
)


def strip_gutenberg(text):
    start = _GUTENBERG_START.search(text)
    if start:
        text = text[start.end():]
    end = _GUTENBERG_END.search(text)
    if end:
        text = text[:end.start()]
    return text


def parse_txt(data, name=""):
    text = data if isinstance(data, str) else _decode_text(data)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    title, authors = _stem(name), []
    head = text[:5000]
    text = strip_gutenberg(text)
    m = re.search(r"^Title:\s*(.+)$", head, re.M)
    if m:
        title = m.group(1).strip()
    m = re.search(r"^Author:\s*(.+)$", head, re.M)
    if m:
        authors = [m.group(1).strip()]
    if "\n\n" in text.strip():
        raw_paragraphs = re.split(r"\n\s*\n", text)
    else:
        raw_paragraphs = text.split("\n")
    blocks = []
    for para in raw_paragraphs:
        lines = [l.rstrip() for l in para.split("\n") if l.strip()]
        if not lines:
            continue
        joined = " ".join(l.strip() for l in lines)
        if len(lines) == 1 and len(joined) <= 80 and _HEADING.match(joined.strip()):
            blocks.append({"t": "h", "text": joined.strip()})
        elif len(lines) >= 2 and all(len(l) < 60 for l in lines) and any(l.startswith(" ") for l in lines):
            blocks.append({"t": "v", "text": "\n".join(l.strip() for l in lines)})
        else:
            blocks.append({"t": "p", "text": joined})
    if not blocks:
        raise BookFormatError("В файле не нашлось текста")
    return _document(title, authors, "", "txt", _chunk(blocks))


def parse_fb2(data, name=""):
    if isinstance(data, str):
        data = data.encode("utf-8")
    root = parse_xml(data)
    if _local(root.tag) != "FictionBook":
        raise BookFormatError("Файл не похож на FB2")
    title, authors, lang = _stem(name), [], ""
    for el in root.iter():
        tag = _local(el.tag)
        if tag == "title-info":
            for child in el:
                ctag = _local(child.tag)
                if ctag == "book-title":
                    title = _text(child) or title
                elif ctag == "author":
                    parts = {_local(p.tag): _text(p) for p in child}
                    full = " ".join(x for x in (parts.get("first-name"), parts.get("middle-name"),
                                                parts.get("last-name")) if x) or parts.get("nickname", "")
                    if full:
                        authors.append(full)
                elif ctag == "lang":
                    lang = _text(child).lower()[:2]
            break
    binaries = {el.get("id"): el for el in root if _local(el.tag) == "binary" and el.get("id")}
    images = _ImageBudget()

    def load_binary(el):
        href = next((v for k, v in el.attrib.items() if _local(k) == "href"), "")
        if not href.startswith("#") or href[1:] not in binaries:
            return None
        node = binaries[href[1:]]

        def read():
            text = re.sub(r"\s+", "", node.text or "")
            if len(text) > MAX_IMAGE * 4 // 3 + 4:
                return None
            return base64.b64decode(text, validate=False)
        return images.take(href, read)

    cover = None
    for el in root.iter():
        if _local(el.tag) == "coverpage":
            image = next((i for i in el if _local(i.tag) == "image"), None)
            cover = load_binary(image) if image is not None else None
            break
    bodies = [el for el in root if _local(el.tag) == "body"]
    main = next((b for b in bodies if b.get("name") not in ("notes", "comments")), bodies[0] if bodies else None)
    if main is None:
        raise BookFormatError("В FB2 нет текста книги")

    def blocks_of(el, out, kind="p"):
        for child in el:
            tag = _local(child.tag)
            if tag == "title":
                text = " ".join(_text(p) for p in child if _text(p)) or _text(child)
                if text:
                    out.append({"t": "h", "text": text})
            elif tag in ("p", "subtitle", "text-author"):
                text = _text(child)
                if text:
                    out.append({"t": "h" if tag == "subtitle" else kind, "text": text})
            elif tag == "poem":
                for part in child:
                    ptag = _local(part.tag)
                    if ptag == "title":
                        text = _text(part)
                        if text:
                            out.append({"t": "h", "text": text})
                    elif ptag == "stanza":
                        lines = [_text(v) for v in part if _local(v.tag) == "v" and _text(v)]
                        if lines:
                            out.append({"t": "v", "text": "\n".join(lines)})
                    elif ptag in ("text-author", "epigraph"):
                        text = _text(part)
                        if text:
                            out.append({"t": "q", "text": text})
            elif tag in ("cite", "epigraph", "annotation"):
                blocks_of(child, out, "q")
            elif tag == "section":
                blocks_of(child, out, kind)
            elif tag == "table":
                text = _text(child)
                if text:
                    out.append({"t": "p", "text": text})
            elif tag == "image":
                data = load_binary(child)
                if data:
                    out.append({"t": "img", "text": (child.get("alt") or child.get("title") or "")[:300],
                                "data": data})
            elif tag == "empty-line":
                continue
            else:
                text = _text(child)
                if text:
                    out.append({"t": kind, "text": text})
        return out

    sections = [s for s in main if _local(s.tag) == "section"]
    chapters = []
    intro = []
    for child in main:
        if _local(child.tag) in ("title", "epigraph"):
            blocks_of_root = blocks_of(_wrap(child), [])
            intro.extend(blocks_of_root)
    if intro:
        chapters.append({"title": "", "blocks": intro})
    for section in sections or [main]:
        heading = next((_text(c) for c in section if _local(c.tag) == "title"), "")
        chapters.append({"title": heading[:120], "blocks": blocks_of(section, [])})
    if len(chapters) > 1 and chapters[0]["blocks"] and all(b["t"] == "h" for b in chapters[0]["blocks"]):
        chapters.pop(0)  # the book title repeated before the first section
    return _document(title, authors, lang, "fb2", chapters, cover=cover)


def _wrap(el):
    holder = ET.Element("holder")
    holder.append(el)
    return holder


def parse_epub(data, name=""):
    zf = _open_zip(data)
    names = set(zf.namelist())
    if "META-INF/container.xml" not in names:
        raise BookFormatError("EPUB повреждён: нет META-INF/container.xml")
    container = parse_xml(_read_member(zf, "META-INF/container.xml"))
    rootfile = next((el.get("full-path") for el in container.iter() if _local(el.tag) == "rootfile"), None)
    if not rootfile or rootfile not in names:
        raise BookFormatError("EPUB повреждён: не найдено описание книги (OPF)")
    opf = parse_xml(_read_member(zf, rootfile))
    base = posixpath.dirname(rootfile)

    def resolve(href, rel_base=base):
        path = urllib.parse.unquote(href.split("#", 1)[0])
        return posixpath.normpath(posixpath.join(rel_base, path)) if path else ""

    title, authors, lang = _stem(name), [], ""
    manifest, spine, toc_id, nav_href, cover_id = {}, [], None, None, None
    for el in opf.iter():
        tag = _local(el.tag)
        if tag == "meta" and el.get("name") == "cover" and el.get("content"):
            cover_id = el.get("content")
        if tag == "title" and title == _stem(name) and _text(el):
            title = _text(el)
        elif tag == "creator" and _text(el):
            authors.append(_text(el))
        elif tag == "language" and not lang:
            lang = _text(el).lower()[:2]
        elif tag == "item":
            manifest[el.get("id")] = (el.get("href") or "", el.get("media-type") or "", el.get("properties") or "")
            if "nav" in (el.get("properties") or "").split():
                nav_href = el.get("href")
            if "cover-image" in (el.get("properties") or "").split():
                cover_id = el.get("id")
        elif tag == "spine":
            toc_id = el.get("toc")
        elif tag == "itemref" and el.get("linear") != "no":
            spine.append(el.get("idref"))

    images = _ImageBudget()

    def image_loader(chapter_dir):
        def load(src):
            path = resolve(src, chapter_dir)
            if path not in names or zf.getinfo(path).file_size > MAX_IMAGE:
                return None
            return images.take(path, lambda: _read_member(zf, path))
        return load

    chapters, path_to_chapter = [], {}
    for idref in spine:
        if idref not in manifest:
            continue
        href, media, _ = manifest[idref]
        path = resolve(href)
        if path not in names or "html" not in media and not path.endswith((".xhtml", ".html", ".htm")):
            continue
        blocks, page_title, anchors = html_blocks(_decode_text(_read_member(zf, path)),
                                                  image_loader(posixpath.dirname(path)))
        if not blocks:
            continue
        path_to_chapter[path] = (len(chapters), anchors)
        heading = next((b["text"] for b in blocks[:3] if b["t"] == "h"), "") or page_title
        chapters.append({"title": heading[:120], "blocks": blocks})

    # Table of contents: EPUB 3 nav document, else EPUB 2 NCX.
    entries = []
    if nav_href and resolve(nav_href) in names:
        nav_path = resolve(nav_href)
        entries = _nav_entries(_decode_text(_read_member(zf, nav_path)), posixpath.dirname(nav_path), resolve)
    if not entries and toc_id in manifest and resolve(manifest[toc_id][0]) in names:
        ncx_path = resolve(manifest[toc_id][0])
        ncx = parse_xml(_read_member(zf, ncx_path))
        for point in ncx.iter():
            if _local(point.tag) != "navPoint":
                continue
            label = next((_text(l) for l in point.iter() if _local(l.tag) == "text"), "")
            content = next((c.get("src") for c in point if _local(c.tag) == "content"), None)
            if content:
                entries.append((label, resolve(content, posixpath.dirname(ncx_path)),
                                content.split("#", 1)[1] if "#" in content else ""))
    toc = []
    for label, path, fragment in entries:
        if path in path_to_chapter:
            chapter, anchors = path_to_chapter[path]
            item = {"title": label or chapters[chapter]["title"], "chapter": chapter}
            if fragment and anchors.get(fragment):
                item["block"] = min(anchors[fragment], len(chapters[chapter]["blocks"]) - 1)
            toc.append(item)
            if not fragment and label and chapters[chapter]["title"].startswith("Часть "):
                chapters[chapter]["title"] = label[:120]
    for path, (chapter, _) in path_to_chapter.items():
        named = next((t["title"] for t in toc if t["chapter"] == chapter and "block" not in t), None)
        if named and not chapters[chapter]["title"]:
            chapters[chapter]["title"] = named[:120]
    cover = None
    if cover_id in manifest:
        cover = image_loader(base)(manifest[cover_id][0])
    if cover is None:  # many books show the cover as the first picture of the first page
        first = chapters[0]["blocks"][0] if chapters and chapters[0]["blocks"] else {}
        cover = first.get("data") if first.get("t") == "img" else None
    doc = _document(title, authors, lang, "epub", chapters, toc or None, cover)
    return doc


class _NavLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_toc = 0
        self.depth = 0
        self.links = []
        self.href = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav":
            self.depth += 1
            kind = attrs.get("epub:type") or attrs.get("role") or ""
            if "toc" in kind or (not self.links and self.in_toc == 0 and "landmarks" not in kind
                                 and "page-list" not in kind):
                self.in_toc = self.depth
        elif tag == "a" and self.in_toc and attrs.get("href"):
            self.href = attrs["href"]
            self.label = []

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.links.append((re.sub(r"\s+", " ", "".join(self.label)).strip(), self.href))
            self.href = None
        elif tag == "nav":
            if self.in_toc == self.depth:
                self.in_toc = 0
            self.depth -= 1

    def handle_data(self, data):
        if self.href is not None:
            self.label.append(data)


def _nav_entries(text, nav_dir, resolve):
    parser = _NavLinks()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        pass
    out = []
    for label, href in parser.links:
        if re.match(r"^[a-z]+:", href):
            continue  # external links are not followed
        out.append((label, resolve(href, nav_dir), href.split("#", 1)[1] if "#" in href else ""))
    return out


def parse_pdf(data, name=""):
    try:
        from pypdf import PdfReader  # optional, pure Python
    except ImportError:
        raise BookFormatError("Для чтения PDF внутри приложения нужен пакет pypdf. "
                              "Файл можно открыть в системном просмотрщике.") from None
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                raise BookFormatError("PDF защищён паролем") from None
        chapters = []
        for number, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""
            paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
            blocks = [{"t": "p", "text": p} for p in paragraphs if p]
            if not blocks:
                blocks = [{"t": "p", "text": "(на этой странице нет текста — возможно, это скан или рисунок)"}]
            chapters.append({"title": f"Стр. {number}", "blocks": blocks})
        meta = reader.metadata or {}
        title = (getattr(meta, "title", None) or "").strip() or _stem(name)
        author = (getattr(meta, "author", None) or "").strip()
    except BookFormatError:
        raise
    except Exception as error:
        raise BookFormatError(f"PDF не читается: {error}. Его можно открыть в системном просмотрщике.") from None
    if all(c["blocks"][0]["text"].startswith("(на этой странице нет текста") for c in chapters):
        raise BookFormatError("В PDF нет текстового слоя (это скан). Откройте его в системном просмотрщике.")
    doc = _document(title, [author] if author else [], "", "pdf", chapters)
    doc["toc"] = [{"title": c["title"], "chapter": i} for i, c in enumerate(doc["chapters"])][:: max(1, len(doc["chapters"]) // 60)]
    return doc


# ------------------------------------------------------------------ dispatch

def _stem(name):
    base = posixpath.basename((name or "").replace("\\", "/"))
    for ext in (".fb2.zip", ".epub", ".pdf", ".fb2", ".zip", ".txt", ".html", ".htm"):
        if base.lower().endswith(ext):
            return base[: -len(ext)]
    return base


def detect_kind(data, name=""):
    """'epub' | 'fb2' | 'fb2zip' | 'pdf' | 'html' | 'txt' | 'wikisource' from the content itself."""
    if data[:2] == b"PK":
        try:
            zf = _open_zip(data)
        except BookFormatError:
            raise
        names = zf.namelist()
        if "META-INF/container.xml" in names or "mimetype" in names:
            return "epub"
        if any(n.lower().endswith(".fb2") for n in names):
            return "fb2zip"
        raise BookFormatError("Архив не похож на книгу: внутри нет EPUB или FB2")
    if data[:5] == b"%PDF-" or data[:1024].lstrip().startswith(b"%PDF-"):
        return "pdf"
    head = data[:4096]
    sample = _decode_text(head) if head else ""
    if b"\x00" in head[:1024] and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise BookFormatError("Файл не похож на книгу (двоичные данные неизвестного вида)")
    if "<FictionBook" in sample:
        return "fb2"
    stripped = sample.lstrip()
    if stripped.startswith("{") and '"parse"' in sample:
        return "wikisource"
    low = stripped[:2000].lower()
    if low.startswith(("<!doctype html", "<html", "<?xml")) or "<body" in low or re.search(r"<(p|div|h[1-6])[\s>]", low):
        return "html"
    return "txt"


def parse_document(data, name=""):
    """Bytes of any supported book file -> document. Raises BookFormatError."""
    if not data:
        raise BookFormatError("Файл пустой")
    if len(data) > MAX_UPLOAD:
        raise BookFormatError("Файл больше 100 МБ")
    kind = detect_kind(data, name)
    if kind == "epub":
        return parse_epub(data, name)
    if kind == "fb2zip":
        zf = _open_zip(data)
        inner = next(n for n in zf.namelist() if n.lower().endswith(".fb2"))
        return parse_fb2(_read_member(zf, inner), inner)
    if kind == "fb2":
        return parse_fb2(data, name)
    if kind == "pdf":
        return parse_pdf(data, name)
    if kind == "wikisource":
        return parse_wikisource_json(data)
    if kind == "html":
        return parse_html(data, name)
    return parse_txt(data, name)


def file_kind(data):
    """The stored format name for a file: epub, fb2, pdf, html or txt."""
    kind = detect_kind(data)
    return {"fb2zip": "fb2", "wikisource": "html"}.get(kind, kind)


def counts(doc):
    """Number of blocks in each chapter (used for progress)."""
    return [len(c["blocks"]) for c in doc["chapters"]]


def search(doc, query, limit=200):
    """Find text inside the book: [{"chapter", "block", "snippet"}]."""
    query = (query or "").strip().lower()
    if len(query) < 2:
        return []
    found = []
    for ci, chapter in enumerate(doc["chapters"]):
        for bi, block in enumerate(chapter["blocks"]):
            text = block["text"]
            pos = text.lower().find(query)
            if pos >= 0:
                start = max(0, pos - 50)
                snippet = ("…" if start else "") + text[start:pos + len(query) + 70].replace("\n", " ")
                found.append({"chapter": ci, "block": bi, "snippet": snippet + ("…" if pos + len(query) + 70 < len(text) else "")})
                if len(found) >= limit:
                    return found
    return found
