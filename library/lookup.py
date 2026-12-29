"""Dictionary and single-word translation for the reader.

* Definitions: Wiktionary REST API (en.wiktionary.org covers many languages,
  Russian included), and dictionaryapi.dev as a second source for English.
* Translation: MyMemory (free, no key; small daily limit per address).
"""

import re
import urllib.parse

from library import net
from library.catalog import plain_text

fetch_json = net.get_json

TARGETS = {"ru": "Русский", "en": "English", "uz": "Oʻzbekcha", "de": "Deutsch", "fr": "Français", "es": "Español"}


def clean_word(word):
    word = (word or "").strip()
    word = re.sub(r"^[^\w]+|[^\w]+$", "", word)
    return word[:60]


def words_of(text, limit=40):
    """Distinct words of a paragraph, in order, for picking one."""
    seen, out = set(), []
    for word in re.findall(r"[^\W\d_][\w'’-]*", text or ""):
        key = word.lower()
        if len(word) > 1 and key not in seen:
            seen.add(key)
            out.append(word)
        if len(out) >= limit:
            break
    return out


def define(word, lang="en"):
    """[{"pos": str, "text": str}] — up to 6 meanings. Raises net.FetchError."""
    word = clean_word(word)
    if not word:
        raise ValueError("Выберите слово")
    lang = lang or "en"
    out, error = [], None
    try:
        raw = fetch_json("https://en.wiktionary.org/api/rest_v1/page/definition/"
                         + urllib.parse.quote(word.lower() if not word.isupper() else word, safe=""))
        entries = raw.get(lang) or (raw.get("en") if lang == "en" else None) or next(iter(raw.values()), [])
        for entry in entries or []:
            for definition in entry.get("definitions") or []:
                text = plain_text(definition.get("definition") or "", 400)
                if text:
                    out.append({"pos": entry.get("partOfSpeech") or "", "text": text})
                if len(out) >= 6:
                    return out
    except net.FetchError as e:
        error = e
    except (AttributeError, TypeError, StopIteration):
        pass
    if not out and lang == "en":
        try:
            raw = fetch_json("https://api.dictionaryapi.dev/api/v2/entries/en/" + urllib.parse.quote(word.lower(), safe=""))
            for entry in raw if isinstance(raw, list) else []:
                for meaning in entry.get("meanings") or []:
                    for definition in meaning.get("definitions") or []:
                        out.append({"pos": meaning.get("partOfSpeech") or "",
                                    "text": plain_text(definition.get("definition") or "", 400)})
                        if len(out) >= 6:
                            return out
        except net.FetchError as e:
            error = error or e
    if not out and error is not None and "не нашёл" not in str(error):
        raise error
    return out


def translate(word, source="en", target="ru"):
    """Translation of a word or short phrase. Raises net.FetchError."""
    word = (word or "").strip()[:200]
    if not word:
        raise ValueError("Выберите слово")
    source = source or "en"
    if source == target:
        target = "en" if source != "en" else "ru"
    url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(
        {"q": word, "langpair": f"{source}|{target}"})
    raw = fetch_json(url, ttl=30 * 24 * 3600)
    data = (raw or {}).get("responseData") or {}
    text = plain_text(data.get("translatedText") or "", 500)
    status = (raw or {}).get("responseStatus")
    if str(status) not in ("200", "None") or text.upper().startswith("MYMEMORY WARNING"):
        raise net.FetchError("Сервис перевода временно недоступен (дневной лимит или ошибка)")
    if not text:
        raise net.FetchError("Перевод не найден")
    return text
