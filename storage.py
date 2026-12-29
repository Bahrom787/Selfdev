"""Local JSON storage with validation, an automatic backup and export/restore.

* ``data.json`` holds the current records.
* ``data.backup.json`` is a copy of the last version that was saved correctly.
* If ``data.json`` cannot be read, the original file is kept as
  ``data.corrupt-<time>.json`` and the app falls back to the backup.
"""

import json
import os
import shutil
import threading
from copy import deepcopy
from datetime import datetime

FILE = os.path.join(os.environ.get("FLET_APP_STORAGE_DATA", ""), "data.json")
_LOCK = threading.RLock()  # ponytail: process-local JSON lock; use SQLite if multi-process writes matter.

AFTER_SAVE = []  # callbacks run after each successful save (the web build persists to the browser)

EXPORT_APP = "SelfDev"
EXPORT_FORMAT = 1

LIBRARY_SOURCES = ["gutenberg", "openlibrary", "google", "wikisource", "wikibooks", "standardebooks"]

# The e-library section (docs/library.md, section 1). Shared with the web build.
LIBRARY_VERSION = 2  # 2: Wikibooks joined the sources, conspects appeared
LIBRARY_DEFAULT = {
    "version": LIBRARY_VERSION,
    "goal_minutes": 20,
    "items": {},
    "collections": [],
    "conspects": [],
    "days": {},
    "sessions": [],
    "book_of_day": None,
    "prefs": {
        "categories": [],
        "languages": ["ru", "en"],
        "age": "adult",
        "sources": list(LIBRARY_SOURCES),
        "reminder": {"enabled": False, "time": "21:00"},
        "habit_link": True,
        "assistant": {"on": False, "kind": "lmstudio", "base_url": "", "model": ""},
        "reader": {"theme": "light", "font": "serif", "size": 18, "line": 1.6, "width": 680, "mode": "paged"},
    },
}

DEFAULT = {
    "schedule": [], "goals": [], "alarms": [], "events": [],
    "habits": [], "diary": [], "theme": "light",
    "water": [], "sleep": [], "books": [],
    "balance": {}, "achievements": [], "gratitude": [],
    "breathing_sessions": 0, "burnout_checks": [],
    "pomodoro": {}, "reduce_motion": False,
    "library": deepcopy(LIBRARY_DEFAULT),
}

# What went wrong during the last load(), for main.py to show:
# {"kind": "restored" | "reset", "message": str, "corrupt_copy": path or None}
LAST_PROBLEM = None


class InvalidData(ValueError):
    pass


def backup_file():
    return os.path.join(os.path.dirname(FILE), "data.backup.json")


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_items(data, key, fields):
    items = data.get(key, [])
    for item in items:
        if not isinstance(item, dict):
            raise InvalidData(f"В разделе «{key}» есть запись неверного вида")
        for field, kind in fields.items():
            if not isinstance(item.get(field), kind):
                raise InvalidData(f"В разделе «{key}» у записи нет поля «{field}»")


def validate(data):
    """Raise InvalidData if ``data`` does not look like SelfDev records."""
    if not isinstance(data, dict):
        raise InvalidData("Файл не похож на данные SelfDev")
    if not any(key in data for key in DEFAULT):
        raise InvalidData("В файле нет ни одного раздела SelfDev")
    for key, default in DEFAULT.items():
        if key in data and isinstance(default, (list, dict)) and not isinstance(data[key], type(default)):
            raise InvalidData(f"Раздел «{key}» имеет неверный формат")
    _require_items(data, "schedule", {"text": str, "date": str})
    _require_items(data, "habits", {"name": str, "days": dict})
    _require_items(data, "diary", {"text": str, "date": str})
    _require_items(data, "goals", {"text": str})
    _require_items(data, "water", {"date": str})
    _require_items(data, "alarms", {"time": str})
    _require_items(data, "sleep", {"date": str})
    if any(not _is_number(item["hours"]) if "hours" in item else True for item in data.get("sleep", [])):
        raise InvalidData("В разделе «sleep» у записи нет длительности")
    for day, count in data.get("pomodoro", {}).items():
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise InvalidData("Статистика Pomodoro имеет неверный формат")
    if data.get("theme", "light") not in ("light", "dark"):
        raise InvalidData("Неизвестная тема оформления")
    if "library" in data:
        _validate_library(data["library"])
    return data


def _validate_library(lib):
    if not isinstance(lib, dict):
        raise InvalidData("Раздел «library» имеет неверный формат")
    items = lib.get("items", {})
    if not isinstance(items, dict):
        raise InvalidData("Книги библиотеки записаны в неверном формате")
    for key, item in items.items():
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("title"), str):
            raise InvalidData("В библиотеке есть книга без названия или идентификатора")
    days = lib.get("days", {})
    if not isinstance(days, dict) or any(not _is_number(v) or v < 0 for v in days.values()):
        raise InvalidData("Время чтения по дням записано в неверном формате")
    sessions = lib.get("sessions", [])
    if not isinstance(sessions, list) or any(not isinstance(s, dict) for s in sessions):
        raise InvalidData("История чтения записана в неверном формате")
    if "goal_minutes" in lib:
        goal = lib["goal_minutes"]
        if not _is_number(goal) or not 1 <= goal <= 600:
            raise InvalidData("Цель чтения должна быть от 1 до 600 минут")
    for key, name in (("collections", "Коллекции библиотеки"), ("conspects", "Конспекты")):
        if key in lib and not isinstance(lib[key], list):
            raise InvalidData(f"{name} записаны в неверном формате")
    if "prefs" in lib and not isinstance(lib["prefs"], dict):
        raise InvalidData("Настройки библиотеки записаны в неверном формате")


def _fill(target, defaults):
    """Add missing keys from ``defaults`` (recursively for nested settings)."""
    for key, value in defaults.items():
        if key not in target:
            target[key] = deepcopy(value)
        elif isinstance(value, dict) and value and isinstance(target[key], dict):
            _fill(target[key], value)
    return target


def library_defaults(lib):
    """Complete a library section from an older copy without touching what is there."""
    # A library kept from an earlier version: nothing is rewritten, the new source is switched on once.
    if lib and (not _is_number(lib.get("version")) or lib["version"] < 2):
        sources = lib["prefs"].get("sources") if isinstance(lib.get("prefs"), dict) else None
        if isinstance(sources, list) and "wikibooks" not in sources:
            sources.append("wikibooks")
        lib["version"] = LIBRARY_VERSION
    _fill(lib, LIBRARY_DEFAULT)
    # In place: a caller may hold the list from an earlier call and add to it.
    lib["conspects"][:] = [c for c in lib["conspects"] if isinstance(c, dict) and isinstance(c.get("id"), str)
                           and isinstance(c.get("text"), str)]
    if not isinstance(lib.get("book_of_day"), (dict, type(None))):
        lib["book_of_day"] = None
    lib["collections"][:] = [c for c in lib["collections"] if isinstance(c, dict) and isinstance(c.get("id"), str)]
    return lib


def _with_defaults(data):
    for key, value in DEFAULT.items():
        if key not in data:
            data[key] = deepcopy(value)
    library_defaults(data["library"])
    return data


def _set_aside_library(data):
    """Until December 2026 nothing checked the library section, so a damaged one can be stored. It must not take the
    diary and the tasks down with it: it moves aside, whole, and the library starts empty."""
    if isinstance(data, dict) and "library" in data:
        try:
            _validate_library(data["library"])
        except InvalidData:
            kept = data.get("library_damaged")
            data["library_damaged"] = (kept if isinstance(kept, list) else []) + [data.pop("library")]
            return True
    return False


def _read(path):
    global LAST_PROBLEM
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if _set_aside_library(data):
        LAST_PROBLEM = {"kind": "library", "corrupt_copy": None,
                        "message": "Раздел библиотеки был повреждён. Он отложен целиком, остальные записи на месте."}
    return _with_defaults(validate(data))


def _keep_corrupt_copy():
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = os.path.join(os.path.dirname(FILE), f"data.corrupt-{stamp}")
    path, n = f"{base}.json", 1
    while os.path.exists(path):
        n += 1
        path = f"{base}-{n}.json"
    shutil.copy2(FILE, path)
    return path


_READ_ERRORS = (OSError, UnicodeDecodeError, json.JSONDecodeError, InvalidData)


def load():
    global LAST_PROBLEM
    with _LOCK:
        if not os.path.exists(FILE):
            return _with_defaults(deepcopy(DEFAULT))
        try:
            return _read(FILE)
        except _READ_ERRORS:
            pass
        # The main file is unreadable: keep the original, then fall back to the backup.
        try:
            corrupt = _keep_corrupt_copy()
        except OSError:
            corrupt = None
        try:
            data = _read(backup_file())
            kind, message = "restored", "Файл данных повреждён. Записи загружены из последней резервной копии."
        except _READ_ERRORS:
            data = deepcopy(DEFAULT)
            kind, message = "reset", "Файл данных повреждён, а резервной копии нет. Приложение открыто с пустыми данными."
        if corrupt:
            # The original is safe in its own file, so the main file can be repaired.
            _write(FILE, data)
        LAST_PROBLEM = {"kind": kind, "message": message, "corrupt_copy": corrupt}
    if corrupt:
        _notify_saved()
    return data


def _write(path, data):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def save(data):
    with _LOCK:
        if os.path.exists(FILE):
            try:
                _read(FILE)
            except _READ_ERRORS:
                _keep_corrupt_copy()  # never overwrite an unreadable file without a copy
        _write(FILE, data)
        # The file we just wrote is the latest correct version.
        _write(backup_file(), data)
    _notify_saved()


def _notify_saved():
    for callback in list(AFTER_SAVE):
        try:
            callback()
        except Exception:  # a failed copy elsewhere must never break saving
            pass


def export_bytes(data=None):
    data = dict(load() if data is None else data)
    data.pop("openai_key", None)  # a key left by an old version must not travel in a file; it stays in data.json
    payload = {
        "app": EXPORT_APP,
        "format": EXPORT_FORMAT,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "data": data,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def parse_backup(raw):
    """Return validated records from exported bytes, or raise InvalidData."""
    try:
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise InvalidData("Файл не читается как резервная копия SelfDev") from None
    if isinstance(payload, dict) and payload.get("app") == EXPORT_APP:
        if payload.get("format") != EXPORT_FORMAT:
            raise InvalidData("Копия сделана в неизвестной версии формата")
        payload = payload.get("data")
    return _with_defaults(validate(payload))


def restore(raw):
    """Replace the records with a backup. If the backup is invalid, nothing changes."""
    data = parse_backup(raw)
    save(data)
    return data


def format_hours(hours):
    """7.5 -> «7 ч 30 мин»; old whole-hour records keep working."""
    minutes = round(float(hours) * 60 / 30) * 30
    h, m = divmod(int(minutes), 60)
    if h and m:
        return f"{h} ч {m} мин"
    return f"{h} ч" if h or not m else f"{m} мин"


def today_key():
    return datetime.now().date().isoformat()
