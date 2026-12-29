"""The 19 library categories (docs/library.md, section 3).

Each category knows how to ask every source for its books and which words in a
book's subjects put the book into it.
"""

import re

# id, label, icon, Gutendex topic, Open Library query, Google Books query,
# Wikisource search words by language, subject keywords (lower case, English and Russian).
_TABLE = [
    ("self_dev", "Саморазвитие", "🌱", "self-culture", 'subject:"self-help"', 'subject:"Self-Help"',
     {"ru": "саморазвитие", "en": "self-improvement"},
     ["self-help", "self help", "self-improvement", "self-culture", "self-realization", "personal development",
      "success", "conduct of life", "motivation", "саморазвит", "самосовершенств", "личностный рост",
      "мотивац", "успех"]),
    ("psychology", "Психология", "🧠", "psychology", "subject:psychology", "subject:Psychology",
     {"ru": "психология", "en": "psychology"},
     ["psychology", "psychological", "mental health", "emotions", "психолог", "эмоци"]),
    ("philosophy", "Философия", "🏛️", "philosophy", "subject:philosophy", "subject:Philosophy",
     {"ru": "философия", "en": "philosophy"},
     ["philosophy", "philosophical", "ethics", "metaphysics", "философ", "этика"]),
    ("stoicism", "Стоицизм", "🗿", "stoics", "subject:stoics", "stoicism",
     {"ru": "стоики", "en": "stoicism"},
     ["stoic", "seneca", "epictetus", "marcus aurelius", "стоик", "стоиц", "сенека", "эпиктет", "марк аврелий"]),
    ("productivity", "Продуктивность", "⚡", "conduct of life", 'subject:"time management"',
     'subject:"Self-Help" productivity', {"ru": "продуктивность", "en": "productivity"},
     ["time management", "productivity", "efficiency", "habit", "тайм-менеджмент", "продуктивност",
      "эффективност", "привычк"]),
    ("business", "Бизнес и предпринимательство", "💼", "business", "subject:business",
     'subject:"Business & Economics"', {"ru": "предпринимательство", "en": "business"},
     ["business", "entrepreneur", "management", "marketing", "commerce", "бизнес", "предприним",
      "менеджмент", "маркетинг", "торговл"]),
    ("finance", "Финансовая грамотность", "💰", "finance", 'subject:"personal finance"',
     'subject:"Business & Economics" personal finance', {"ru": "финансы", "en": "finance"},
     ["finance", "money", "investment", "investing", "banking", "wealth", "economics", "финанс", "деньг",
      "инвест", "экономик", "богатств"]),
    ("programming", "Программирование", "💻", "computer", 'subject:"computer programming"',
     'subject:Computers programming', {"ru": "программирование", "en": "programming"},
     ["programming", "computer program", "software", "python", "javascript", "algorithms", "computers",
      "программирован", "алгоритм", "компьютер"]),
    ("ai", "Искусственный интеллект", "🤖", None, 'subject:"artificial intelligence"',
     '"artificial intelligence"', {"ru": "искусственный интеллект", "en": "artificial intelligence"},
     ["artificial intelligence", "machine learning", "neural network", "robotics", "искусственный интеллект",
      "машинное обучение", "нейросет", "нейронн", "робот"]),
    ("science", "Наука и технологии", "🔬", "science", "subject:science", "subject:Science",
     {"ru": "наука", "en": "science"},
     ["science", "physics", "chemistry", "biology", "astronomy", "technology", "engineering", "inventions",
      "наук", "физик", "хими", "биолог", "астроном", "технолог", "техник", "изобретен"]),
    ("math", "Математика", "📐", "mathematics", "subject:mathematics", "subject:Mathematics",
     {"ru": "математика", "en": "mathematics"},
     ["mathematic", "algebra", "geometry", "calculus", "arithmetic", "statistics", "математ", "алгебр",
      "геометр", "арифметик", "статистик"]),
    ("history", "История", "📜", "history", "subject:history", "subject:History",
     {"ru": "история", "en": "history"},
     ["history", "historical", "civilization", "истори", "войн", "цивилизац"]),
    ("biography", "Биографии", "👤", "biography", "subject:biography", 'subject:"Biography & Autobiography"',
     {"ru": "биография", "en": "biography"},
     ["biography", "autobiography", "memoir", "diaries", "letters", "биограф", "мемуар", "воспоминан",
      "дневник", "жизнь замечательных"]),
    ("fiction", "Художественная литература", "📖", "fiction", "subject:fiction", "subject:Fiction",
     {"ru": "роман", "en": "novel"},
     ["fiction", "novel", "short stories", "stories", "роман", "повест", "рассказ", "художествен", "проза"]),
    ("classics", "Классическая литература", "🎩", "literature", "subject:classics", 'subject:"Literary Collections"',
     {"ru": "классическая литература", "en": "classic literature"},
     ["classic", "classics", "literature", "harvard classics", "best books ever", "poetry", "drama",
      "классик", "литератур", "поэзи", "стихотворен", "драм"]),
    ("scifi", "Фантастика", "🚀", "science fiction", 'subject:"science fiction"', 'subject:Fiction "science fiction"',
     {"ru": "фантастика", "en": "science fiction"},
     ["science fiction", "fantasy", "outer space", "interplanetary", "time travel", "utopia", "dystopia", "фантаст", "фэнтези",
      "утопи", "антиутопи"]),
    ("detective", "Детективы", "🕵️", "detective", 'subject:"detective and mystery stories"',
     'subject:Fiction detective', {"ru": "детектив", "en": "detective"},
     ["detective", "mystery", "crime", "sherlock", "murder", "детектив", "преступлен", "сыщик", "убийств"]),
    ("languages", "Изучение иностранных языков", "🗣️", "language", 'subject:"foreign languages"',
     'subject:"Foreign Language Study"', {"ru": "иностранный язык", "en": "language learning"},
     ["foreign language", "language and languages", "grammar", "phrase book", "dictionar", "textbooks for foreign",
      "english language", "иностранн", "грамматик", "разговорник", "словар", "изучение языка", "язык"]),
    ("education", "Образование", "🎓", "education", "subject:education", "subject:Education",
     {"ru": "образование", "en": "education"},
     ["education", "teaching", "study and teaching", "pedagog", "learning", "school", "образован", "педагог",
      "обучен", "учебн", "школ"]),
]

CATEGORIES = [
    {"id": cid, "label": label, "icon": icon, "gutendex": topic, "openlibrary": ol, "google": google,
     "wikisource": ws, "keywords": keywords}
    for cid, label, icon, topic, ol, google, ws, keywords in _TABLE
]
BY_ID = {c["id"]: c for c in CATEGORIES}
IDS = [c["id"] for c in CATEGORIES]

# Subjects for the "kids" age mode and words that keep a book out of the "teen" mode.
KIDS_WORDS = ["juvenile", "children", "child's", "fairy tale", "nursery", "picture book", "for kids",
              "детск", "для детей", "сказк", "школьник"]
HORROR_WORDS = ["horror", "ghost stories", "vampire", "ужас", "хоррор", "вампир"]
MATURE_WORDS = ["erotica", "erotic", "sex instruction", "pornograph", "эротик", "18+"]


def label(cid):
    return BY_ID[cid]["label"] if cid in BY_ID else cid


def _text(subjects):
    return " | ".join(str(s) for s in subjects or []).lower().replace("ё", "е")


def classify(subjects, title=""):
    """Return the category ids that the subjects (and title) point to."""
    text = _text(list(subjects or []) + ([title] if title else []))
    if not text.strip():
        return []
    found = []
    for cat in CATEGORIES:
        haystack = text
        if cat["id"] == "science":
            haystack = haystack.replace("science fiction", "")
        if cat["id"] == "languages":
            # "Russian literature", "English fiction": a language name alone is not language study.
            haystack = re.sub(r"\b(english|russian|french|german) (literature|fiction|poetry|drama)", "", haystack)
            haystack = haystack.replace("русский язык и литература", "")
        if any(word.replace("ё", "е") in haystack for word in cat["keywords"]):
            found.append(cat["id"])
    if "scifi" in found and "fiction" not in found:
        found.append("fiction")
    if "detective" in found and "fiction" not in found:
        found.append("fiction")
    return found


def has_words(subjects, words):
    text = _text(subjects)
    return any(w in text for w in words)


def is_mature(subjects):
    return has_words(subjects, MATURE_WORDS)
