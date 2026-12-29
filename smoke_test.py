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
        assert len(page.drawer.controls) == 18
        assert pattern.visible
        assert isinstance(content.content, app.DashboardPage)
        assert navigation.visible == (width < 760)
        assert header.visible == navigation.visible
        assert sidebar.visible != navigation.visible
        navigation.selected_index = 1
        asyncio.run(navigation.on_change(SimpleNamespace(control=navigation)))
        assert isinstance(content.content, app.SchedulePage)
        navigation.selected_index = 4
        asyncio.run(navigation.on_change(SimpleNamespace(control=navigation)))
        assert page.drawer_open and navigation.selected_index == 1
        for index in range(18):
            page.drawer.selected_index = index
            asyncio.run(page.drawer.on_change(SimpleNamespace(control=page.drawer)))
            assert not page.drawer_open
            assert header.content.controls[1].value == page.drawer.controls[index].label
            assert pattern.visible == (index == 0)
            assert frozen_note.visible == (index in (2, 3, 4, 5, 7, 8, 10))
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


def main():
    check_storage_roundtrip()
    check_backup_and_restore()
    check_sleep_format()
    check_restart_persistence()
    check_web_storage()

    from pages import (
        achievments, alarms, balance, breathing, burnout,
        calendar_page, dashboard, diary, goals, habits, install, mood_chart,
        pomodoro, quotes, schedule, settings, sleep, water,
    )

    modules = [
        achievments, alarms, balance, breathing, burnout,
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
    pages[9].draw_wheel()
    assert pages[9].wheel_container.content is not None
    pages[12].give_tip(None)
    assert SAMPLE["burnout_checks"][0]["score"] == 5
    pages[14].time_field.value = "9:01"
    pages[14].label_field.value = "Зарядка"
    pages[14].add(None)
    due = datetime(2026, 8, 25, 9, 1)
    pages[14]._check_due_alarms(due)
    pages[14]._check_due_alarms(due)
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
        asyncio.run(pages[11]._cycle())
    assert delay.await_count == 76
    assert SAMPLE["breathing_sessions"] == completed + 1
    assert pages[11].stop_button.disabled and not pages[11].start_button.disabled
    quote_page = pages[13]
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
    check_navigation()
    print(f"OK: {len(pages)} pages, backup/restore, sleep, focus stats, web storage, mobile and desktop navigation")


if __name__ == "__main__":
    main()
