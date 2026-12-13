"""Recommendations without paid AI (docs/library.md, section 6).

Interest profile: chosen categories (weight 3), categories and authors of
favourites (2), of books read or being read (1 plus reading time).
Candidates are scored by matching categories and authors, language,
availability for reading and popularity. Books already in the library and
books marked ``mature`` are never recommended; the age mode filters further.
"""

import hashlib
import math
from collections import Counter

from library import catalog
from library import categories as cats
from library import reading


def profile(data):
    p = reading.prefs(data)
    weights, authors = Counter(), Counter()
    for cid in p.get("categories") or []:
        weights[cid] += 3
    for item in reading.lib(data)["items"].values():
        minutes = int(item.get("seconds") or 0) / 60
        if item.get("favorite"):
            for cid in item.get("categories") or []:
                weights[cid] += 2
            for name in item.get("authors") or []:
                authors[name.lower()] += 2
        if item.get("shelf") in ("read", "reading") or minutes:
            bonus = 1 + min(3.0, minutes / 60)
            for cid in item.get("categories") or []:
                weights[cid] += bonus
            for name in item.get("authors") or []:
                authors[name.lower()] += 1
    return {"categories": weights, "authors": authors, "languages": list(p.get("languages") or []),
            "age": p.get("age", "adult")}


def top_categories(prof, limit=3):
    ranked = [cid for cid, _ in prof["categories"].most_common() if cid in cats.BY_ID]
    return ranked[:limit]


def age_ok(rec, age):
    if rec.get("mature"):
        return False
    subjects = list(rec.get("subjects") or []) + [rec.get("title") or ""]
    if age == "kids":
        return cats.has_words(subjects, cats.KIDS_WORDS)
    if age == "teen":
        return not cats.has_words(subjects, cats.HORROR_WORDS)
    return True


def _book_key(rec):
    return catalog.title_key(rec.get("title")), catalog.author_key(rec.get("authors"))


def _owned_keys(owned):
    """Title + author keys of books already in the library: another source's copy is not new."""
    return {_book_key(item) for item in owned.values() if item.get("title")}


def allowed(rec, data, owned=None, owned_keys=None):
    owned = owned if owned is not None else reading.lib(data)["items"]
    owned_keys = owned_keys if owned_keys is not None else _owned_keys(owned)
    if rec.get("id") in owned or _book_key(rec) in owned_keys:
        return False
    if any(isinstance(s, dict) and s.get("id") in owned for s in rec.get("sources") or []):
        return False
    return age_ok(rec, reading.prefs(data).get("age", "adult"))


def score(rec, prof):
    value = 0.0
    for cid in rec.get("categories") or []:
        value += prof["categories"].get(cid, 0)
    for name in rec.get("authors") or []:
        value += 2 * prof["authors"].get(name.lower(), 0)
    if prof["languages"]:
        if rec.get("lang") in prof["languages"]:
            value += 2
        elif rec.get("lang"):
            value -= 1
    value += {"full": 2, "partial": 1, "borrow": 0.5}.get(rec.get("access"), 0)
    value += math.log10(1 + max(0, rec.get("popularity") or 0)) / 2
    return value


def recommend(data, candidates, limit=12):
    prof = profile(data)
    owned = reading.lib(data)["items"]
    keys = _owned_keys(owned)
    seen, pool = set(), []
    for rec in candidates:
        if rec.get("id") in seen or not allowed(rec, data, owned, keys):
            continue
        seen.add(rec["id"])
        pool.append(rec)
    pool.sort(key=lambda r: score(r, prof), reverse=True)
    return pool[:limit]


def filter_allowed(data, candidates):
    owned = reading.lib(data)["items"]
    keys = _owned_keys(owned)
    return [r for r in candidates if allowed(r, data, owned, keys)]


def book_of_day(data, candidates, day=None):
    """One book per day, chosen once and kept in ``library.book_of_day``.

    Returns (record or None, changed) — ``changed`` says whether data needs saving.
    """
    key = (day or reading.today()).isoformat() if not isinstance(day, str) else day
    section = reading.lib(data)
    stored = section.get("book_of_day")
    if isinstance(stored, dict) and stored.get("date") == key and isinstance(stored.get("book"), dict):
        return stored["book"], False
    pool = sorted((r for r in candidates if age_ok(r, reading.prefs(data).get("age", "adult"))
                   and r.get("access") == "full"), key=lambda r: r["id"])
    if not pool:
        pool = sorted((r for r in candidates if age_ok(r, reading.prefs(data).get("age", "adult"))),
                      key=lambda r: r["id"])
    if not pool:
        return None, False
    index = int(hashlib.sha1(key.encode("utf-8")).hexdigest(), 16) % len(pool)
    book = pool[index]
    section["book_of_day"] = {"date": key, "book": book}
    return book, True
