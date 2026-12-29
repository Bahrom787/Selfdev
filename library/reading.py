"""Personal library and reading statistics (docs/library.md, sections 1 and 5).

Every function takes the whole ``data`` dictionary (as ``storage.load()``
returns it) and changes it in place; saving is left to the caller.
"""

import secrets
import time
from datetime import date, datetime, timedelta

import storage

SHELVES = {"want": "Хочу прочитать", "reading": "Читаю сейчас", "read": "Прочитано"}
ITEM_FIELDS = ["id", "title", "authors", "lang", "source", "source_url", "cover", "description", "subjects",
               "categories", "year", "isbn", "access", "rights", "formats", "read_url", "mature"]
IDLE_LIMIT = 120  # seconds without any action after which the reading timer stops
MIN_SESSION = 10  # shorter sessions are not saved
MAX_SESSIONS = 500
HABIT_NAME = "📚 Чтение"


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def today():
    return date.today()


def _day(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def lib(data):
    """The library section, completed with defaults (older data has none)."""
    if not isinstance(data.get("library"), dict):
        data["library"] = {}
    return storage.library_defaults(data["library"])


def prefs(data):
    p = lib(data)["prefs"]
    if not isinstance(p.get("reminder"), dict):
        p["reminder"] = {"enabled": False, "time": "21:00"}
    if not isinstance(p.get("reader"), dict):
        p["reader"] = dict(storage.LIBRARY_DEFAULT["prefs"]["reader"])
    for key in ("categories", "languages", "sources"):
        if not isinstance(p.get(key), list):
            p[key] = list(storage.LIBRARY_DEFAULT["prefs"][key])
    if p.get("age") not in ("adult", "teen", "kids"):
        p["age"] = "adult"
    return p


def goal_seconds(data):
    try:
        minutes = int(lib(data).get("goal_minutes") or 20)
    except (TypeError, ValueError):
        minutes = 20
    return max(1, min(600, minutes)) * 60


def set_goal(data, minutes):
    minutes = int(minutes)
    if not 1 <= minutes <= 600:
        raise ValueError("Цель — от 1 до 600 минут")
    lib(data)["goal_minutes"] = minutes


def _new_id(prefix):
    return f"{prefix}-{int(time.time() * 1000):x}{secrets.token_hex(2)}"


# ---------------------------------------------------------------- items

def get_item(data, book_id):
    return lib(data)["items"].get(book_id)


def add_to_library(data, rec, shelf="want"):
    """Add a catalog record (or return the existing item). Personal fields start empty."""
    items = lib(data)["items"]
    if rec["id"] in items:
        item = items[rec["id"]]
        if shelf and not item.get("shelf"):
            item["shelf"] = shelf
        return item
    item = {key: rec.get(key) for key in ITEM_FIELDS}
    item.update({
        "authors": list(rec.get("authors") or []), "subjects": list(rec.get("subjects") or []),
        "categories": list(rec.get("categories") or []), "isbn": list(rec.get("isbn") or []),
        "formats": dict(rec.get("formats") or {}), "lang": rec.get("lang") or "",
        "cover": rec.get("cover") or "", "description": rec.get("description") or "",
        "access": rec.get("access") or "none", "rights": rec.get("rights") or "", "mature": bool(rec.get("mature")),
        "shelf": shelf if shelf in SHELVES else "", "favorite": False, "collections": [],
        "added_at": now_iso(), "last_opened": "", "finished_at": "", "progress": 0.0,
        "position": {"chapter": 0, "block": 0}, "seconds": 0, "downloaded": None,
        "local": bool(rec.get("local")), "bookmarks": [], "highlights": [], "notes": [],
    })
    items[rec["id"]] = item
    return item


def ensure_item(item):
    """Fill personal fields of an item from an older or foreign copy."""
    defaults = {"authors": [], "lang": "", "source": "", "source_url": "", "cover": "", "description": "",
                "subjects": [], "categories": [], "year": None, "isbn": [], "access": "none", "rights": "", "formats": {},
                "read_url": "", "mature": False, "shelf": "", "favorite": False, "collections": [],
                "added_at": "", "last_opened": "", "finished_at": "", "progress": 0.0,
                "position": {"chapter": 0, "block": 0}, "seconds": 0, "downloaded": None, "local": False,
                "bookmarks": [], "highlights": [], "notes": []}
    for key, value in defaults.items():
        if key not in item or (isinstance(value, (list, dict)) and not isinstance(item[key], type(value))):
            item[key] = value.copy() if isinstance(value, (list, dict)) else value
    return item


def remove_item(data, book_id):
    return lib(data)["items"].pop(book_id, None) is not None


def set_shelf(data, book_id, shelf):
    item = ensure_item(lib(data)["items"][book_id])
    shelf = shelf if shelf in SHELVES else ""
    item["shelf"] = shelf
    if shelf == "read":
        item["finished_at"] = item.get("finished_at") or now_iso()
    else:
        item["finished_at"] = ""
    return item


def toggle_favorite(data, book_id):
    item = ensure_item(lib(data)["items"][book_id])
    item["favorite"] = not item.get("favorite")
    return item["favorite"]


def shelf_items(data, shelf):
    """Items of a shelf: want, reading, read, favorites, continue, downloaded, local, history."""
    items = [ensure_item(i) for i in lib(data)["items"].values()]
    if shelf in SHELVES:
        out = [i for i in items if i.get("shelf") == shelf]
    elif shelf == "favorites":
        out = [i for i in items if i.get("favorite")]
    elif shelf == "continue":
        out = [i for i in items if i.get("last_opened") and i.get("shelf") != "read" and (i.get("progress") or 0) < 1]
        return sorted(out, key=lambda i: i.get("last_opened") or "", reverse=True)
    elif shelf == "downloaded":
        out = [i for i in items if i.get("downloaded")]
    elif shelf == "local":
        out = [i for i in items if i.get("local")]
    else:
        out = items
    return sorted(out, key=lambda i: i.get("last_opened") or i.get("added_at") or "", reverse=True)


# ------------------------------------------------------------ collections

def create_collection(data, name):
    name = (name or "").strip()
    if not name:
        raise ValueError("Введите название коллекции")
    collection = {"id": _new_id("c"), "name": name[:80]}
    lib(data)["collections"].append(collection)
    return collection


def rename_collection(data, cid, name):
    name = (name or "").strip()
    if not name:
        raise ValueError("Введите название коллекции")
    for c in lib(data)["collections"]:
        if c["id"] == cid:
            c["name"] = name[:80]
            return c
    raise KeyError(cid)


def delete_collection(data, cid):
    section = lib(data)
    section["collections"] = [c for c in section["collections"] if c["id"] != cid]
    for item in section["items"].values():
        if cid in (item.get("collections") or []):
            item["collections"] = [x for x in item["collections"] if x != cid]


def add_to_collection(data, book_id, cid):
    if cid not in {c["id"] for c in lib(data)["collections"]}:
        raise KeyError(cid)
    item = ensure_item(lib(data)["items"][book_id])
    if cid not in item["collections"]:
        item["collections"].append(cid)


def remove_from_collection(data, book_id, cid):
    item = ensure_item(lib(data)["items"][book_id])
    item["collections"] = [x for x in item["collections"] if x != cid]


def collection_items(data, cid):
    return [i for i in lib(data)["items"].values() if cid in (i.get("collections") or [])]


# --------------------------------------------------------------- position

def progress_from_position(counts, position):
    """0..1 from {"chapter", "block"} (or {"page"} for PDF) and blocks per chapter."""
    total = sum(counts)
    if not total or not isinstance(position, dict):
        return 0.0
    if "page" in position and "chapter" not in position:
        pages = len(counts)
        return max(0.0, min(1.0, int(position.get("page") or 1) / pages)) if pages else 0.0
    chapter = max(0, min(int(position.get("chapter") or 0), len(counts) - 1))
    block = max(0, min(int(position.get("block") or 0), max(0, counts[chapter] - 1)))
    done = sum(counts[:chapter]) + block + 1
    return round(max(0.0, min(1.0, done / total)), 4)


def save_position(data, book_id, position, counts, kind=""):
    item = ensure_item(lib(data)["items"][book_id])
    if kind == "pdf":
        stored = {"page": int(position.get("chapter", 0)) + 1}
        item["progress"] = progress_from_position(counts, stored)
    else:
        stored = {"chapter": int(position.get("chapter", 0)), "block": int(position.get("block", 0))}
        item["progress"] = progress_from_position(counts, stored)
    item["position"] = stored
    item["last_opened"] = now_iso()
    if not item.get("shelf"):
        item["shelf"] = "reading"
    return item


def position_of(item):
    """The stored position as (chapter, block) for the reader."""
    pos = (item or {}).get("position") or {}
    if "page" in pos and "chapter" not in pos:
        return max(0, int(pos.get("page") or 1) - 1), 0
    return max(0, int(pos.get("chapter") or 0)), max(0, int(pos.get("block") or 0))


# ------------------------------------------------- bookmarks, highlights, notes

def add_bookmark(data, book_id, chapter, block, label=""):
    item = ensure_item(lib(data)["items"][book_id])
    for mark in item["bookmarks"]:
        if mark.get("chapter") == chapter and mark.get("block") == block:
            return mark
    mark = {"id": _new_id("b"), "chapter": chapter, "block": block, "label": (label or "")[:160],
            "created": now_iso()}
    item["bookmarks"].append(mark)
    return mark


def add_highlight(data, book_id, chapter, block, text, color="yellow", note="", start=0, end=None,
                  end_block=None):
    item = ensure_item(lib(data)["items"][book_id])
    mark = {"id": _new_id("h"), "chapter": chapter, "block": block, "start": start,
            "end_block": block if end_block is None else end_block,
            "end": len(text) if end is None else end, "text": (text or "")[:2000], "color": color,
            "note": note or "", "created": now_iso()}
    item["highlights"].append(mark)
    return mark


def add_note(data, book_id, chapter, block, text):
    text = (text or "").strip()
    if not text:
        raise ValueError("Заметка пустая")
    item = ensure_item(lib(data)["items"][book_id])
    note = {"id": _new_id("n"), "chapter": chapter, "block": block, "text": text[:5000], "created": now_iso()}
    item["notes"].append(note)
    return note


def remove_mark(data, book_id, kind, mark_id):
    """kind: bookmarks | highlights | notes."""
    item = ensure_item(lib(data)["items"][book_id])
    before = len(item[kind])
    item[kind] = [m for m in item[kind] if m.get("id") != mark_id]
    return len(item[kind]) != before


def all_notes(data):
    """Every note and highlight with a note, newest first: [(item, mark, kind)]."""
    out = []
    for item in lib(data)["items"].values():
        for note in item.get("notes") or []:
            out.append((item, note, "notes"))
        for mark in item.get("highlights") or []:
            out.append((item, mark, "highlights"))
    return sorted(out, key=lambda x: x[1].get("created") or "", reverse=True)


# ------------------------------------------------------------- conspects

# A conspect is the reader's own text (Markdown). It names its book but does not belong to it: removing the
# book leaves the conspect. "marks" are the highlights and notes already put into it. Same rules as the web app.
CONSPECT_LIMIT = 200_000


def _place(mark):
    return int(mark.get("chapter") or 0), int(mark.get("block") or 0), int(mark.get("start") or 0)


def book_marks(item):
    return sorted(list((item or {}).get("highlights") or []) + list((item or {}).get("notes") or []), key=_place)


def marks_to_text(item, marks, names=()):
    """Highlights and notes in reading order as Markdown; ``names`` are chapter titles when known."""
    pdf = "page" in ((item or {}).get("position") or {})
    out, chapter = [], None
    for mark in marks:
        if mark.get("chapter") != chapter:
            chapter = mark.get("chapter")
            number = int(chapter or 0)
            name = str(names[number] or "").strip() if number < len(names) else ""
            out.append(f"## {f'Страница {number + 1}' if pdf else name or f'Глава {number + 1}'}")
        text = str(mark.get("text") or "").strip()
        if "color" in mark:  # a highlight quotes the book, a note is the reader's own words
            if text:
                out.append("\n".join(f"> {line.strip()}" for line in text.split("\n")))
            if str(mark.get("note") or "").strip():
                out.append(str(mark["note"]).strip())
        elif text:
            out.append(text)
    return "\n\n".join(out)


def conspects_of(data, book_id=None):
    return sorted((c for c in lib(data)["conspects"] if book_id is None or c.get("book") == book_id),
                  key=lambda c: c.get("updated") or "", reverse=True)


def save_conspect(data, conspect_id="", book="", title="", text="", marks=()):
    text = str(text)
    if len(text) > CONSPECT_LIMIT:
        raise ValueError("Конспект слишком длинный. Разделите его на два.")
    section, now = lib(data), now_iso()
    name = str(title or "").strip()[:200] or (section["items"].get(book) or {}).get("title") or "Без названия"
    conspect = next((c for c in section["conspects"] if c["id"] == conspect_id), None) if conspect_id else None
    if conspect is None:
        conspect = {"id": _new_id("k"), "book": str(book or ""), "title": name, "text": text, "marks": [],
                    "created": now, "updated": now}
        section["conspects"].append(conspect)
    kept = conspect.get("marks") if isinstance(conspect.get("marks"), list) else []
    conspect.update({"title": name, "text": text, "updated": now, "marks": list(dict.fromkeys([*kept, *marks]))})
    return conspect


def fresh_marks(item, conspect):
    have = set((conspect or {}).get("marks") or [])
    return [m for m in book_marks(item) if m.get("id") not in have]


def collect_marks(data, book_id, conspect_id="", names=()):
    """Add the highlights and notes made since the last time to the end; the text already there is never changed."""
    item = lib(data)["items"][book_id]
    have = next((c for c in lib(data)["conspects"] if c["id"] == conspect_id), None) if conspect_id else None
    marks = fresh_marks(item, have)
    if not marks:
        return have
    if have:
        head = have["text"].rstrip()
    else:
        authors = ", ".join(item.get("authors") or [])
        head = f"# {item['title']}" + (f"\n\n{authors}" if authors else "")
    text = head + ("\n\n" if head else "") + marks_to_text(item, marks, names) + "\n"
    return save_conspect(data, conspect_id, book_id, (have or {}).get("title") or item["title"], text,
                         [m["id"] for m in marks])


def delete_conspect(data, conspect_id):
    section = lib(data)
    section["conspects"] = [c for c in section["conspects"] if c["id"] != conspect_id]


# ---------------------------------------------------------------- search

def fold(text):
    return str(text or "").lower().replace("ё", "е")


def _has_all(text, words):
    text = fold(text)
    return all(w in text for w in words)


def search_library(data, query):
    """Own books, conspects, highlights and notes that hold every word of the query."""
    words, section = fold(query).split(), lib(data)
    if not words:
        return {"books": [], "conspects": [], "marks": []}
    names = {c["id"]: c.get("name", "") for c in section["collections"]}
    return {
        "books": [i for i in section["items"].values() if _has_all(" ".join(
            [i.get("title") or "", *(i.get("authors") or []), *(names.get(c, "") for c in i.get("collections") or [])]),
            words)],
        "conspects": [c for c in conspects_of(data) if _has_all(f"{c.get('title')} {c['text']}", words)],
        "marks": [m for m in all_notes(data) if _has_all(f"{m[1].get('text')} {m[1].get('note') or ''}", words)],
    }


def snippet(text, query, room=60):
    """The text around the first word of the query: (before, hit, after)."""
    text = " ".join(str(text or "").split())
    folded = fold(text)
    found = sorted((folded.find(w), len(w)) for w in fold(query).split() if w in folded)
    if not found:
        return text[:room * 2], "", "…" if len(text) > room * 2 else ""
    at, size = found[0]
    start, end = max(0, at - room), at + size + room
    return ("…" if start else "") + text[start:at], text[at:at + size], text[at + size:end] + ("…" if end < len(text) else "")


def search_text(chapters, query, limit=5):
    """Places in a book's text (a list of block texts per chapter). A paragraph has to hold every word."""
    words, count, hits = fold(query).split(), 0, []
    if words:
        for ci, blocks in enumerate(chapters):
            for bi, text in enumerate(blocks):
                if text and _has_all(text, words):
                    count += 1
                    if count <= limit:
                        before, hit, after = snippet(text, query)
                        hits.append({"chapter": ci, "block": bi, "before": before, "hit": hit, "after": after})
    return {"count": count, "hits": hits}


# ------------------------------------------------------------------ timer

class ReadingTimer:
    """Counts reading time only while the reader is visible and the person is active.

    ``touch()`` on every action (page turn, scroll, click, speech), ``set_visible()``
    when the window is hidden or shown, ``tick()`` from time to time and
    ``flush()`` to take the counted seconds. Time after IDLE_LIMIT seconds
    without an action is not counted.
    """

    def __init__(self, idle_limit=IDLE_LIMIT, clock=time.monotonic):
        self.idle_limit = idle_limit
        self.clock = clock
        self.visible = True
        self.seconds = 0.0
        self.last_activity = None
        self.last_tick = None
        self.started_at = ""
        self.flushed_start = ""

    def _now(self, now):
        return self.clock() if now is None else now

    def tick(self, now=None):
        now = self._now(now)
        if self.last_tick is not None and self.visible and self.last_activity is not None:
            end = min(now, self.last_activity + self.idle_limit)
            if end > self.last_tick:
                self.seconds += end - self.last_tick
        self.last_tick = now
        return self.seconds

    def touch(self, now=None):
        now = self._now(now)
        self.tick(now)
        self.last_activity = now
        if not self.started_at:
            self.started_at = now_iso()

    def set_visible(self, visible, now=None):
        now = self._now(now)
        self.tick(now)
        self.visible = bool(visible)
        if visible:
            self.last_activity = now  # coming back counts as an action

    @property
    def active(self):
        now = self.clock()
        return self.visible and self.last_activity is not None and now - self.last_activity <= self.idle_limit

    def flush(self, now=None):
        """Return whole counted seconds and start counting again."""
        self.tick(now)
        seconds = int(self.seconds)
        self.flushed_start = self.started_at or now_iso()
        self.seconds = 0.0
        self.started_at = ""
        return seconds


# --------------------------------------------------------------- sessions

def record_session(data, book_id, start_iso, seconds, extend=False):
    """Save a reading session. Shorter than 10 seconds: nothing is saved (returns False).

    ``extend=True`` adds the seconds to the newest session when it is the same
    book and start (the reader saves long sessions in parts so a crash loses little).
    """
    seconds = int(seconds or 0)
    section = lib(data)
    start_iso = start_iso or now_iso()
    sessions = section["sessions"]
    same = (extend and sessions and isinstance(sessions[0], dict) and sessions[0].get("book") == book_id
            and sessions[0].get("start") == start_iso)
    if seconds <= 0 or (seconds < MIN_SESSION and not same):
        return False
    day = str(start_iso)[:10]
    section["days"][day] = int(section["days"].get(day, 0)) + seconds
    item = section["items"].get(book_id)
    if item is not None:
        ensure_item(item)
        item["seconds"] = int(item.get("seconds") or 0) + seconds
        item["last_opened"] = now_iso()
    if same:
        sessions[0]["seconds"] = int(sessions[0].get("seconds") or 0) + seconds
    else:
        sessions.insert(0, {"book": book_id, "start": start_iso, "seconds": seconds})
        del sessions[MAX_SESSIONS:]
    return True


def seconds_on(data, day):
    return int(lib(data)["days"].get(_day(day).isoformat(), 0))


def _sum_range(data, first, last):
    days = lib(data)["days"]
    total = 0
    for key, value in days.items():
        try:
            d = date.fromisoformat(key)
        except ValueError:
            continue
        if first <= d <= last:
            total += int(value)
    return total


def stats(data, day=None):
    """Seconds today, this week (from Monday), this month and year; books read; total."""
    d = _day(day or today())
    items = lib(data)["items"].values()
    return {
        "today": seconds_on(data, d),
        "week": _sum_range(data, d - timedelta(days=d.weekday()), d),
        "month": _sum_range(data, d.replace(day=1), d),
        "year": _sum_range(data, d.replace(month=1, day=1), d),
        "total": sum(int(v) for v in lib(data)["days"].values()),
        "books_read": sum(1 for i in items if i.get("shelf") == "read" or i.get("finished_at")),
        "goal": goal_seconds(data),
        "streak": streak(data, d),
    }


def goal_met(data, day=None):
    return seconds_on(data, day or today()) >= goal_seconds(data)


def streak(data, day=None):
    """Days in a row with the goal met. One missed day a week is forgiven:
    a miss is forgiven when the previous forgiven miss was 7 or more days earlier;
    two misses in a row break the series. Today without the goal does not break it."""
    end = _day(day or today())
    days = lib(data)["days"]
    goal = goal_seconds(data)
    keys = []
    for key in days:
        try:
            keys.append(date.fromisoformat(key))
        except ValueError:
            pass
    if not keys:
        return 0
    current = min(keys)
    count, forgiven = 0, None
    while current <= end:
        met = int(days.get(current.isoformat(), 0)) >= goal
        if met:
            count += 1
        elif current == end:
            pass  # the day is not over yet
        elif count and (forgiven is None or (current - forgiven).days >= 7):
            forgiven = current
        else:
            count, forgiven = 0, None
        current += timedelta(days=1)
    return count


def calendar(data, day=None, weeks=12):
    """Activity map: list of weeks (Monday first), each 7 cells {date, seconds, ratio, future}."""
    end = _day(day or today())
    start = end - timedelta(days=end.weekday()) - timedelta(weeks=weeks - 1)
    goal = goal_seconds(data)
    days = lib(data)["days"]
    out = []
    for w in range(weeks):
        week = []
        for i in range(7):
            d = start + timedelta(days=w * 7 + i)
            seconds = int(days.get(d.isoformat(), 0))
            week.append({"date": d.isoformat(), "seconds": seconds, "ratio": min(1.0, seconds / goal),
                         "future": d > end})
        out.append(week)
    return out


def format_duration(seconds):
    minutes = int(seconds or 0) // 60
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} ч {m} мин"
    if h:
        return f"{h} ч"
    return f"{m} мин"


# ------------------------------------------------------ habits, achievements

def _habit_streak(days, d):
    """Same rule as pages/habits.py: days in a row ending today."""
    count = 0
    while days.get(d.isoformat()):
        count += 1
        d -= timedelta(days=1)
    return count


def link_habit(data, day=None):
    """Mark the reading habit for the day the goal was met. Returns the habit or None."""
    d = _day(day or today())
    habits = data.setdefault("habits", [])
    habit = next((h for h in habits if isinstance(h, dict)
                  and ("чтен" in str(h.get("name", "")).lower() or "read" in str(h.get("name", "")).lower())), None)
    if habit is None:
        if not prefs(data).get("habit_link", True):
            return None
        habit = {"name": HABIT_NAME, "streak": 0, "days": {}}
        habits.append(habit)
    habit.setdefault("days", {})
    habit["days"][d.isoformat()] = True
    habit["streak"] = _habit_streak(habit["days"], d)
    return habit


def _total_seconds(d):
    return sum(int(v) for v in lib(d)["days"].values())


READING_ACHIEVEMENTS = [
    ("read_first", "📖 Первая страница", "Почитай в библиотеке SelfDev",
     lambda d: bool(lib(d)["sessions"]) or _total_seconds(d) > 0),
    ("read_week", "📅 Неделя чтения", "Выполни цель чтения 7 дней подряд", lambda d: streak(d) >= 7),
    ("read_book", "🏁 Первая книга", "Дочитай книгу из библиотеки",
     lambda d: any(i.get("shelf") == "read" or i.get("finished_at") for i in lib(d)["items"].values())),
    ("read_10h", "⏳ 10 часов чтения", "Набери 10 часов в читалке", lambda d: _total_seconds(d) >= 36000),
]


def unlock_achievements(data):
    """Unlock reading achievements in ``data`` (without saving). Returns new titles."""
    data.setdefault("achievements", [])
    have = {a.get("id") for a in data["achievements"] if isinstance(a, dict)}
    new = []
    for aid, title, _desc, cond in READING_ACHIEVEMENTS:
        if aid not in have and cond(data):
            data["achievements"].append({"id": aid, "unlocked_at": now_iso()})
            new.append(title)
    return new


def after_reading(data, day=None):
    """Habit link and achievements after a session. Returns {"goal_met", "habit", "achievements"}."""
    d = _day(day or today())
    met = goal_met(data, d)
    habit = link_habit(data, d) if met else None
    return {"goal_met": met, "habit": habit, "achievements": unlock_achievements(data)}


def finish_book(data, book_id):
    item = set_shelf(data, book_id, "read")
    item["progress"] = 1.0
    return item


# --------------------------------------------------------------- downloads

def reconcile_downloads(data, exists):
    """Clear the "downloaded" mark of items whose file is not on this device."""
    changed = False
    for book_id, item in lib(data)["items"].items():
        if item.get("downloaded") and not exists(book_id):
            item["downloaded"] = None
            changed = True
    return changed
