"""The library's data rules without a window: rights, whole wiki books, conspects, search, old and damaged data,
and the same answers from the desktop and the web code. Run: python tests/test_library.py (needs only Node)."""
import json
import os
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import storage  # noqa: E402
from library import catalog, formats, net, reading  # noqa: E402


def web(script, value=None):
    """Run a line of the web code in Node and return its JSON answer."""
    code = f"const LC=require({json.dumps(str(ROOT / 'web/library-core.js'))});" \
           "const input=JSON.parse(require('fs').readFileSync(0,'utf8'));" \
           f"process.stdout.write(JSON.stringify((()=>{{{script}}})()));"
    return json.loads(subprocess.run(["node", "-e", code], input=json.dumps(value), capture_output=True, text=True,
                                     encoding="utf-8", check=True).stdout)


def check_same_catalog():
    ours, theirs = catalog.starter_shelf(), web("return LC.starterShelf()")
    keys = ("id", "title", "authors", "lang", "source", "source_url", "categories", "year", "rights", "access")
    pick = lambda shelf: [{k: r[k] for k in keys} for r in shelf]  # noqa: E731
    fixed = [dict(r, source_url=r["source_url"].replace("(", "%28").replace(")", "%29")) for r in pick(theirs)]
    assert pick(ours) == fixed
    assert web("return [LC.SOURCES, Object.keys(LC.RIGHTS), LC.LIBRARY_DEFAULT]") == \
        [catalog.SOURCES, list(catalog.RIGHTS), storage.LIBRARY_DEFAULT]


def check_whole_wiki_book():
    """A book kept on many pages arrives whole, in order; a failed chapter is named, not dropped in silence."""
    link = lambda t, cls="": f'<li><a href="/wiki/{t}" {cls}>x</a></li>'  # noqa: E731
    busy = ["Книга/Том 1"]  # the source asks to slow down once: the book still arrives whole
    pages = {
        "Книга": "<p>Оглавление</p>" + link("Книга/Том_1") + link("Книга/Пролог") + link("Чужая") +
                 link("Книга/Нет", 'class="new"'),
        "Книга/Том 1": link("Книга/Том_1/Б") + link("Книга/Том_1/А"),
        "Книга/Том 1/Б": "<p>Текст Б</p>" + "б" * 100, "Книга/Том 1/А": "<p>Текст А</p>", "Книга/Пролог": None,
    }

    def fake(url, **_):
        title = dict(p.split("=", 1) for p in url.split("?")[1].split("&"))["page"]
        title = __import__("urllib.parse", fromlist=["x"]).unquote_plus(title)
        if title in busy:
            busy.remove(title)
            raise net.RateLimited("429")
        if pages[title] is None:
            raise net.FetchError("503")
        return {"parse": {"title": title, "text": pages[title]}}

    old, catalog.fetch_json = catalog.fetch_json, fake
    old_sleep, catalog.time.sleep = catalog.time.sleep, lambda seconds: None
    try:
        raw = catalog.fetch_wiki({**catalog.wiki_record("wikisource", "ru", "Книга"), "title": "Книга & Ко"})
    finally:
        catalog.fetch_json, catalog.time.sleep = old, old_sleep
    assert busy == []
    doc = formats.parse_document(raw, "wiki.html")
    text = [b["text"] for c in doc["chapters"] for b in c["blocks"]]
    assert doc["title"] == "Книга & Ко" and "Оглавление" not in text
    order = [next(i for i, t in enumerate(text) if t.startswith(x)) for x in ("Текст Б", "Текст А", "Эта глава не")]
    assert order == sorted(order), text


def sample():
    data = {"library": {}}
    rec = dict(catalog.starter_shelf()[0])
    reading.add_to_library(data, rec, "reading")
    reading.add_highlight(data, rec["id"], 1, 4, "Вторая мысль\nс новой строки", start=3, note="Моё мнение")
    reading.add_highlight(data, rec["id"], 0, 2, "Ещё первая мысль")
    reading.add_note(data, rec["id"], 1, 4, "Своими словами")
    return data, rec["id"]


def check_conspects():
    data, book = sample()
    conspect = reading.collect_marks(data, book, names=["Предисловие"])
    assert conspect["text"] == ("# Герой нашего времени\n\nМихаил Лермонтов\n\n## Предисловие\n\n> Ещё первая мысль\n\n"
                                "## Глава 2\n\nСвоими словами\n\n> Вторая мысль\n> с новой строки\n\nМоё мнение\n")
    same = deepcopy(data)
    same["library"]["conspects"] = []
    assert web("return LC.collectMarks(input[0], input[1], '', ['Предисловие']).text", [same, book]) == conspect["text"]

    # The reader's own words stay as they are: only new marks are added, once.
    reading.save_conspect(data, conspect["id"], title="Мой Лермонтов", text="Переписал всё сам")
    assert reading.collect_marks(data, book, conspect["id"])["text"] == "Переписал всё сам"
    reading.add_note(data, book, 5, 0, "Новое")
    again = reading.collect_marks(data, book, conspect["id"])
    assert again["text"] == "Переписал всё сам\n\n## Глава 6\n\nНовое\n" and again["title"] == "Мой Лермонтов"
    assert len(data["library"]["conspects"]) == 1

    # Removing the book leaves the conspect.
    reading.remove_item(data, book)
    assert reading.conspects_of(data)[0]["text"].startswith("Переписал") and storage.library_defaults(data["library"])
    try:
        reading.save_conspect(data, text="я" * (reading.CONSPECT_LIMIT + 1))
    except ValueError:
        pass
    else:
        raise AssertionError("too long a conspect accepted")
    reading.delete_conspect(data, conspect["id"])
    assert data["library"]["conspects"] == []


def check_search():
    data, book = sample()
    reading.collect_marks(data, book)
    for query, books, conspects, marks in (("ЛЕРМОНТОВ герой", 1, 1, 0), ("еще мысль", 0, 1, 1), ("мнение", 0, 1, 1),
                                           ("нет такого", 0, 0, 0), ("  ", 0, 0, 0)):
        found = reading.search_library(data, query)
        assert [len(found[k]) for k in ("books", "conspects", "marks")] == [books, conspects, marks], query
        assert web("const r=LC.searchLibrary(input[0],input[1]);return [r.books.length,r.conspects.length,r.marks.length]",
                   [data, query]) == [books, conspects, marks], query
    chapters = [["Тихий вечер.", ""], ["Ещё один тихий, но тёмный вечер у реки " + "и дальше " * 20]]
    found = reading.search_text(chapters, "темный ТИХИЙ")
    assert found["count"] == 1 and found["hits"][0]["chapter"] == 1 and found["hits"][0]["hit"] == "тихий"
    assert web("return LC.searchText(input,'темный ТИХИЙ')", chapters) == found
    assert reading.search_text([["вечер"] * 9], "вечер")["count"] == 9


def check_old_and_damaged_data():
    """Records from before the library left, and what was stored while nothing checked them."""
    kept = {"version": 1, "goal_minutes": 35, "items": {"google:x": {
        "id": "google:x", "title": "Старая книга", "access": "partial", "progress": 0.4,
        "highlights": [{"id": "h", "chapter": 0, "block": 1, "text": "Мысль", "color": "blue"}]}},
        "collections": [{"id": "c-1", "name": "Полка"}], "days": {"2026-12-13": 1260},
        "prefs": {"sources": ["google"], "age": "teen"}, "future": [1]}
    tasks = [{"text": "Задача", "date": "2026-12-20", "done": False}]
    old_file, old_problem = storage.FILE, storage.LAST_PROBLEM
    with tempfile.TemporaryDirectory() as folder:
        storage.FILE = os.path.join(folder, "data.json")
        try:
            Path(storage.FILE).write_text(json.dumps({"schedule": tasks, "library": kept, "books": [{"title": "Б"}]}),
                                          encoding="utf-8")
            storage.LAST_PROBLEM = None
            data = storage.load()
            assert storage.LAST_PROBLEM is None and data["schedule"] == tasks and data["books"] == [{"title": "Б"}]
            for key in ("items", "collections", "days", "goal_minutes", "future"):
                assert data["library"][key] == kept[key], key
            assert data["library"]["prefs"]["sources"] == ["google", "wikibooks"]
            assert web("LC.lib(input);return input.library", {"library": kept}) == data["library"]
            storage.save(data)
            copy = json.loads(storage.export_bytes())["data"]
            assert copy["library"] == data["library"] and storage.parse_backup(storage.export_bytes()) == data

            # A damaged library moves aside, whole; tasks and the rest open as usual and the original stays in the file.
            for bad in ({"items": []}, [], {"days": {"2026-01-01": -5}}):
                Path(storage.FILE).write_text(json.dumps({"schedule": tasks, "library": bad}), encoding="utf-8")
                storage.LAST_PROBLEM = None
                data = storage.load()
                assert storage.LAST_PROBLEM["kind"] == "library" and data["schedule"] == tasks
                assert data["library_damaged"] == [bad] and data["library"]["items"] == {}
                storage.save(data)
                assert storage.load()["library_damaged"] == [bad]
        finally:
            storage.FILE, storage.LAST_PROBLEM = old_file, old_problem


for check in (check_same_catalog, check_whole_wiki_book, check_conspects, check_search, check_old_and_damaged_data):
    check()
print("library rules: ok")
