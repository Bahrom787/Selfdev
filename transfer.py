"""Transfer of records to LIFEOS and 2027go.

Pure functions: nothing here changes or deletes SelfDev's own data. The format is described in
docs/TRANSFER.md; web/transfer.js makes exactly the same files in the browser.
"""

import json
import math
import re
from datetime import date, timedelta, timezone

APP, KIND, FORMAT_VERSION = "SelfDev", "transfer", 1
MOOD_LEVEL = {"😔": 1, "😕": 2, "😐": 3, "🙂": 4, "😊": 5, "🤩": 6}
# Personal records leave SelfDev only when the person ticks them.
PERSONAL = ("sleep", "diary", "wellbeing")
# The same characters that JavaScript's trim() removes.
_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def _is_time(value):
    return isinstance(value, str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", value) is not None


def _is_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _text(value):
    return value.strip(_SPACE) if isinstance(value, str) else ""


def _whole(value, low, high):
    """A whole number in the range (7.0 counts as 7, as in JavaScript), or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not low <= value <= high:
        return None
    return int(value) if value == int(value) else None


def _hash(parts):
    """FNV-1a, 64 bits: the same record gets the same id in every export, so a repeated import can recognise it."""
    value = 0xCBF29CE484222325
    for byte in "\0".join(parts).encode("utf-8", "surrogatepass"):
        value = ((value ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{value:016x}"


def build(data, personal=(), *, now):
    """``now`` is an aware datetime. Only the fields named here are read from ``data``."""
    seen, records, left = {}, {}, {}

    def make_id(kind, *parts):
        base = _hash([kind, *("" if p is None else str(p) for p in parts)])
        seen[base] = n = seen.get(base, 0) + 1
        return f"{kind}-{base}" + (f"-{n}" if n > 1 else "")

    def take(name, items, make):
        records[name] = []
        for item in items if isinstance(items, list) else []:
            made = make(item) if isinstance(item, dict) else None
            if made:
                records[name].append(made)
            else:
                left[name] = left.get(name, 0) + 1

    def task(t):
        title, day = _text(t.get("text")), t.get("date")
        if not title or not _is_date(day):
            return None
        remind = t.get("reminder")
        return {"id": make_id("task", title, day), "title": title, "date": day, "done": t.get("done") is True,
                "remindAt": remind if _is_time(remind) else None}

    def goal(g):
        title = _text(g.get("text"))
        deadline = g.get("deadline") if _is_date(g.get("deadline")) else None
        return {"id": make_id("goal", title, deadline), "title": title, "deadline": deadline,
                "done": g.get("done") is True} if title else None

    def habit(h):
        title, days = _text(h.get("name")), h.get("days") if isinstance(h.get("days"), dict) else {}
        return {"id": make_id("habit", title), "title": title,
                "doneDates": sorted(d for d, on in days.items() if on is True and _is_date(d))} if title else None

    def sleep(s):
        hours = s.get("hours")
        if not _is_date(s.get("date")) or isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 0 <= hours <= 24:
            return None
        minutes, quality = math.floor(hours * 60 + 0.5), _whole(s.get("quality"), 1, 5)
        return {"id": make_id("sleep", s["date"], minutes, quality), "date": s["date"], "minutes": minutes, "quality": quality}

    def diary(e):
        body, stamp = _text(e.get("text")), e.get("date") if isinstance(e.get("date"), str) else ""
        if not body or not _is_date(stamp[:10]):
            return None
        mood, tags = e.get("mood"), e.get("tags") if isinstance(e.get("tags"), list) else []
        return {"id": make_id("diary", stamp, body), "date": stamp[:10], "time": stamp[11:16] if _is_time(stamp[11:16]) else None,
                "mood": MOOD_LEVEL.get(mood) if isinstance(mood, str) else None, "text": body,
                "tags": [t for t in map(_text, tags) if t]}

    def wellbeing(b):
        stamp, score = b.get("date") if isinstance(b.get("date"), str) else "", _whole(b.get("score"), 1, 10)
        if not _is_date(stamp[:10]) or score is None:
            return None
        return {"id": make_id("wellbeing", stamp, score), "date": stamp[:10], "score": score}

    take("tasks", data.get("schedule"), task)
    take("goals", data.get("goals"), goal)
    take("habits", data.get("habits"), habit)
    if "sleep" in personal:
        take("sleep", data.get("sleep"), sleep)
    if "diary" in personal:
        take("diary", data.get("diary"), diary)
    if "wellbeing" in personal:
        take("wellbeing", data.get("burnout_checks"), wellbeing)
    return {
        "app": APP, "kind": KIND, "formatVersion": FORMAT_VERSION,
        "exportedAt": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": {name: len(items) for name, items in records.items()}, "left": left, "records": records,
    }


def to_json(file):
    return json.dumps(file, ensure_ascii=False, indent=2) + "\n"


def _esc(value):
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return re.sub(r"\r\n|\r|\n", r"\\n", value)


def _fold(line):
    """Lines longer than 75 bytes continue after a space (RFC 5545), never inside a character."""
    out, part, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8", "replace"))
        if size + width > (74 if out else 75):
            out.append(part)
            part, size = "", 0
        part += char
        size += width
    return "\r\n ".join([*out, part])


def to_ics(file):
    """What is still open, as a calendar: tasks on their day, goals on the day of their deadline.

    Times have no zone: they mean the reader's own.
    """
    stamp = re.sub(r"[-:]", "", file["exportedAt"])
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SelfDev//Transfer//RU", "CALSCALE:GREGORIAN"]

    def add(uid, title, day, time):
        compact = day.replace("-", "")
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@selfdev", f"DTSTAMP:{stamp}", f"SUMMARY:{_esc(title)}"])
        if time and time < "23:59":
            end = min(int(time[:2]) * 60 + int(time[3:]) + 15, 23 * 60 + 59)
            lines.extend([f"DTSTART:{compact}T{time.replace(':', '')}00", f"DTEND:{compact}T{end // 60:02d}{end % 60:02d}00",
                          "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(title)}", "TRIGGER:-PT0M", "END:VALARM"])
        else:
            following = (date.fromisoformat(day) + timedelta(days=1)).isoformat().replace("-", "")
            lines.extend([f"DTSTART;VALUE=DATE:{compact}", f"DTEND;VALUE=DATE:{following}"])
        lines.append("END:VEVENT")

    for t in file["records"]["tasks"]:
        if not t["done"]:
            add(t["id"], t["title"], t["date"], t["remindAt"])
    for g in file["records"]["goals"]:
        if not g["done"] and g["deadline"]:
            add(g["id"], f"Цель: {g['title']}", g["deadline"], None)
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(_fold, lines)) + "\r\n"
