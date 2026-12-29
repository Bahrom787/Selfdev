import asyncio
import os
import tempfile
from copy import deepcopy
from datetime import datetime
from inspect import iscoroutinefunction
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import flet as ft
import storage

SAMPLE = deepcopy(storage.DEFAULT)
SAMPLE.update(
    {
        "schedule": [{"text": "Тестовая задача", "date": "2026-08-25", "done": False}],
        "goals": [{"text": "Тестовая цель", "deadline": "2026-12-31"}],
        "alarms": [{"time": "09:00", "label": "Подъем"}],
        "habits": [{"name": "Чтение", "streak": 2, "days": {"2026-08-24": True, "2026-08-25": True}}],
        "diary": [{"date": "2026-08-25 09:00", "mood": "🙂", "text": "Запись", "tags": ["тест"]}],
        "water": [{"date": "2026-08-25", "glasses": 8}],
        "sleep": [{"date": "2026-08-25", "hours": 7, "quality": 4}],
        "books": [{"title": "Книга", "author": "Автор", "status": "📖 Читаю", "pages": 10, "total": 100}],
        "balance": {"health": 7, "career": 6, "love": 5, "family": 8, "friends": 6, "money": 4, "growth": 9, "fun": 5},
        "breathing_sessions": 1,
    }
)


def fake_load():
    return deepcopy(SAMPLE)


def fake_save(data):
    SAMPLE.clear()
    SAMPLE.update(deepcopy(data))


def patch_storage(*modules):
    for module in modules:
        if hasattr(module, "load"):
            module.load = fake_load
        if hasattr(module, "save"):
            module.save = fake_save


def check_storage_roundtrip():
    old_file = storage.FILE
    with tempfile.TemporaryDirectory() as directory:
        storage.FILE = os.path.join(directory, "data.json")
        try:
            storage.save({"theme": "dark"})
            data = storage.load()
            assert data["theme"] == "dark"
            data["habits"].append({"name": "Черновик"})
            assert storage.load()["habits"] == []
            assert not os.path.exists(f"{storage.FILE}.tmp")
        finally:
            storage.FILE = old_file


def check_backup_and_restore():
    """Section 5 of the brief: backup, corrupt file, export and restore."""
    old_file, old_problem = storage.FILE, storage.LAST_PROBLEM
    with tempfile.TemporaryDirectory() as directory:
        storage.FILE = os.path.join(directory, "data.json")
        try:
            data = storage.load()
            data["diary"].insert(0, {"date": "2026-12-12 10:00", "mood": "🙂", "text": "Тест копии", "tags": []})
            data["habits"].append({"name": "Зарядка", "streak": 1, "days": {"2026-12-12": True}})
            storage.save(data)
            assert os.path.exists(storage.backup_file())
            exported = storage.export_bytes()

            # Clean start: restore the exported copy.
            os.remove(storage.FILE)
            os.remove(storage.backup_file())
            assert storage.load()["diary"] == []
            restored = storage.restore(exported)
            assert restored["diary"][0]["text"] == "Тест копии"
            assert storage.load()["habits"][0]["name"] == "Зарядка"

            # An invalid copy changes nothing.
            for bad in (b"not json", b'{"app": "SelfDev", "format": 1, "data": {"diary": "x"}}',
                        b'[1, 2]', b'{"hello": 1}', b'{"sleep": [{"date": "2026-01-01"}]}'):
                try:
                    storage.restore(bad)
                except storage.InvalidData:
                    pass
                else:
                    raise AssertionError(f"invalid copy accepted: {bad!r}")
            assert storage.load()["diary"][0]["text"] == "Тест копии"

            # Plain old data.json files can be restored too.
            storage.restore(b'{"habits": [], "diary": [], "sleep": [{"date": "2026-01-01", "hours": 7}]}')
            assert storage.load()["sleep"][0]["hours"] == 7
            storage.restore(exported)

            # A corrupt main file: the original is kept, records come from the backup.
            with open(storage.FILE, "w", encoding="utf-8") as f:
                f.write('{"diary": [ broken')
            storage.LAST_PROBLEM = None
            data = storage.load()
            problem = storage.LAST_PROBLEM
            assert problem and problem["kind"] == "restored"
            assert data["diary"][0]["text"] == "Тест копии"
            with open(problem["corrupt_copy"], encoding="utf-8") as f:
                assert f.read() == '{"diary": [ broken'
            # Saving after that does not lose the original file.
            storage.save(data)
            assert os.path.exists(problem["corrupt_copy"])

            # No backup either: empty start, original still kept.
            with open(storage.FILE, "w", encoding="utf-8") as f:
                f.write("garbage")
            os.remove(storage.backup_file())
            storage.LAST_PROBLEM = None
            assert storage.load()["diary"] == []
            assert storage.LAST_PROBLEM["kind"] == "reset"
            with open(storage.LAST_PROBLEM["corrupt_copy"], encoding="utf-8") as f:
                assert f.read() == "garbage"
        finally:
            storage.FILE, storage.LAST_PROBLEM = old_file, old_problem


def check_restart_persistence():
    """Sleep 7.5 h and a finished focus block survive a restart (real files)."""
    from pages import dashboard, pomodoro, sleep

    old_file = storage.FILE
    with tempfile.TemporaryDirectory() as directory:
        storage.FILE = os.path.join(directory, "data.json")
        try:
            page = sleep.SleepPage()
            page.hours.value = 7.5
            page.save_entry(None)
            pomodoro.record_focus_session()
            # "Restart": new screens read everything back from disk.
            again = sleep.SleepPage()
            assert again.history.controls[0].content.controls[0].controls[1].value == "7 ч 30 мин"
            home = dashboard.DashboardPage(lambda page: None)
            assert home.cards[3].content.controls[1].value == "7 ч 30 мин"
            assert home.focus_card.content.controls[1].value == "1"
            assert pomodoro.PomodoroPage().sessions_text.value == "Фокус-сессий сегодня: 1"
        finally:
            storage.FILE = old_file


def check_web_storage():
    """Web build: records survive a page reload through the browser's storage."""
    import asyncio

    import web_store

    class FakePrefs(dict):
        async def get(self, key):
            return dict.get(self, key)

        async def set(self, key, value):
            self[key] = value
            return True

    async def run(prefs):
        assert await web_store.restore_files(prefs) == []
        data = storage.load()
        data["habits"].append({"name": "Бег", "days": {}})
        storage.save(data)
        await web_store.persist(prefs)
        # A reload empties the in-memory file system.
        os.remove(storage.FILE)
        os.remove(storage.backup_file())
        await web_store.restore_files(prefs)
        assert storage.load()["habits"][0]["name"] == "Бег"
        # Damaged stored data: the original is kept and the backup is used.
        prefs["selfdev:data"] = "{broken"
        await web_store.restore_files(prefs)
        assert storage.load()["habits"][0]["name"] == "Бег"
        await web_store.persist(prefs)
        assert prefs["selfdev:corrupt"] == "{broken"

    old_file, old_problem = storage.FILE, storage.LAST_PROBLEM
    with tempfile.TemporaryDirectory() as directory:
        storage.FILE = os.path.join(directory, "data.json")
        try:
            asyncio.run(run(FakePrefs()))
        finally:
            storage.FILE, storage.LAST_PROBLEM = old_file, old_problem


def check_sleep_format():
    assert storage.format_hours(7.5) == "7 ч 30 мин"
    assert storage.format_hours(7) == "7 ч"
    assert storage.format_hours(0.5) == "30 мин"


def check_navigation():
    import main as app

    class TestPage(SimpleNamespace):
        def add(self, root):
            self.root = root

        def update(self):
            pass

        def run_task(self, handler):
            assert iscoroutinefunction(handler)
            return SimpleNamespace(cancel=lambda: None)

        async def show_drawer(self):
            self.drawer_open = True

        async def close_drawer(self):
            self.drawer_open = False

    for platform, width in [(ft.PagePlatform.ANDROID, 320), (ft.PagePlatform.IOS, 390),
                            (ft.PagePlatform.WINDOWS, 1180)]:
        page = TestPage(platform=platform, width=width, web=False, window=SimpleNamespace())
        app.main(page)
        header, body, navigation = page.root.content.controls
        sidebar, main_area = body.controls
        frozen_note, stack = main_area.controls
        pattern, content = stack.controls
        assert len(page.drawer.controls) == 19
        assert pattern.visible
        assert isinstance(content.content, app.DashboardPage)
        assert navigation.visible == (width < 760)
        assert header.visible == navigation.visible
        assert sidebar.visible != navigation.visible
        navigation.selected_index = 1
        asyncio.run(navigation.on_change(SimpleNamespace(control=navigation)))
        assert isinstance(content.content, app.LibraryPage)
        navigation.selected_index = 2
        asyncio.run(navigation.on_change(SimpleNamespace(control=navigation)))
        assert isinstance(content.content, app.SchedulePage)
        navigation.selected_index = 4
        asyncio.run(navigation.on_change(SimpleNamespace(control=navigation)))
        assert page.drawer_open and navigation.selected_index == 2
        for index in range(19):
            page.drawer.selected_index = index
            asyncio.run(page.drawer.on_change(SimpleNamespace(control=page.drawer)))
            assert not page.drawer_open
            assert header.content.controls[1].value == page.drawer.controls[index].label
            assert pattern.visible == (index == 0)
            assert frozen_note.visible == (header.content.controls[1].value in (
                "Задачи", "Календарь", "Цели", "Привычки", "Сон", "Дневник", "Настроение"))
        if platform == ft.PagePlatform.WINDOWS:
            page.width = 600
            page.on_resize(None)
            assert navigation.visible and not sidebar.visible


async def check_pomodoro(timer):
    updates = asyncio.Queue()
    timer.seconds = timer.total_seconds = 2.25
    with patch.object(timer, "update", side_effect=lambda: updates.put_nowait(timer.display.value)):
        await timer.start_btn.on_click(None)
        await timer.start_btn.on_click(None)
        assert timer.running and timer.start_btn.disabled

        seen = []
        async with asyncio.timeout(5):
            while not seen or seen[-1] != "00:01":
                value = await updates.get()
                if not seen or seen[-1] != value:
                    seen.append(value)
        assert seen == ["00:03", "00:02", "00:01"]

        await timer.pause_btn.on_click(None)
        remaining = timer.seconds
        await asyncio.sleep(0.15)
        assert 0 < remaining <= 1 and timer.seconds == remaining
        assert not timer.running and timer.pause_btn.disabled
        assert timer.start_btn.content == "Продолжить" and not timer.frame.running
        await timer.start_btn.on_click(None)
        assert timer.frame.running
        await asyncio.wait_for(timer._timer_task, timeout=3)
        assert timer.display.value == "00:00"
        assert timer.sessions == 1 and not timer.running
        assert timer.sessions_text.value == "Фокус-сессий сегодня: 1"
        await timer.start_btn.on_click(None)
        assert timer.sessions == 1 and not timer.running

        # A finished break does not count as a focus session.
        timer.set_mode("short")
        timer.seconds = timer.total_seconds = 0.2
        await timer.start_btn.on_click(None)
        await asyncio.wait_for(timer._timer_task, timeout=3)
        assert timer.sessions == 1

        # Reset of an unfinished focus block does not count either.
        timer.set_mode("focus")
        await timer.start_btn.on_click(None)
        await timer.reset_btn.on_click(None)
        assert timer.sessions == 1 and not timer.running

        await timer.reset_btn.on_click(None)
        await timer.start_btn.on_click(None)
        short_mode = timer.mode_cards["short"][0]
        await short_mode.on_click(SimpleNamespace(control=short_mode))
        await asyncio.sleep(0)
        assert timer.display.value == "05:00" and not timer.running


def check_home_and_habits(dashboard, habits, settings):
    saved = deepcopy(SAMPLE)
    # Empty home shows "Добавить первую задачу", which opens the task form.
    SAMPLE["schedule"] = []
    home = dashboard.DashboardPage(lambda page: None)
    texts = []

    def walk(control):
        for attr in ("content", "controls"):
            value = getattr(control, attr, None)
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, str):
                    texts.append(child)
                elif child is not None:
                    walk(child)

    walk(home)
    assert "Добавить первую задачу" in texts
    home.open_task_dialog()
    home.task_form.task_field.value = ""
    assert home.task_form.add(None) is False and home.task_form.task_field.error
    home.task_form.task_field.value = "Первая задача"
    home.task_form.date_field.value = datetime.now().date().isoformat()
    assert home.task_form.add(None) is True
    assert SAMPLE["schedule"][-1]["text"] == "Первая задача"
    assert home.tasks_card.content.controls[0].controls[1].content.value == "0 из 1"
    home.toggle(len(SAMPLE["schedule"]) - 1, True)
    assert SAMPLE["schedule"][-1]["done"] is True
    assert home.tasks_card.content.controls[0].controls[1].content.value == "1 из 1"

    # Mark a habit from the habits screen.
    page = habits.HabitsPage()
    page.toggle(0)
    today = datetime.now().date().isoformat()
    assert SAMPLE["habits"][0]["days"][today] is True
    assert SAMPLE["habits"][0]["streak"] >= 1

    # Transfer to LIFEOS and 2027go: personal records only when ticked, own records unchanged, keys never.
    before = deepcopy(SAMPLE)
    screen = settings.SettingsPage()
    with patch.object(settings.storage, "load", side_effect=lambda: {**deepcopy(SAMPLE), "openai_key": "NOT-A-REAL-KEY"}):
        assert "diary" not in screen.transfer_file()["records"]
        screen.personal["diary"].value = True
        screen.refresh_transfer()
        assert [e["text"] for e in screen.transfer_file()["records"]["diary"]] == [e["text"].strip() for e in SAMPLE["diary"]]
        assert "NOT-A-REAL-KEY" not in settings.transfer.to_json(screen.transfer_file())
        assert b"NOT-A-REAL-KEY" not in storage.export_bytes()
    assert f"дневник: {len(SAMPLE['diary'])}" in screen.transfer_preview.value
    assert SAMPLE == before

    # Restore screen: a bad file keeps the records and shows an error.
    screen = settings.SettingsPage()
    with patch.object(settings.storage, "restore", side_effect=settings.storage.InvalidData("плохой файл")):
        assert screen.restore_bytes(b"{}", "bad.json") is False
    assert "не изменены" in screen.status.value and screen.status_box.visible
    SAMPLE.clear()
    SAMPLE.update(saved)


# ---------------------------------------------------------------- library

LIB_GUTENDEX = {
    "count": 3, "next": "https://gutendex.com/books/?page=2", "previous": None,
    "results": [
        {"id": 1342, "title": "Pride and Prejudice",
         "authors": [{"name": "Austen, Jane", "birth_year": 1775, "death_year": 1817}],
         "summaries": ["A witty novel of manners about Elizabeth Bennet."], "translators": [],
         "subjects": ["Courtship -- Fiction", "England -- Fiction", "Love stories"],
         "bookshelves": ["Best Books Ever Listings"], "languages": ["en"], "copyright": False, "media_type": "Text",
         "formats": {"text/html": "https://www.gutenberg.org/ebooks/1342.html.images",
                     "application/epub+zip": "https://www.gutenberg.org/ebooks/1342.epub3.images",
                     "text/plain; charset=us-ascii": "https://www.gutenberg.org/ebooks/1342.txt.utf-8",
                     "image/jpeg": "https://www.gutenberg.org/cache/epub/1342/pg1342.cover.medium.jpg",
                     "application/octet-stream": "https://www.gutenberg.org/cache/epub/1342/pg1342-h.zip"},
         "download_count": 70000},
        {"id": 2680, "title": "Meditations",
         "authors": [{"name": "Marcus Aurelius, Emperor of Rome", "birth_year": 121, "death_year": 180}],
         "summaries": [], "subjects": ["Ethics", "Stoics", "Life"], "bookshelves": ["Philosophy & Ethics"],
         "languages": ["en"], "copyright": False, "media_type": "Text",
         "formats": {"application/epub+zip": "https://www.gutenberg.org/ebooks/2680.epub3.images",
                     "image/jpeg": "https://www.gutenberg.org/cache/epub/2680/pg2680.cover.medium.jpg"},
         "download_count": 9000},
        {"id": 2600, "title": "Война и мир", "authors": [{"name": "Tolstoy, Leo, graf"}],
         "subjects": ["Napoleonic Wars, 1800-1815 -- Russia -- Fiction"], "bookshelves": [], "languages": ["ru"],
         "copyright": False, "media_type": "Text",
         "formats": {"text/plain; charset=utf-8": "https://www.gutenberg.org/ebooks/2600.txt.utf-8"},
         "download_count": 5000},
    ],
}
LIB_OPENLIBRARY = {
    "numFound": 45, "start": 0,
    "docs": [
        {"key": "/works/OL66554W", "title": "Pride and Prejudice", "author_name": ["Jane Austen"],
         "language": ["eng", "fre"], "cover_i": 14348537, "first_publish_year": 1813,
         "isbn": ["9780141439518", "0141439513"], "subject": ["Fiction", "Love stories"], "ebook_access": "public",
         "ia": ["prideprejudice00aust"], "edition_count": 3000, "readinglog_count": 5000},
        {"key": "/works/OL17930368W", "title": "Atomic Habits", "author_name": ["James Clear"], "language": ["eng"],
         "isbn": ["9780735211292"], "subject": ["Habit", "Self-help techniques"], "ebook_access": "borrowable",
         "ia": ["atomichabitseasy0000clea"], "first_publish_year": 2018, "edition_count": 40},
        {"key": "/works/OL99W", "title": "Shady Pages", "author_name": ["E. L. James"], "language": ["eng"],
         "subject": ["Erotica"], "ebook_access": "no_ebook"},
    ],
}
LIB_GOOGLE = {
    "kind": "books#volumes", "totalItems": 300,
    "items": [
        {"id": "XfFvDwAAQBAJ", "volumeInfo": {
            "title": "Atomic Habits", "subtitle": "An Easy & Proven Way to Build Good Habits",
            "authors": ["James Clear"], "publishedDate": "2018-10-16",
            "description": "<p>No matter your goals, <b>Atomic Habits</b> offers a framework.</p><script>bad()</script>",
            "industryIdentifiers": [{"type": "ISBN_13", "identifier": "9780735211292"},
                                    {"type": "ISBN_10", "identifier": "0735211299"}],
            "categories": ["Self-Help"], "maturityRating": "NOT_MATURE", "language": "en",
            "imageLinks": {"thumbnail": "http://books.google.com/books/content?id=XfFvDwAAQBAJ&img=1&zoom=1"},
            "previewLink": "http://books.google.com/books?id=XfFvDwAAQBAJ&printsec=frontcover",
            "canonicalVolumeLink": "https://books.google.com/books/about/Atomic_Habits.html?id=XfFvDwAAQBAJ"},
         "accessInfo": {"viewability": "PARTIAL", "epub": {"isAvailable": True}, "pdf": {"isAvailable": True},
                        "webReaderLink": "http://play.google.com/books/reader?id=XfFvDwAAQBAJ", "publicDomain": False}},
        {"id": "pd-walden", "volumeInfo": {"title": "Walden", "authors": ["Henry David Thoreau"],
                                           "publishedDate": "1854", "language": "en", "categories": ["Nature"]},
         "accessInfo": {"viewability": "ALL_PAGES", "publicDomain": True,
                        "epub": {"isAvailable": True,
                                 "downloadLink": "http://books.google.com/books/download/Walden.epub?id=pd-walden"}}},
        {"id": "mature1", "volumeInfo": {"title": "Adult Novel", "maturityRating": "MATURE", "language": "en"},
         "accessInfo": {"viewability": "NO_PAGES"}},
    ],
}
LIB_WIKISOURCE = {
    "batchcomplete": "", "continue": {"sroffset": 20, "continue": "-||"},
    "query": {"searchinfo": {"totalhits": 120}, "search": [
        {"ns": 0, "title": "Война и мир (Толстой)", "pageid": 1, "size": 1000, "wordcount": 560000,
         "snippet": "<span class=\"searchmatch\">Война</span> и мир", "timestamp": "2020-01-01T00:00:00Z"},
        {"ns": 0, "title": "Война и мир (Толстой)/Том 1", "pageid": 2, "snippet": "том"},
    ]},
}
LIB_STANDARD_EBOOKS = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/terms/" xmlns:media="http://search.yahoo.com/mrss/">
  <id>https://standardebooks.org/feeds/atom/new-releases</id>
  <title>Standard Ebooks - Newest Ebooks</title>
  <entry>
    <id>https://standardebooks.org/ebooks/seneca/dialogues/aubrey-stewart</id>
    <title>Dialogues</title>
    <author><name>Seneca</name><uri>https://standardebooks.org/ebooks/seneca</uri></author>
    <published>2026-11-01T00:00:00Z</published>
    <dc:language>en-US</dc:language>
    <dc:issued>1900-01-01T00:00:00Z</dc:issued>
    <summary type="text">Moral essays of the Stoic philosopher.</summary>
    <category scheme="http://purl.org/dc/terms/LCSH" term="Stoics"/>
    <category scheme="https://standardebooks.org/vocab/subjects" term="Philosophy"/>
    <media:thumbnail url="https://standardebooks.org/images/covers/seneca_dialogues-cover.jpg"/>
    <link href="https://standardebooks.org/ebooks/seneca/dialogues/aubrey-stewart" rel="alternate" type="application/xhtml+xml"/>
    <link href="https://standardebooks.org/ebooks/seneca/dialogues/aubrey-stewart/downloads/seneca_dialogues.epub" rel="enclosure" type="application/epub+zip" title="Recommended compatible epub"/>
  </entry>
  <entry>
    <id>https://standardebooks.org/ebooks/jules-verne/twenty-thousand-leagues-under-the-sea/f-p-walter</id>
    <title>Twenty Thousand Leagues Under the Sea</title>
    <author><name>Jules Verne</name></author>
    <dc:language>en-GB</dc:language>
    <summary type="text">A submarine voyage.</summary>
    <category scheme="https://standardebooks.org/vocab/subjects" term="Fiction"/>
    <category scheme="http://purl.org/dc/terms/LCSH" term="Science fiction"/>
    <link href="https://standardebooks.org/ebooks/jules-verne/twenty-thousand-leagues-under-the-sea/f-p-walter/downloads/verne.epub" rel="enclosure" type="application/epub+zip"/>
  </entry>
</feed>"""


def lib_fake_json(url):
    if "gutendex.com" in url:
        return deepcopy(LIB_GUTENDEX)
    if "openlibrary.org" in url:
        return deepcopy(LIB_OPENLIBRARY)
    if "googleapis.com" in url:
        return deepcopy(LIB_GOOGLE)
    if "wikisource.org" in url:
        return deepcopy(LIB_WIKISOURCE)
    if "wikibooks.org" in url:
        return {"query": {"search": [{"ns": 0, "title": "Python/Циклы", "wordcount": 900}]}}
    raise AssertionError(f"unexpected request {url}")


LIB_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


def make_epub(extra_entries=0):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>""")
        z.writestr("OEBPS/content.opf", """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Тестовая книга</dc:title><dc:creator>Иван Петров</dc:creator><dc:language>ru</dc:language>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="c1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="c2" href="text/ch2.xhtml" media-type="application/xhtml+xml"/>
    <item id="cov" href="images/cover.png" media-type="image/png" properties="cover-image"/>
  </manifest>
  <spine><itemref idref="c1"/><itemref idref="c2"/></spine>
</package>""")
        z.writestr("OEBPS/nav.xhtml", """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>
<nav epub:type="toc"><ol><li><a href="text/ch1.xhtml">Первая глава</a></li>
<li><a href="text/ch2.xhtml#part">Вторая глава</a></li></ol></nav></body></html>""")
        paragraphs = "".join(f"<p>Абзац номер {i}. " + "Слово " * 60 + "</p>" for i in range(40))
        z.writestr("OEBPS/text/ch1.xhtml", f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Ч1</title><script>alert('x')</script>
<style>p {{ color: red }}</style></head>
<body><h1>Глава первая</h1><p onclick="steal()">Начало <a href="javascript:evil()">книги</a> про стоиков.</p>
{paragraphs}<blockquote><p>Цитата мудреца</p></blockquote></body></html>""")
        z.writestr("OEBPS/text/ch2.xhtml", """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<h1>Глава вторая</h1><p>Вступление.</p><img src="../images/pic.png" alt="Карта похода"/>
<img src="https://tracker.example/pixel.png" alt=""/><img src="../images/evil.svg" alt=""/>
<h2 id="part">Часть</h2><p>Финал книги.</p></body></html>""")
        z.writestr("OEBPS/images/pic.png", LIB_PNG)
        z.writestr("OEBPS/images/cover.png", LIB_PNG + b"cover")
        z.writestr("OEBPS/images/evil.svg", "<svg xmlns='http://www.w3.org/2000/svg'><script>x()</script></svg>")
        for i in range(extra_entries):
            z.writestr(f"junk/{i}.txt", "")
    return buf.getvalue()


def check_assistant(page, library_assistant):
    """The assistant is off until it is chosen; answers come in parts and go to the conspect; errors are words."""
    from library import assistant
    from library.ai_core import AiError

    page.pick_tab("stats")
    panel = page.assistant_settings
    assert len(panel.controls) == 3 and not assistant.ready(SAMPLE)
    panel.change(on=True)
    assert len(panel.controls) > 3
    panel.address.value = "https://api.example.com/v1"
    asyncio.run(panel.find())
    assert "в интернете" in panel.status.value
    panel.address.value = ""
    real = assistant.find_models, assistant.ask
    sent = []

    async def models(now):
        return [SimpleNamespace(id="m", name="Модель", loaded=False, window=8192, quantization=None)]

    async def ask(now, material, question, turns=()):
        sent.append((material["text"], question, list(turns)))
        if question == "сломайся":
            raise AiError("unreachable")
        yield "thinking", ""
        for part in ("Ответ ", "модели"):
            yield "text", part

    assistant.find_models, assistant.ask = models, ask
    try:
        asyncio.run(panel.find())
        assert len(panel.models.controls) == 1
        panel.models.controls[0].on_click(None)
        assert assistant.ready(SAMPLE) and SAMPLE["library"]["prefs"]["assistant"]["model"] == "m"
        page.pick_tab("conspects")
        conspect = SAMPLE["library"]["conspects"][0]
        page.open_conspect(conspect["id"])
        talk = page.ask_assistant()
        assert not sent  # nothing goes before a press
        talk.start("Чего не хватает", "Вопрос")
        assert sent == [(conspect["text"], "Вопрос", [])] and talk.turns == [("Вопрос", "Ответ модели")]
        talk.keep_text(None, "Чего не хватает", "Ответ модели")
        assert "### Ассистент: Чего не хватает" in page.conspect_text.value
        talk.start("Ещё", "сломайся")
        assert "не отвечает" in talk.status.value and not talk.asking
        page.pick_tab("overview")
        book = next(i for i in SAMPLE["library"]["items"].values() if i["id"] == "gutenberg:2680")
        page.read(book)
        reader = page.reader
        assert any(i.content == "Спросить ассистента" for i in reader._menu_items())
        talk = reader.open_assistant("Абзац")
        assert [m["label"] for m in talk.materials] == ["Этот абзац", "Эта глава"]
        talk.pick(talk.materials[1])
        talk.start("Главные мысли", "Мысли?")
        assert sent[-1][0] == talk.materials[1]["text"] and len(sent[-1][0]) > 5
        reader.close()
    finally:
        assistant.find_models, assistant.ask = real
        panel.change(on=False)


def check_library():
    import io
    import zipfile
    from datetime import date, timedelta

    from library import catalog, categories, files, formats, reading, recommend
    from pages import library as library_page, library_assistant, library_notes, reader as reader_page
    import pages.achievments as achievments

    # --- normalization
    gut = catalog.normalize_gutendex(LIB_GUTENDEX)
    assert [r["id"] for r in gut] == ["gutenberg:1342", "gutenberg:2680", "gutenberg:2600"]
    pride = gut[0]
    assert pride["authors"] == ["Jane Austen"] and pride["lang"] == "en" and pride["access"] == "full"
    assert pride["formats"]["epub"].endswith("epub3.images") and "txt" in pride["formats"]
    assert not any(url.endswith(".zip") for url in pride["formats"].values())
    assert pride["cover"].endswith(".jpg") and pride["popularity"] == 70000
    assert pride["source_url"] == "https://www.gutenberg.org/ebooks/1342" and not pride["mature"]
    assert gut[1]["authors"] == ["Marcus Aurelius"] and "stoicism" in gut[1]["categories"]
    assert gut[2]["authors"] == ["Leo Tolstoy"] and gut[2]["lang"] == "ru"
    for rec in gut:
        assert set(rec) >= {"id", "title", "authors", "lang", "source", "source_url", "cover", "description",
                            "subjects", "categories", "year", "isbn", "access", "formats", "read_url", "mature",
                            "popularity", "sources"}

    ol = catalog.normalize_openlibrary(LIB_OPENLIBRARY)
    assert ol[0]["id"] == "openlibrary:OL66554W" and ol[0]["access"] == "full" and ol[0]["lang"] == "en"
    assert ol[0]["formats"]["epub"] == "https://archive.org/download/prideprejudice00aust/prideprejudice00aust.epub"
    assert ol[0]["formats"]["txt"].endswith("_djvu.txt") and ol[0]["year"] == 1813
    assert ol[0]["cover"] == "https://covers.openlibrary.org/b/id/14348537-M.jpg"
    assert len(ol) == 1 and ol[0]["rights"] == "pd-us"  # a loan and a book without a file are not open
    modern = {"docs": [dict(LIB_OPENLIBRARY["docs"][0], key="/works/OL5W", first_publish_year=2018)]}
    assert catalog.normalize_openlibrary(modern) == []  # an open scan of a modern book proves nothing
    assert catalog.old_enough(1930, 2026) and not catalog.old_enough(1931, 2026) and not catalog.old_enough(None)
    assert catalog.normalize_lang("uzb") == "uz" and catalog.normalize_lang("rus") == "ru"
    assert catalog.normalize_lang("en-GB") == "en" and catalog.normalize_lang("xx-unknown") == "xx"
    assert catalog.normalize_lang("zzz") == ""

    google = catalog.normalize_google(LIB_GOOGLE)
    assert [r["id"] for r in google] == ["google:pd-walden"] and google[0]["rights"] == "pd"  # previews are left out
    assert google[0]["access"] == "full" and google[0]["formats"]["epub"].startswith("https://")

    ws = catalog.normalize_wikisource(LIB_WIKISOURCE, "ru")
    assert len(ws) == 1 and ws[0]["id"] == "wikisource:ru:Война и мир (Толстой)"
    assert ws[0]["title"] == "Война и мир" and ws[0]["authors"] == ["Толстой"] and ws[0]["access"] == "full"
    assert ws[0]["rights"] == "free" and catalog.is_open(ws[0]) and not catalog.is_open({"rights": "x"})
    assert "action=parse" in ws[0]["formats"]["html"] and ws[0]["description"] == "Война и мир"

    se = catalog.normalize_standardebooks(LIB_STANDARD_EBOOKS)
    assert se[0]["id"] == "standardebooks:seneca/dialogues/aubrey-stewart" and se[0]["lang"] == "en"
    assert se[0]["formats"]["epub"].endswith("seneca_dialogues.epub") and se[0]["access"] == "full"
    assert "stoicism" in se[0]["categories"] and se[0]["cover"].endswith("cover.jpg")
    assert "scifi" in se[1]["categories"] and "science" not in se[1]["categories"]
    assert catalog.normalize_standardebooks("<!DOCTYPE x [<!ENTITY a 'b'>]><feed/>") == []

    # --- dedupe by ISBN and by title + author + language
    merged = catalog.merge(gut + ol + google)
    ids = [r["id"] for r in merged]
    assert ids.count("gutenberg:1342") == 1 and "openlibrary:OL66554W" not in ids
    pride_m = next(r for r in merged if r["id"] == "gutenberg:1342")
    assert {s["source"] for s in pride_m["sources"]} == {"gutenberg", "openlibrary"}
    assert "pdf" in pride_m["formats"] and pride_m["year"] == 1813 and "9780141439518" in pride_m["isbn"]
    assert not [r for r in merged if catalog.title_key(r["title"]) == "atomic habits"]
    assert catalog.title_key("Walden; or, Life in the Woods") == "walden"
    assert catalog.title_key("Atomic Habits: An Easy Way") == "atomic habits"

    # --- categories
    assert {"stoicism", "philosophy"} <= set(categories.classify(["Stoics", "Ethics"]))
    assert "science" not in categories.classify(["Science fiction"]) and "scifi" in categories.classify(["Science fiction"])
    assert "psychology" in categories.classify(["Психология личности"])
    assert "programming" in categories.classify(["Python (Computer program language)"])
    assert len(categories.CATEGORIES) == 19 and categories.label("ai") == "Искусственный интеллект"

    # --- combined search with a stubbed network
    old_json, old_text = catalog.fetch_json, catalog.fetch_text
    catalog.fetch_json, catalog.fetch_text = lib_fake_json, lambda url, **kw: LIB_STANDARD_EBOOKS
    try:
        answer = catalog.search("pride", 1, [], [], None)
        assert answer["errors"] == {} and answer["more"]["gutenberg"] and answer["more"]["google"]
        assert answer["more"]["wikisource"] and not answer["more"]["standardebooks"]
        assert len({r["id"] for r in answer["items"]}) == len(answer["items"])
        assert catalog.gutendex_url("war", 2, "history", ["ru", "en"]).endswith("search=war&languages=ru%2Cen&topic=history") or \
            "topic=history" in catalog.gutendex_url("war", 2, "history", ["ru", "en"])
        assert "language%3Arus" in catalog.openlibrary_url("x", 1, None, ["ru"])
        assert "langRestrict=ru" in catalog.google_url("x", 1, None, ["ru"])

        def failing(url):
            if "googleapis" in url:
                raise catalog.net.FetchError("Источник временно ограничил запросы. Попробуйте через минуту.")
            return lib_fake_json(url)

        catalog.fetch_json = failing
        answer = catalog.search("", 1, ["stoicism"], ["en"], ["gutenberg", "google", "standardebooks"])
        assert "ограничил" in answer["errors"]["google"] and answer["items"]
        assert all(r["lang"] in ("en", "") for r in answer["items"])
        assert all("stoicism" in r["categories"] for r in answer["items"])
        assert catalog.search("", 1, [], ["en"], ["openlibrary"])["items"] == []  # needs a query
        assert all(catalog.is_open(r) for r in answer["items"])
    finally:
        catalog.fetch_json, catalog.fetch_text = old_json, old_text

    # --- formats
    doc = formats.parse_document(make_epub(), "test.epub")
    assert doc["kind"] == "epub" and doc["title"] == "Тестовая книга" and doc["authors"] == ["Иван Петров"]
    assert doc["lang"] == "ru" and len(doc["chapters"]) == 2
    assert [t["title"] for t in doc["toc"]] == ["Первая глава", "Вторая глава"]
    text = " ".join(b["text"] for c in doc["chapters"] for b in c["blocks"])
    assert "alert" not in text and "color: red" not in text and "Начало книги про стоиков." in text
    assert doc["chapters"][0]["blocks"][0] == {"t": "h", "text": "Глава первая"}
    assert any(b["t"] == "q" for b in doc["chapters"][0]["blocks"])
    pictures = [b for b in doc["chapters"][1]["blocks"] if b["t"] == "img"]
    assert pictures == [{"t": "img", "text": "Карта похода", "data": LIB_PNG}]  # no remote or SVG pictures
    assert doc["cover"] == LIB_PNG + b"cover" and doc["toc"][1]["block"] == 3
    assert formats.image_kind(b"<svg/>") is None and formats.image_kind(b"\xff\xd8\xff\xe0") == "jpeg"

    fb2 = ('<?xml version="1.0" encoding="windows-1251"?>'
           '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink"><description><title-info>'
           '<author><first-name>Лев</first-name><last-name>Толстой</last-name></author>'
           '<book-title>Детство</book-title><lang>ru</lang><coverpage><image l:href="#c.jpg"/></coverpage>'
           '</title-info></description>'
           '<body><title><p>Детство</p></title><section><title><p>Глава I</p></title>'
           '<p>Учитель Карл Иваныч разбудил меня.</p><poem><stanza><v>Строка один</v><v>Строка два</v></stanza>'
           '</poem><cite><p>Цитата</p></cite></section><section><title><p>Глава II</p></title>'
           '<p>Матушка сидела в гостиной.</p></section></body><body name="notes"><section><p>Сноска</p>'
           '</section></body><binary id="c.jpg" content-type="image/jpeg">/9j/4AAQSkZJRg==</binary>'
           '</FictionBook>').encode("cp1251")
    doc = formats.parse_document(fb2, "detstvo.fb2")
    assert doc["kind"] == "fb2" and doc["title"] == "Детство" and doc["authors"] == ["Лев Толстой"]
    assert [c["title"] for c in doc["chapters"]] == ["Глава I", "Глава II"]
    kinds = [b["t"] for b in doc["chapters"][0]["blocks"]]
    assert kinds == ["h", "p", "v", "q"] and doc["chapters"][0]["blocks"][2]["text"] == "Строка один\nСтрока два"
    assert "Сноска" not in str(doc["chapters"]) and doc["cover"].startswith(b"\xff\xd8\xff")
    zipped = io.BytesIO()
    with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("book.fb2", fb2)
    assert formats.parse_document(zipped.getvalue(), "book.fb2.zip")["title"] == "Детство"

    txt = ("The Project Gutenberg eBook of Test\nTitle: Test Book\nAuthor: Some One\n\n"
           "*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n\nCHAPTER I\n\nIt was a dark\nand stormy night.\n\n"
           "Second paragraph.\n\nCHAPTER II\n\nThe end came.\n\n*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\n"
           "Project Gutenberg license text here.\n")
    doc = formats.parse_document(txt.encode("utf-8"), "test.txt")
    assert doc["title"] == "Test Book" and doc["authors"] == ["Some One"]
    assert [c["title"] for c in doc["chapters"]] == ["CHAPTER I", "CHAPTER II"]
    assert doc["chapters"][0]["blocks"][1]["text"] == "It was a dark and stormy night."
    assert "license" not in str(doc) and "Project Gutenberg eBook" not in str(doc["chapters"])
    ru = "Глава 1\n\nПривет, мир.\n\nГлава 2\n\nПока.".encode("cp1251")
    assert [c["title"] for c in formats.parse_document(ru, "ru.txt")["chapters"]] == ["Глава 1", "Глава 2"]

    html_doc = formats.parse_document(b"<html><head><title>Page</title><script>document.cookie</script></head>"
                                      b"<body><h1>Hi</h1><p onmouseover='x()'>Safe <img src=x onerror=alert(1)>text"
                                      b"</p><iframe src='https://evil'></iframe><style>*{}</style></body></html>",
                                      "page.html")
    assert html_doc["title"] == "Page" and "cookie" not in str(html_doc) and "alert" not in str(html_doc)
    assert html_doc["chapters"][0]["blocks"] == [{"t": "h", "text": "Hi"}, {"t": "p", "text": "Safe text"}]

    for bad, needle in ((b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><FictionBook>&lol;</FictionBook>',
                         "DOCTYPE"),
                        (make_epub(extra_entries=formats.MAX_ENTRIES), "много файлов"),
                        (b"", "пустой"), (b"\x00\x01\x02binary\x00", "не похож")):
        try:
            formats.parse_document(bad, "bad.fb2")
        except formats.BookFormatError as error:
            assert needle in str(error), (needle, str(error))
        else:
            raise AssertionError(f"unsafe file accepted: {needle}")
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("big.fb2", b"\0" * (formats.MAX_ENTRY_SIZE + 1))
    try:
        formats.parse_document(bomb.getvalue(), "bomb.zip")
    except formats.BookFormatError as error:
        assert "64" in str(error)
    else:
        raise AssertionError("zip bomb accepted")
    assert formats.search(formats.parse_document(make_epub()), "мудреца")[0]["chapter"] == 0

    # --- storage: old copies, defaults, invalid shapes
    old_file = storage.FILE
    with tempfile.TemporaryDirectory() as directory:
        storage.FILE = os.path.join(directory, "data.json")
        try:
            restored = storage.restore(b'{"habits": [], "books": [{"title": "Old"}], "theme": "light"}')
            assert restored["books"] == [{"title": "Old"}] and restored["library"]["goal_minutes"] == 20
            assert restored["library"]["prefs"]["reader"]["theme"] == "light"
            partial = storage.parse_backup(b'{"library": {"prefs": {"age": "teen", "reminder": {"enabled": true}}}}')
            assert partial["library"]["prefs"]["age"] == "teen"
            assert partial["library"]["prefs"]["reminder"] == {"enabled": True, "time": "21:00"}
            assert partial["library"]["items"] == {} and partial["library"]["sessions"] == []
            for bad in (b'{"library": []}', b'{"library": {"items": []}}',
                        b'{"library": {"items": {"x": {"id": "x"}}}}', b'{"library": {"days": {"2026-01-01": -5}}}',
                        b'{"library": {"sessions": {}}}', b'{"library": {"goal_minutes": 0}}',
                        b'{"library": {"goal_minutes": 601}}', b'{"library": {"sessions": [1]}}'):
                try:
                    storage.parse_backup(bad)
                except storage.InvalidData:
                    pass
                else:
                    raise AssertionError(f"invalid library accepted: {bad!r}")

            # --- reading data: sessions, timer, streak, habit link, achievements
            data = storage.load()
            item = reading.add_to_library(data, pride, "want")
            assert item["shelf"] == "want" and item["progress"] == 0 and item["bookmarks"] == []
            assert "popularity" not in item and item["id"] == "gutenberg:1342"
            assert not reading.record_session(data, "gutenberg:1342", "2026-12-10T10:00:00", 9)
            assert reading.record_session(data, "gutenberg:1342", "2026-12-10T10:00:00", 600)
            assert reading.record_session(data, "gutenberg:1342", "2026-12-10T10:00:00", 5, extend=True)
            assert data["library"]["days"]["2026-12-10"] == 605 and len(data["library"]["sessions"]) == 1
            assert data["library"]["items"]["gutenberg:1342"]["seconds"] == 605
            for i in range(reading.MAX_SESSIONS + 5):
                reading.record_session(data, "gutenberg:1342", f"2026-01-01T00:{i % 60:02d}:00", 10)
            assert len(data["library"]["sessions"]) == reading.MAX_SESSIONS
            assert data["library"]["sessions"][0]["start"] == f"2026-01-01T00:{(reading.MAX_SESSIONS + 4) % 60:02d}:00"

            timer = reading.ReadingTimer(clock=lambda: 0)
            timer.touch(0)
            timer.tick(60)
            assert timer.seconds == 60
            timer.tick(400)  # idle after 120 s: only up to 120 counts
            assert timer.seconds == 120
            timer.touch(400)
            timer.set_visible(False, 430)
            timer.tick(900)
            assert timer.seconds == 150
            timer.set_visible(True, 900)
            timer.tick(950)
            assert timer.flush(950) == 200 and timer.seconds == 0

            goal = 20 * 60
            today = date(2026, 12, 13)
            real_today, reading.today = reading.today, lambda: today  # the series is counted up to the current day
            day = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
            data["library"]["days"] = {day(n): goal for n in (1, 2, 3, 5, 6, 7)}  # day 4 missed
            assert reading.streak(data, today) == 6  # one miss forgiven, today not over yet
            data["library"]["days"] = {day(n): goal for n in (1, 2, 5, 6)}  # days 3 and 4 missed in a row
            assert reading.streak(data, today) == 2
            data["library"]["days"] = {day(n): goal for n in (1, 3, 4, 6, 7)}  # misses on days 2 and 5
            assert reading.streak(data, today) == 1  # the second miss within 7 days breaks
            data["library"]["days"] = {day(n): goal for n in range(0, 12) if n != 9 and n != 1}  # 8 days apart
            assert reading.streak(data, today) == 10
            st = reading.stats(data, today)
            assert st["today"] == goal and st["streak"] == 10 and st["week"] == goal * 6
            cal = reading.calendar(data, today, weeks=12)
            assert len(cal) == 12 and all(len(w) == 7 for w in cal) and cal[-1][6]["date"] == today.isoformat()
            assert not cal[-1][6]["future"] and reading.calendar(data, date(2026, 12, 10))[-1][6]["future"]

            data["habits"] = [{"name": "Утренняя зарядка", "streak": 0, "days": {}}]
            reading.prefs(data)["habit_link"] = False
            assert reading.link_habit(data, today) is None and len(data["habits"]) == 1
            reading.prefs(data)["habit_link"] = True
            effects = reading.after_reading(data, today)
            assert effects["goal_met"] and data["habits"][-1]["name"] == reading.HABIT_NAME
            assert data["habits"][-1]["days"][today.isoformat()] is True and data["habits"][-1]["streak"] == 1
            data["habits"] = [{"name": "Reading", "streak": 0, "days": {day(1): True, day(2): True}}]
            reading.link_habit(data, today)
            assert len(data["habits"]) == 1 and data["habits"][0]["streak"] == 3
            data["habits"] = [{"name": "Чтение перед сном", "streak": 0, "days": {}}]
            reading.prefs(data)["habit_link"] = False
            reading.link_habit(data, today)  # the existing reading habit is marked even without the link
            assert data["habits"][0]["days"][today.isoformat()] is True

            assert "📖 Первая страница" in effects["achievements"] and "📅 Неделя чтения" in effects["achievements"]
            data["library"]["days"]["2026-01-02"] = 36000
            reading.set_shelf(data, "gutenberg:1342", "read")
            assert set(reading.unlock_achievements(data)) == {"🏁 Первая книга", "⏳ 10 часов чтения"}
            assert reading.unlock_achievements(data) == []
            ids = [a[0] for a in achievments.ACHIEVEMENTS]
            assert {"read_first", "read_week", "read_book", "read_10h"} <= set(ids)
            reading.today = real_today

            # --- recommendations, age filter, book of the day
            reading.prefs(data)["categories"] = ["stoicism"]
            reading.prefs(data)["languages"] = ["en"]
            reading.prefs(data)["age"] = "adult"
            pool = gut + ol + google + se
            recs = recommend.recommend(data, pool, 10)
            rec_ids = [r["id"] for r in recs]
            assert "gutenberg:1342" not in rec_ids  # already in the library
            assert "openlibrary:OL66554W" not in rec_ids  # another source's copy of an owned book
            assert {"gutenberg:2680", "standardebooks:seneca/dialogues/aubrey-stewart"} <= set(rec_ids[:4])
            assert rec_ids.index("gutenberg:2680") < rec_ids.index("google:pd-walden")
            reading.prefs(data)["age"] = "kids"
            kids_book = dict(gut[1], id="gutenberg:kids", subjects=["Fairy tales", "Juvenile fiction"])
            assert [r["id"] for r in recommend.recommend(data, pool + [kids_book])] == ["gutenberg:kids"]
            reading.prefs(data)["age"] = "teen"
            horror = dict(gut[1], id="gutenberg:horror", subjects=["Horror tales"])
            assert "gutenberg:horror" not in [r["id"] for r in recommend.recommend(data, pool + [horror])]
            reading.prefs(data)["age"] = "adult"
            first, changed = recommend.book_of_day(data, pool, "2026-12-13")
            again, changed_again = recommend.book_of_day(data, list(reversed(pool)), "2026-12-13")
            assert changed and not changed_again and first["id"] == again["id"] and first["access"] == "full"
            assert data["library"]["book_of_day"]["date"] == "2026-12-13"

            # --- collections, marks, progress
            col = reading.create_collection(data, "Стоики")
            reading.add_to_collection(data, "gutenberg:1342", col["id"])
            assert reading.collection_items(data, col["id"])[0]["id"] == "gutenberg:1342"
            reading.delete_collection(data, col["id"])
            assert data["library"]["items"]["gutenberg:1342"]["collections"] == []
            assert reading.progress_from_position([10, 10], {"chapter": 1, "block": 4}) == 0.75
            assert reading.progress_from_position([1] * 20, {"page": 5}) == 0.25

            # --- files on this device
            path = files.save("gutenberg:1342", "epub", b"PK-data")
            assert files.exists("gutenberg:1342") and os.path.dirname(path).endswith("library_files")
            assert files.total_size() == 7 and files.read("gutenberg:1342")[1] == "epub"
            data["library"]["items"]["gutenberg:1342"]["downloaded"] = {"format": "epub", "size": 7, "at": "x"}
            files.delete("gutenberg:1342")
            assert reading.reconcile_downloads(data, files.exists)
            assert data["library"]["items"]["gutenberg:1342"]["downloaded"] is None
        finally:
            storage.FILE = old_file

    # --- LibraryPage and the reader with patched storage and a stubbed network
    saved = deepcopy(SAMPLE)
    SAMPLE["library"] = deepcopy(storage.LIBRARY_DEFAULT)
    patch_storage(library_page, library_notes, library_assistant, reader_page)
    old_json, old_text, old_download = catalog.fetch_json, catalog.fetch_text, files.download
    catalog.fetch_json, catalog.fetch_text = lib_fake_json, lambda url, **kw: LIB_STANDARD_EBOOKS
    downloads = []
    files.download = lambda url, **kw: downloads.append(url) or make_epub()
    with tempfile.TemporaryDirectory() as directory:
        storage.FILE = os.path.join(directory, "data.json")
        try:
            page = library_page.LibraryPage()
            page.load_overview()
            assert page.overview["loaded"] and page.overview["interest"] and "popular" not in page.overview
            assert page.overview["book_of_day"] and SAMPLE["library"]["book_of_day"]["date"]
            assert all(not r["mature"] for r in page.overview["recommended"])
            for tab in ("catalog", "shelf", "stats", "overview"):
                page.show_tab(tab)
                assert page.tab == tab and page.body.content is not None
            page.show_tab("catalog")
            page.search_field.value = "pride"
            page._query_changed(None)
            page.run_search()
            assert page.results and not page.cat_loading and page.grid.controls
            first_count = len(page.results)
            page.load_more()
            assert page.cat_page == 2 and len(page.results) == first_count  # same fixture: merged, no duplicates
            page._set_filter("cat_access", "open")
            assert page.displayed() and all(r["source"] == "wikibooks" for r in page.displayed())
            page._set_filter("cat_access", "pd")
            assert all(r["rights"] in ("pd", "pd-us", "free") for r in page.displayed())
            page.set_category("stoicism")
            assert page.category == "stoicism"
            page.toggle_source("google")
            assert "google" not in SAMPLE["library"]["prefs"]["sources"]

            meditations = next(r for r in gut if r["id"] == "gutenberg:2680")
            dialog = page.open_book(meditations)
            assert dialog is page.dialog
            page.set_shelf(meditations, "want")
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["shelf"] == "want"
            page.toggle_favorite(meditations)
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["favorite"] is True
            collection = page.create_collection("Стоики", meditations)
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["collections"] == [collection["id"]]
            page.download(meditations)
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["downloaded"]["format"] == "epub"
            assert files.exists("gutenberg:2680") and downloads[-1].endswith("2680.epub3.images")
            for key, _ in library_page.SHELF_SECTIONS:
                page.set_shelf_section(key)
                assert page.shelf == key
            assert page.shelf == "nofile" and page.books_page.list.controls

            page.read(meditations)
            reader = page.reader
            assert reader is not None and page.controls == [reader]
            assert reader.doc["title"] == "Тестовая книга" and len(reader.pages()) > 1
            reader.next_page()
            assert reader.chapter == 0 and reader.block > 0 and reader.page_index() == 1
            reader.prev_page()
            assert reader.block == 0
            reader.next_page()
            reader.save_position()
            stored = SAMPLE["library"]["items"]["gutenberg:2680"]
            assert stored["position"]["block"] == reader.block and 0 < stored["progress"] < 1
            reader.toggle_bookmark()
            assert len(SAMPLE["library"]["items"]["gutenberg:2680"]["bookmarks"]) == 1
            reader.toggle_bookmark()
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["bookmarks"] == []
            reader.toggle_bookmark()
            reader.highlight(0, reader.block, "green")
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["highlights"][0]["color"] == "green"
            reader.add_note(0, reader.block, "Важная мысль")
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["notes"][0]["text"] == "Важная мысль"
            assert reader.search("мудреца") and reader.block_menu(0, 1) is reader.sheet
            reader.open_toc()
            reader.goto(1, 0)
            assert reader.chapter == 1
            from library import lookup

            def fake_lookup(url, **kw):
                if "wiktionary" in url:
                    return {"ru": [{"partOfSpeech": "Noun", "definitions": [
                        {"definition": "<i>книжн.</i> умный человек<script>x()</script>"}]}]}
                if "mymemory" in url:
                    assert "langpair=ru%7Cen" in url
                    return {"responseStatus": 200, "responseData": {"translatedText": "sage"}}
                raise AssertionError(url)

            old_lookup = lookup.fetch_json
            lookup.fetch_json = fake_lookup
            try:
                reader.open_lookup("Слово мудреца", "define")
                reader.lookup_run("мудреца,")
                assert reader.lookup_result == [{"pos": "Noun", "text": "книжн. умный человек"}]
                reader.lookup_run("мудреца", "translate")
                assert reader.lookup_result == "sage", reader.lookup_result
                lookup.fetch_json = lambda url, **kw: {"responseStatus": "429", "responseData": {
                    "translatedText": "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS"}}
                reader.lookup_run("мудреца", "translate")
                assert "лимит" in reader.lookup_result["error"]
            finally:
                lookup.fetch_json = old_lookup
            reader.set_setting("theme", "sepia")
            reader.set_setting("mode", "scroll")
            assert SAMPLE["library"]["prefs"]["reader"]["theme"] == "sepia"
            reader.set_setting("mode", "paged")
            for _ in range(200):
                reader.next_page()
            assert reader.at_end and reader.chapter == len(reader.doc["chapters"]) - 1
            reader.timer.seconds = 95  # 95 seconds of active reading
            result = reader.close()
            assert result["seconds"] == 95 and page.reader is None and page.controls == [page.main]
            session = SAMPLE["library"]["sessions"][0]
            assert session["book"] == "gutenberg:2680" and session["seconds"] == 95
            assert SAMPLE["library"]["items"]["gutenberg:2680"]["seconds"] == 95
            assert any(a["id"] == "read_first" for a in SAMPLE["achievements"])

            # Conspects: collected from the marks, edited, saved on leaving, kept without the book.
            page.pick_tab("conspects")
            conspect = page.collect_conspect("gutenberg:2680")
            assert "> " in conspect["text"] and "Важная мысль" in page.conspect_text.value
            page.conspect_text.value = "Мой вывод: янтарная башня"
            page.pick_tab("search")
            assert SAMPLE["library"]["conspects"][0]["text"] == "Мой вывод: янтарная башня" and page.conspect_id is None
            page.find("янтарная")
            assert len(page.find_results.controls) == 2  # the heading and the conspect
            page.find("мудреца")  # the text of the downloaded book
            assert any(str(getattr(c, "value", "")).startswith("В тексте книг: ") for c in page.find_results.controls)
            page.find("ничегонет")
            assert len(page.find_results.controls) == 1
            page.open_conspect("")
            page.conspect_title.value = "Новый"
            page._conspect_typed()
            assert "Новый" in [c["title"] for c in SAMPLE["library"]["conspects"]]
            page.delete_conspect()
            assert len(SAMPLE["library"]["conspects"]) == 1 and page.conspect_id is None

            check_assistant(page, library_assistant)
            page.upload_bytes(make_epub(), "my-book.epub", open_after=False)
            local = [i for i in SAMPLE["library"]["items"].values() if i.get("local")]
            assert len(local) == 1 and local[0]["source"] == "local" and local[0]["downloaded"]["format"] == "epub"
            assert files.read_cover(local[0]["id"]) == LIB_PNG + b"cover"
            assert not page.upload_bytes(b"MZ\x00", "virus.exe")
            page.upload_bytes(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "e">]><FictionBook/>', "bad.fb2")
            assert "DOCTYPE" in page.upload_error

            SAMPLE["library"]["prefs"]["reminder"] = {"enabled": True, "time": "21:00"}
            reminders = []
            page.on_reminder = reminders.append
            assert page.check_reminder(datetime(2030, 5, 1, 21, 0))
            assert not page.check_reminder(datetime(2030, 5, 1, 21, 0))  # once a day
            assert reminders and "почитать" in reminders[0]
            page.show_tab("stats")
            assert page.save_goal("30") and SAMPLE["library"]["goal_minutes"] == 30
            assert not page.save_goal("0")
            page.set_pref("categories", "history")
            assert "history" in SAMPLE["library"]["prefs"]["categories"]
        finally:
            storage.FILE = old_file
            catalog.fetch_json, catalog.fetch_text, files.download = old_json, old_text, old_download
            SAMPLE.clear()
            SAMPLE.update(saved)


def main():
    check_storage_roundtrip()
    check_backup_and_restore()
    check_sleep_format()
    check_restart_persistence()
    check_web_storage()

    from pages import (
        achievments, alarms, balance, books, breathing, burnout,
        calendar_page, dashboard, diary, goals, habits, install, mood_chart,
        pomodoro, quotes, schedule, settings, sleep, water,
    )

    modules = [
        achievments, alarms, balance, books, breathing, burnout,
        calendar_page, dashboard, diary, goals, habits, install, mood_chart,
        pomodoro, quotes, schedule, sleep, water,
    ]
    patch_storage(*modules)
    fired_alarms = []

    pages = [
        dashboard.DashboardPage(lambda page: None),
        pomodoro.PomodoroPage(),
        schedule.SchedulePage(),
        calendar_page.CalendarPage(),
        goals.GoalsPage(),
        habits.HabitsPage(),
        water.WaterPage(),
        sleep.SleepPage(),
        diary.DiaryPage(),
        books.BooksPage(),
        balance.BalancePage(),
        mood_chart.MoodChartPage(),
        breathing.BreathingPage(),
        burnout.BurnoutPage(),
        quotes.QuotesPage(),
        alarms.AlarmsPage(fired_alarms.append, use_desktop_notifications=False),
        achievments.AchievementsPage(),
        settings.SettingsPage(),
        install.InstallPage(),
    ]
    asyncio.run(check_pomodoro(pages[1]))
    # After a restart the counter is read back from storage.
    assert pomodoro.PomodoroPage().sessions_text.value == "Фокус-сессий сегодня: 1"
    yesterday = "2000-01-01"
    pomodoro.record_focus_session(yesterday)
    assert pomodoro.focus_sessions("2000-01-02") == 0  # a new day starts at zero
    assert SAMPLE["pomodoro"][yesterday] == 1 and pomodoro.focus_sessions() == 1
    pages[10].draw_wheel()
    assert pages[10].wheel_container.content is not None
    pages[13].give_tip(None)
    assert SAMPLE["burnout_checks"][0]["score"] == 5
    pages[15].time_field.value = "9:01"
    pages[15].label_field.value = "Зарядка"
    pages[15].add(None)
    due = datetime(2026, 8, 25, 9, 1)
    pages[15]._check_due_alarms(due)
    pages[15]._check_due_alarms(due)
    assert fired_alarms == [{"time": "09:01", "label": "Зарядка"}]
    pages[2].task_field.value = "Новая задача"
    pages[2].date_field.value = "2026-08-26"
    pages[2].reminder_field.value = "25:00"
    pages[2].add(None)
    assert pages[2].reminder_field.error
    pages[2].reminder_field.value = "9:30"
    pages[2].add(None)
    assert any(item["text"] == "Новая задача" and item["reminder"] == "09:30" for item in SAMPLE["schedule"])
    pages[2].task_field.value = ""
    pages[2].add(None)
    assert pages[2].task_field.error
    pages[4].goal_field.value = "Новая цель"
    pages[4].deadline.value = "2026-08-26"
    pages[4].add(None)
    assert any(item["text"] == "Новая цель" for item in SAMPLE["goals"])
    pages[4].goal_field.value = "Плохая дата"
    pages[4].deadline.value = "2026-99-99"
    pages[4].add(None)
    assert pages[4].deadline.error
    goal_idx = next(i for i, item in enumerate(SAMPLE["goals"]) if item["text"] == "Новая цель")
    pages[4].toggle(goal_idx, True)
    assert SAMPLE["goals"][goal_idx]["done"] is True
    pages[3].show_date("2026-08-26")
    assert len(pages[3].items.controls) >= 2
    pages[9].title_f.value = ""
    pages[9].add(None)
    assert pages[9].title_f.error
    pages[9].title_f.value = "Новая книга"
    pages[9].total_f.value = "20"
    pages[9].add(None)
    book_idx = next(i for i, item in enumerate(SAMPLE["books"]) if item["title"] == "Новая книга")
    pages[9].add_pages(book_idx, 10)
    assert SAMPLE["books"][book_idx]["pages"] == 10
    pages[9].add_pages(book_idx, 10)
    assert SAMPLE["books"][book_idx]["status"] == "✅ Прочитано"
    before = next(item["glasses"] for item in SAMPLE["water"] if item["date"] == "2026-08-25")
    pages[6].add(None)
    pages[6].remove(None)
    after = next(item["glasses"] for item in SAMPLE["water"] if item["date"] == "2026-08-25")
    assert before == after
    pages[5].name_field.value = ""
    pages[5].add(None)
    assert pages[5].name_field.error
    pages[8].text_field.value = ""
    pages[8].save_entry(None)
    assert pages[8].text_field.error
    assert not pages[8].feedback.visible
    pages[8].set_mood(4)
    assert sum(button.selected for button in pages[8].mood_buttons) == 1
    pages[8].text_field.value = "Новая запись"
    pages[8].tag_field.value = "работа, прогулка"
    pages[8].save_entry(None)
    assert SAMPLE["diary"][0]["mood"] == "😊"
    assert SAMPLE["diary"][0]["tags"] == ["работа", "прогулка"]
    assert pages[8].feedback.visible and not pages[8].text_field.value
    assert not pages[8].text_field.error
    completed = SAMPLE["breathing_sessions"]
    with patch.object(breathing.asyncio, "sleep", new_callable=AsyncMock) as delay:
        asyncio.run(pages[12]._cycle())
    assert delay.await_count == 76
    assert SAMPLE["breathing_sessions"] == completed + 1
    assert pages[12].stop_button.disabled and not pages[12].start_button.disabled
    quote_page = pages[14]
    count = len(quotes.QUOTES)
    assert count > 400
    seen = set()
    for _ in range(count):
        assert quote_page.quote_text.value not in seen
        seen.add(quote_page.quote_text.value)
        assert quote_page.source.url.startswith("https://tolstoy.ru/online/90/")
        last = quote_page.quote_text.value
        quote_page.next(None)
    assert quote_page.quote_text.value != last
    for topic in quotes.TOPICS:
        quote_page.topic.value = topic
        quote_page.change_topic(None)
        assert quote_page._last_quote[2] == topic
    pages[7].date_field.value = "bad"
    pages[7].save_entry(None)
    assert pages[7].date_field.error
    pages[7].date_field.value = "2026-08-26"
    pages[7].hours.value = 7.5
    pages[7]._hours_changed(None)
    assert pages[7].hours_label.value == "7 ч 30 мин"
    pages[7].save_entry(None)
    assert SAMPLE["sleep"][0] == {"date": "2026-08-26", "hours": 7.5, "quality": 3}
    assert pages[7].saved.visible
    history_texts = [c.content.controls[0].controls[1].value for c in pages[7].history.controls]
    assert history_texts[0] == "7 ч 30 мин" and "7 ч" in history_texts  # old whole-hour record still opens
    home = dashboard.DashboardPage(lambda page: None)
    sleep_tile = home.cards[3].content.controls[1].value
    assert sleep_tile == "7 ч 30 мин", sleep_tile
    for time in ("7:30", "8:15"):
        pages[7].alarm_field.value = time
        pages[7].save_alarm(None)
    wake_up = [alarm for alarm in SAMPLE["alarms"] if alarm["label"] == "Пробуждение"]
    assert wake_up == [{"time": "08:15", "label": "Пробуждение"}]
    check_home_and_habits(dashboard, habits, settings)
    check_library()
    check_navigation()
    print(f"OK: {len(pages)} pages, backup/restore, sleep, focus stats, web storage, library and reader, "
          "mobile and desktop navigation")


if __name__ == "__main__":
    main()
