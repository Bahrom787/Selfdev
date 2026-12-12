import json, os, threading
from copy import deepcopy

FILE = os.path.join(os.environ.get("FLET_APP_STORAGE_DATA", ""), "data.json")
_LOCK = threading.Lock()  # ponytail: process-local JSON lock; use SQLite if multi-process writes matter.

DEFAULT = {
    "schedule": [], "goals": [], "alarms": [], "events": [],
    "habits": [], "diary": [], "theme": "light",
    "water": [], "sleep": [], "books": [],
    "balance": {}, "achievements": [], "gratitude": [],
    "breathing_sessions": 0, "burnout_checks": [],
}

def load():
    with _LOCK:
        if not os.path.exists(FILE):
            return deepcopy(DEFAULT)
        try:
            with open(FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            return deepcopy(DEFAULT)
    if not isinstance(data, dict):
        return deepcopy(DEFAULT)
    for k, v in DEFAULT.items():
        if k not in data:
            data[k] = deepcopy(v)
    return data

def save(data):
    tmp = f"{FILE}.tmp"
    with _LOCK:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, FILE)
