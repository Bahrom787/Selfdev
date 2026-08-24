import json, os
from copy import deepcopy

FILE = "data.json"

DEFAULT = {
    "schedule": [], "goals": [], "alarms": [], "events": [],
    "habits": [], "diary": [], "theme": "light",
    "water": [], "sleep": [], "books": [],
    "balance": {}, "achievements": [], "gratitude": [],
    # 🆕 AI-коуч
    "openai_key": "",
    "chat_history": [],   # [{role, content, timestamp}]
    "coach_model": "gpt-4o-mini",  # или gpt-4o, gpt-3.5-turbo
}

def load():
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
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)