import json, os, threading
from copy import deepcopy

FILE = "data.json"
_LOCK = threading.Lock()  # ponytail: process-local JSON lock; use SQLite if multi-process writes matter.

DEFAULT = {
    "schedule": [], "goals": [], "alarms": [], "events": [],
    "habits": [], "diary": [], "theme": "light",
    "water": [], "sleep": [], "books": [],
    "balance": {}, "achievements": [], "gratitude": [],
    "breathing_sessions": 0,
    # 🆕 AI-коуч
    "openai_key": "",
    "chat_history": [],   # [{role, content, timestamp}]
    "coach_model": "gpt-5.6-luna",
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
    for k, v in DEFAULT.items():
        data.setdefault(k, v)
    return data

def save(data):
    tmp = f"{FILE}.tmp"
    with _LOCK:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, FILE)
