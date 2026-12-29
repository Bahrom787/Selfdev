"""One catalog from five free sources (docs/library.md, section 2).

* ``normalize_*`` turn each source's raw answer into catalog records.
* ``*_url`` build the request for a search, a category and a page.
* ``merge`` glues duplicates (same ISBN, or same title key + author + language).
* ``search`` asks the chosen sources in parallel and returns merged records,
  which sources have another page and the error of each source that failed.

No API keys are used anywhere.
"""

import html
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

from library import categories as cats, net
from library.formats import BookFormatError, parse_xml

SOURCES = ["gutenberg", "openlibrary", "google", "wikisource", "standardebooks"]
SOURCE_LABELS = {
    "gutenberg": "Project Gutenberg",
    "openlibrary": "Open Library",
    "google": "Google Books",
    "wikisource": "Викитека / Wikisource",
    "standardebooks": "Standard Ebooks",
    "local": "Мой файл",
}
ACCESS = ["full", "partial", "borrow", "none"]
ACCESS_LABELS = {
    "full": "Полностью доступна",
    "partial": "Частично",
    "borrow": "Можно взять на время",
    "none": "Недоступна для чтения",
}
ACCESS_RANK = {"full": 3, "partial": 2, "borrow": 1, "none": 0}
SOURCE_RANK = {"local": -1, "gutenberg": 0, "standardebooks": 1, "wikisource": 2, "openlibrary": 3, "google": 4}
FORMATS = ["epub", "fb2", "txt", "html", "pdf"]
PAGE_SIZE = 20

LANGUAGE_LABELS = {
    "ru": "Русский", "en": "English", "uz": "Oʻzbekcha", "de": "Deutsch", "fr": "Français",
    "es": "Español", "it": "Italiano", "uk": "Українська", "pt": "Português", "pl": "Polski",
    "tr": "Türkçe", "zh": "中文", "ja": "日本語", "ar": "العربية", "kk": "Қазақша", "la": "Latina",
    "nl": "Nederlands", "fi": "Suomi", "sv": "Svenska", "el": "Ελληνικά",
}

_MARC = {
    "eng": "en", "rus": "ru", "uzb": "uz", "ger": "de", "deu": "de", "fre": "fr", "fra": "fr", "spa": "es",
    "ita": "it", "ukr": "uk", "por": "pt", "chi": "zh", "zho": "zh", "jpn": "ja", "ara": "ar", "tur": "tr",
    "pol": "pl", "dut": "nl", "nld": "nl", "swe": "sv", "lat": "la", "gre": "el", "ell": "el", "grc": "el",
    "heb": "he", "kaz": "kk", "tat": "tt", "bel": "be", "cze": "cs", "ces": "cs", "fin": "fi", "dan": "da",
    "nor": "no", "hun": "hu", "rum": "ro", "ron": "ro", "bul": "bg", "srp": "sr", "hrv": "hr", "per": "fa",
    "fas": "fa", "hin": "hi", "kor": "ko", "vie": "vi", "est": "et", "lav": "lv", "lit": "lt", "arm": "hy",
    "hye": "hy", "geo": "ka", "kat": "ka", "aze": "az", "kir": "ky", "tgk": "tg", "tuk": "tk", "epo": "eo",
    "esp": "eo", "ind": "id", "may": "ms", "msa": "ms", "tha": "th", "wel": "cy", "cym": "cy", "gle": "ga",
    "ice": "is", "isl": "is", "slo": "sk", "slk": "sk", "slv": "sl", "mac": "mk", "mkd": "mk", "alb": "sq",
    "sqi": "sq", "cat": "ca", "baq": "eu", "eus": "eu", "glg": "gl", "san": "sa", "yid": "yi", "afr": "af",
}
_TO_MARC = {}
for _code, _two in _MARC.items():  # first code wins: the one Open Library uses ("ger", "fre", "chi")
    _TO_MARC.setdefault(_two, _code)
WIKISOURCE_LANGS = {"ru", "en", "uk", "de", "fr", "es", "it", "pl", "pt", "la", "zh", "ja", "ar", "tr", "fi",
                    "sv", "nl", "el", "he", "fa", "hy", "be", "cs"}

# Network access goes through these names so tests can replace them.
fetch_json = net.get_json
fetch_text = net.get_text


# ------------------------------------------------------------------ helpers

def normalize_lang(code):
    """'eng' -> 'en', 'en-GB' -> 'en', 'RU' -> 'ru', unknown -> ''."""
    if not isinstance(code, str):
        return ""
    code = code.strip().lower().replace("_", "-").split("-")[0]
    if len(code) == 2 and code.isalpha():
        return code
    return _MARC.get(code, "")


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("br", "p", "div", "li"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def plain_text(value, limit=3000):
    """HTML or plain text -> one clean line of text without tags."""
    if not value:
        return ""
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    value = str(value)
    if "<" in value:
        parser = _TextOnly()
        try:
            parser.feed(value)
            parser.close()
            value = "".join(parser.parts)
        except Exception:
            value = re.sub(r"<[^>]*>", " ", value)
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        value = value[:limit].rsplit(" ", 1)[0] + "…"
    return value


def _https(url):
    if isinstance(url, str) and url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url if isinstance(url, str) else ""


def _year(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    match = re.search(r"\d{3,4}", str(value or ""))
    return int(match.group()) if match else None


def _clean_isbn(values):
    out = []
    for value in values or []:
        digits = re.sub(r"[^0-9Xx]", "", str(value)).upper()
        if len(digits) in (10, 13) and digits not in out:
            out.append(digits)
    return out[:20]


def record(**fields):
    """A catalog record with every field from the spec."""
    rec = {
        "id": "", "title": "", "authors": [], "lang": "", "source": "", "source_url": "", "cover": "",
        "description": "", "subjects": [], "categories": [], "year": None, "isbn": [], "access": "none",
        "formats": {}, "read_url": "", "mature": False, "popularity": 0, "sources": [],
    }
    rec.update(fields)
    rec["title"] = plain_text(rec["title"], 300) or "Без названия"
    rec["authors"] = [plain_text(a, 200) for a in rec["authors"] if a][:6]
    rec["subjects"] = [plain_text(s, 120) for s in rec["subjects"] if s][:20]
    if not rec["categories"]:
        rec["categories"] = cats.classify(rec["subjects"])
    rec["mature"] = bool(rec["mature"] or cats.is_mature(rec["subjects"]))
    if not rec["sources"]:
        rec["sources"] = [{"source": rec["source"], "id": rec["id"], "url": rec["source_url"],
                           "access": rec["access"]}]
    return rec


def _flip_name(name):
    """'Austen, Jane' -> 'Jane Austen'; 'Tolstoy, Leo, graf' -> 'Leo Tolstoy'."""
    name = re.sub(r"\s*\([^)]*\)", "", name or "").strip()
    parts = [p.strip() for p in name.split(",") if p.strip()]
    titles = {"of", "the", "emperor", "king", "queen", "saint", "st.", "graf", "count", "countess", "baron",
              "sir", "lord", "lady", "pope", "prince", "princess", "duke", "jr.", "sr."}
    if len(parts) >= 2 and len(parts[1].split()) <= 3 and not any(w.lower() in titles for w in parts[1].split()):
        return f"{parts[1]} {parts[0]}"
    return parts[0] if parts else name


# ---------------------------------------------------------------- Gutendex

def gutendex_url(query="", page=1, category=None, languages=(), sort=None):
    params = {"page": max(1, int(page))}
    if query:
        params["search"] = query
    langs = [l for l in languages if len(l) == 2]
    if langs:
        params["languages"] = ",".join(langs)
    topic = cats.BY_ID[category]["gutendex"] if category in cats.BY_ID else None
    if topic:
        params["topic"] = topic
    if sort == "new":
        params["sort"] = "descending"
    return "https://gutendex.com/books/?" + urllib.parse.urlencode(params)


def normalize_gutendex(raw):
    out = []
    for item in (raw or {}).get("results", []) or []:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        if item.get("media_type") not in (None, "Text"):
            continue
        formats = {}
        cover = ""
        files = item.get("formats") or {}
        for mime, url in files.items():
            if not isinstance(url, str) or url.endswith(".zip"):
                continue
            url = _https(url)
            if mime.startswith("application/epub+zip"):
                formats.setdefault("epub", url)
            elif mime.startswith("text/plain"):
                if "utf-8" in mime or "txt" not in formats:
                    formats["txt"] = url
            elif mime.startswith("text/html"):
                formats.setdefault("html", url)
            elif mime.startswith("image/jpeg"):
                cover = url
        gid = str(item["id"])
        subjects = list(item.get("subjects") or []) + list(item.get("bookshelves") or [])
        langs = item.get("languages") or []
        source_url = f"https://www.gutenberg.org/ebooks/{gid}"
        found = cats.classify(subjects)
        if "fiction" in found and "classics" not in found:
            found.append("classics")  # Gutenberg fiction is public-domain classics
        out.append(record(
            id=f"gutenberg:{gid}", title=item.get("title"),
            authors=[_flip_name(a.get("name", "")) for a in item.get("authors") or [] if isinstance(a, dict)],
            lang=normalize_lang(langs[0]) if langs else "", source="gutenberg", source_url=source_url,
            cover=cover, description=plain_text(item.get("summaries") or ""), subjects=subjects,
            categories=found, year=None, isbn=[], access="full", formats=formats,
            read_url=formats.get("html") or source_url, popularity=int(item.get("download_count") or 0),
        ))
    return out


# ------------------------------------------------------------ Open Library

OL_FIELDS = ("key,title,author_name,language,cover_i,first_publish_year,isbn,subject,ebook_access,ia,"
             "edition_count,readinglog_count,first_sentence")


def openlibrary_url(query="", page=1, category=None, languages=(), sort=None):
    parts = []
    if query:
        parts.append(query)
    if category in cats.BY_ID:
        parts.append(cats.BY_ID[category]["openlibrary"])
    codes = [_TO_MARC[l] for l in languages if l in _TO_MARC][:4]
    if not parts:
        return None
    if codes:
        parts.append("(" + " OR ".join(f"language:{c}" for c in codes) + ")")
    params = {"q": " ".join(parts), "page": max(1, int(page)), "limit": PAGE_SIZE, "fields": OL_FIELDS}
    if sort == "new":
        params["sort"] = "new"
    return "https://openlibrary.org/search.json?" + urllib.parse.urlencode(params)


def normalize_openlibrary(raw, languages=()):
    out = []
    for doc in (raw or {}).get("docs", []) or []:
        if not isinstance(doc, dict) or not doc.get("key") or not doc.get("title"):
            continue
        work = str(doc["key"]).rsplit("/", 1)[-1]
        source_url = f"https://openlibrary.org/works/{work}"
        langs = [normalize_lang(code) for code in doc.get("language") or []]
        lang = next((l for l in langs if l in languages), langs[0] if langs else "")
        ia = [i for i in doc.get("ia") or [] if isinstance(i, str) and re.fullmatch(r"[A-Za-z0-9._-]+", i)]
        ebook = doc.get("ebook_access")
        formats, read_url = {}, source_url
        if ebook == "public" and ia:
            access = "full"
            first = ia[0]
            base = f"https://archive.org/download/{first}/{first}"
            formats = {"epub": base + ".epub", "pdf": base + ".pdf", "txt": base + "_djvu.txt"}
            read_url = f"https://archive.org/details/{first}"
        elif ebook == "borrowable":
            access = "borrow"
        else:
            access = "none"
        cover = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-M.jpg" if doc.get("cover_i") else ""
        out.append(record(
            id=f"openlibrary:{work}", title=doc.get("title"), authors=list(doc.get("author_name") or []),
            lang=lang, source="openlibrary", source_url=source_url, cover=cover,
            description=plain_text(doc.get("first_sentence") or ""), subjects=list(doc.get("subject") or [])[:20],
            year=_year(doc.get("first_publish_year")), isbn=_clean_isbn(doc.get("isbn")), access=access,
            formats=formats, read_url=read_url,
            popularity=int(doc.get("readinglog_count") or 0) + int(doc.get("edition_count") or 0),
        ))
    return out


def openlibrary_more(raw, page):
    return int((raw or {}).get("numFound") or 0) > page * PAGE_SIZE


# ----------------------------------------------------------- Google Books

def google_url(query="", page=1, category=None, languages=(), sort=None):
    parts = []
    if query:
        parts.append(query)
    if category in cats.BY_ID:
        parts.append(cats.BY_ID[category]["google"])
    if not parts:
        return None
    params = {"q": " ".join(parts), "startIndex": (max(1, int(page)) - 1) * PAGE_SIZE, "maxResults": PAGE_SIZE,
              "printType": "books"}
    if len(languages) == 1:
        params["langRestrict"] = languages[0]
    if sort == "new":
        params["orderBy"] = "newest"
    return "https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(params)


def normalize_google(raw):
    out = []
    for item in (raw or {}).get("items", []) or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        info = item.get("volumeInfo") or {}
        access_info = item.get("accessInfo") or {}
        if not info.get("title"):
            continue
        view = access_info.get("viewability")
        access = {"ALL_PAGES": "full", "PARTIAL": "partial"}.get(view, "none")
        formats = {}
        if access == "full":
            for kind in ("epub", "pdf"):
                link = (access_info.get(kind) or {}).get("downloadLink")
                if link:
                    formats[kind] = _https(link)
        isbn = [i.get("identifier") for i in info.get("industryIdentifiers") or []
                if isinstance(i, dict) and str(i.get("type", "")).startswith("ISBN")]
        links = info.get("imageLinks") or {}
        cover = _https(links.get("thumbnail") or links.get("smallThumbnail") or "")
        source_url = _https(info.get("canonicalVolumeLink") or info.get("infoLink")
                            or f"https://books.google.com/books?id={item['id']}")
        title = info.get("title")
        out.append(record(
            id=f"google:{item['id']}", title=title, authors=list(info.get("authors") or []),
            lang=normalize_lang(info.get("language")), source="google", source_url=source_url, cover=cover,
            description=plain_text(info.get("description") or ""), subjects=list(info.get("categories") or []),
            year=_year(info.get("publishedDate")), isbn=_clean_isbn(isbn), access=access, formats=formats,
            read_url=_https(access_info.get("webReaderLink") or info.get("previewLink") or source_url),
            mature=info.get("maturityRating") == "MATURE",
            popularity=int(info.get("ratingsCount") or 0),
        ))
    return out


def google_more(raw, page, count):
    # Google often returns fewer items than asked while more exist, so trust totalItems.
    return count > 0 and int((raw or {}).get("totalItems") or 0) > page * PAGE_SIZE


# -------------------------------------------------------------- Wikisource

def wikisource_url(lang, query, page=1):
    params = {"action": "query", "list": "search", "srsearch": query, "srnamespace": 0, "srlimit": PAGE_SIZE,
              "sroffset": (max(1, int(page)) - 1) * PAGE_SIZE, "format": "json", "origin": "*"}
    return f"https://{lang}.wikisource.org/w/api.php?" + urllib.parse.urlencode(params)


def wikisource_page_urls(lang, title):
    """Where the text of a Wikisource page can be taken: parse API (HTML) and the EPUB export."""
    parse = (f"https://{lang}.wikisource.org/w/api.php?"
             + urllib.parse.urlencode({"action": "parse", "page": title, "prop": "text", "format": "json",
                                       "formatversion": 2, "origin": "*", "disablelimitreport": 1}))
    epub = "https://ws-export.wmcloud.org/?" + urllib.parse.urlencode({"format": "epub", "lang": lang,
                                                                         "page": title})
    return {"html": parse, "epub": epub}


def normalize_wikisource(raw, lang):
    out = []
    for hit in ((raw or {}).get("query") or {}).get("search", []) or []:
        title = hit.get("title") if isinstance(hit, dict) else None
        if not title or "/" in title or ":" in title:
            continue  # sub-pages (chapters) and service pages
        authors = []
        match = re.match(r"^(.*?)\s*\(([^()0-9]{3,60})\)$", title)
        shown = title
        if match:
            shown, authors = match.group(1), [match.group(2)]
        source_url = f"https://{lang}.wikisource.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
        out.append(record(
            id=f"wikisource:{lang}:{title}", title=shown, authors=authors, lang=lang, source="wikisource",
            source_url=source_url, description=plain_text(hit.get("snippet") or ""), access="full",
            formats=wikisource_page_urls(lang, title), read_url=source_url,
            popularity=int(hit.get("wordcount") or 0) // 1000,
        ))
    return out


# ---------------------------------------------------------- Standard Ebooks

STANDARD_EBOOKS_FEED = "https://standardebooks.org/feeds/atom/new-releases"
_ATOM = "{http://www.w3.org/2005/Atom}"
_DC = "{http://purl.org/dc/terms/}"
_MEDIA = "{http://search.yahoo.com/mrss/}"


def normalize_standardebooks(xml_text):
    try:
        root = parse_xml(xml_text)
    except BookFormatError:
        return []
    out = []
    for entry in root.iter(_ATOM + "entry"):
        ident = (entry.findtext(_ATOM + "id") or "").strip()
        match = re.search(r"standardebooks\.org/ebooks/(.+?)/?$", ident)
        if not match:
            continue
        path = match.group(1)
        title = entry.findtext(_ATOM + "title") or ""
        authors = [a.findtext(_ATOM + "name") or "" for a in entry.findall(_ATOM + "author")]
        lang = normalize_lang(entry.findtext(_DC + "language") or "en")
        subjects = [c.get("term") for c in entry.findall(_ATOM + "category") if c.get("term")]
        cover = ""
        thumb = entry.find(_MEDIA + "thumbnail")
        if thumb is not None and thumb.get("url"):
            cover = _https(thumb.get("url"))
        formats, page_url = {}, f"https://standardebooks.org/ebooks/{path}"
        for link in entry.findall(_ATOM + "link"):
            href, kind = _https(link.get("href") or ""), link.get("type") or ""
            if link.get("rel") == "enclosure" and kind == "application/epub+zip" and "epub" not in formats:
                formats["epub"] = href
            elif link.get("rel") == "alternate" and href:
                page_url = href
        summary = entry.findtext(_ATOM + "summary") or ""
        found = cats.classify(subjects)
        if "fiction" in found and "classics" not in found:
            found.append("classics")
        out.append(record(
            id=f"standardebooks:{path}", title=title, authors=authors, lang=lang, source="standardebooks",
            source_url=page_url, cover=cover, description=plain_text(summary), subjects=subjects,
            categories=found, year=_year(entry.findtext(_DC + "issued")), access="full", formats=formats,
            read_url=page_url, popularity=50,
        ))
    return out


def _matches(rec, query):
    if not query:
        return True
    hay = " ".join([rec["title"]] + rec["authors"] + rec["subjects"]).lower()
    return all(word in hay for word in query.lower().split())


# ------------------------------------------------------------------- merge

def title_key(title):
    """Lower case, no subtitle and no punctuation: 'Walden; or, Life in the Woods' -> 'walden'."""
    t = (title or "").lower().replace("ё", "е")
    t = re.split(r"\s*[:;(\[]|\s+[—–-]\s+|\.\s|,\s+or\b|,\s+или\b", t)[0]
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def author_key(authors):
    if not authors:
        return ""
    name = re.sub(r"[^\w\s]", " ", str(authors[0]).lower().replace("ё", "е")).split()
    return name[-1] if name else ""


def _merge_group(group):
    group = sorted(group, key=lambda r: (-ACCESS_RANK.get(r["access"], 0), SOURCE_RANK.get(r["source"], 9)))
    best = dict(group[0])
    best["formats"] = dict(best["formats"])
    best["sources"] = list(best["sources"])
    best["subjects"] = list(best["subjects"])
    best["categories"] = list(best["categories"])
    best["isbn"] = list(best["isbn"])
    for other in group[1:]:
        for kind, url in other["formats"].items():
            best["formats"].setdefault(kind, url)
        for src in other["sources"]:
            if src["id"] not in {s["id"] for s in best["sources"]}:
                best["sources"].append(src)
        for key in ("cover", "description", "lang", "read_url"):
            if not best.get(key) and other.get(key):
                best[key] = other[key]
        if len(other.get("description") or "") > len(best.get("description") or "") * 2:
            best["description"] = other["description"]
        if not best["authors"] and other["authors"]:
            best["authors"] = list(other["authors"])
        best["subjects"] += [s for s in other["subjects"] if s not in best["subjects"]]
        best["subjects"] = best["subjects"][:20]
        best["categories"] += [c for c in other["categories"] if c not in best["categories"]]
        best["isbn"] += [i for i in other["isbn"] if i not in best["isbn"]]
        if other.get("year") and (not best.get("year") or other["year"] < best["year"]):
            best["year"] = other["year"]
        best["mature"] = bool(best["mature"] or other["mature"])
        best["popularity"] = max(best.get("popularity") or 0, other.get("popularity") or 0)
    return best


def merge(records):
    """Glue duplicates: same ISBN, or same title key + first author's surname + language."""
    groups = []  # list of lists, in order of first appearance
    by_isbn, by_key = {}, {}
    for rec in records:
        target = None
        for isbn in rec.get("isbn") or []:
            if isbn in by_isbn:
                target = by_isbn[isbn]
                break
        key = (title_key(rec["title"]), author_key(rec["authors"]), rec.get("lang") or "")
        if target is None and key[0] and key in by_key:
            target = by_key[key]
        if target is None:
            target = len(groups)
            groups.append([])
        groups[target].append(rec)
        for isbn in rec.get("isbn") or []:
            by_isbn.setdefault(isbn, target)
        if key[0]:
            by_key.setdefault(key, target)
    return [_merge_group(g) for g in groups]


def _interleave(lists):
    out, i = [], 0
    while any(i < len(l) for l in lists):
        for l in lists:
            if i < len(l):
                out.append(l[i])
        i += 1
    return out


# ------------------------------------------------------------------ search

def _search_source(source, query, page, category, languages, sort):
    """Return (records, more) for one source. Raises net.FetchError."""
    if source == "gutenberg":
        raw = fetch_json(gutendex_url(query, page, category, languages, sort))
        return normalize_gutendex(raw), bool(raw.get("next"))
    if source == "openlibrary":
        url = openlibrary_url(query, page, category, languages, sort)
        if not url:
            return [], False
        raw = fetch_json(url)
        return normalize_openlibrary(raw, languages), openlibrary_more(raw, page)
    if source == "google":
        url = google_url(query, page, category, languages, sort)
        if not url:
            return [], False
        raw = fetch_json(url)
        items = normalize_google(raw)
        return items, google_more(raw, page, len((raw or {}).get("items") or []))
    if source == "wikisource":
        words = query
        langs = [l for l in languages if l in WIKISOURCE_LANGS][:2] or ["ru", "en"]
        records, more = [], False
        for lang in langs:
            term = words or (cats.BY_ID[category]["wikisource"].get(lang) if category in cats.BY_ID
                             else "")
            if not term:
                continue
            raw = fetch_json(wikisource_url(lang, term, page))
            records.append(normalize_wikisource(raw, lang))
            more = more or "continue" in (raw or {})
        return _interleave(records), more
    if source == "standardebooks":
        items = normalize_standardebooks(fetch_text(STANDARD_EBOOKS_FEED))
        items = [r for r in items if _matches(r, query)
                 and (not category or category in r["categories"])
                 and (not languages or r["lang"] in languages)]
        start = (max(1, int(page)) - 1) * PAGE_SIZE
        return items[start:start + PAGE_SIZE], len(items) > start + PAGE_SIZE
    raise ValueError(f"unknown source {source}")


def search(query="", page=1, categories=(), languages=(), sources=None, sort=None):
    """Ask the sources in parallel.

    Returns ``{"items": [...merged records], "more": {source: bool}, "errors": {source: message}}``.
    A failing source only adds its error; the others still answer.
    """
    query = (query or "").strip()
    category = categories[0] if categories else None
    languages = [normalize_lang(l) for l in languages or [] if normalize_lang(l)]
    sources = [s for s in (sources if sources is not None else SOURCES) if s in SOURCES]
    results, more, errors = {}, {}, {}

    def one(source):
        try:
            items, has_more = _search_source(source, query, page, category, languages, sort)
            return source, items, has_more, None
        except net.FetchError as error:
            return source, [], False, str(error)
        except Exception as error:  # an unexpected answer from one source must not break the others
            return source, [], False, f"Не удалось разобрать ответ источника ({type(error).__name__})"

    if net.IS_BROWSER or len(sources) <= 1:
        answers = [one(s) for s in sources]
    else:
        with ThreadPoolExecutor(max_workers=len(sources)) as pool:
            answers = list(pool.map(one, sources))
    for source, items, has_more, error in answers:
        if error:
            errors[source] = error
        if category:
            for rec in items:
                if category not in rec["categories"]:
                    rec["categories"].append(category)
        if languages:
            items = [r for r in items if not r["lang"] or r["lang"] in languages]
        results[source] = items
        more[source] = has_more
    merged = merge(_interleave([results[s] for s in sources if s in results]))
    return {"items": merged, "more": more, "errors": errors}


def popular(languages=(), page=1, category=None):
    """Most downloaded public-domain books (Project Gutenberg's own ranking)."""
    return search("", page, [category] if category else [], languages, ["gutenberg"])


def new_arrivals(languages=()):
    """Fresh releases: Standard Ebooks' feed and the newest Gutenberg additions."""
    answer = search("", 1, [], languages, ["standardebooks"])
    newest = search("", 1, [], languages, ["gutenberg"], sort="new")
    answer["items"] = merge(_interleave([answer["items"], newest["items"]]))
    answer["errors"].update(newest["errors"])
    return answer


def access_label(access):
    return ACCESS_LABELS.get(access, ACCESS_LABELS["none"])


def best_format(rec, available=None):
    """The format the reader should download: EPUB first, then FB2, TXT, HTML, PDF."""
    order = ["html", "epub", "txt", "pdf"] if rec.get("source") == "wikisource" else FORMATS
    formats = rec.get("formats") or {}
    for kind in order:
        if kind in formats and formats[kind] and (available is None or kind in available):
            return kind
    return None


def is_readable(rec):
    return rec.get("access") == "full" and best_format(rec) is not None
