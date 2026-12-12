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
        sidebar, content = body.controls
        assert len(page.drawer.controls) == 18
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
            assert header.controls[1].value == page.drawer.controls[index].label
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
        await timer.start_btn.on_click(None)
        await asyncio.wait_for(timer._timer_task, timeout=3)
        assert timer.display.value == "00:00"
        assert timer.sessions == 1 and not timer.running
        await timer.start_btn.on_click(None)
        assert timer.sessions == 1 and not timer.running

        await timer.reset_btn.on_click(None)
        await timer.start_btn.on_click(None)
        short_mode = timer.mode_cards["short"][0]
        await short_mode.on_click(SimpleNamespace(control=short_mode))
        await asyncio.sleep(0)
        assert timer.display.value == "05:00" and not timer.running


def main():
    check_storage_roundtrip()

    from pages import (
        achievments, alarms, balance, books, breathing, burnout,
        calendar_page, dashboard, diary, goals, habits, install, mood_chart,
        pomodoro, quotes, schedule, sleep, water,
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
        install.InstallPage(),
    ]
    asyncio.run(check_pomodoro(pages[1]))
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
    assert pages[2].reminder_field.error_text
    pages[2].reminder_field.value = "9:30"
    pages[2].add(None)
    assert any(item["text"] == "Новая задача" and item["reminder"] == "09:30" for item in SAMPLE["schedule"])
    pages[2].task_field.value = ""
    pages[2].add(None)
    assert pages[2].task_field.error_text
    pages[4].goal_field.value = "Новая цель"
    pages[4].deadline.value = "2026-08-26"
    pages[4].add(None)
    assert any(item["text"] == "Новая цель" for item in SAMPLE["goals"])
    pages[4].goal_field.value = "Плохая дата"
    pages[4].deadline.value = "2026-99-99"
    pages[4].add(None)
    assert pages[4].deadline.error_text
    goal_idx = next(i for i, item in enumerate(SAMPLE["goals"]) if item["text"] == "Новая цель")
    pages[4].toggle(goal_idx, True)
    assert SAMPLE["goals"][goal_idx]["done"] is True
    pages[3].show_date("2026-08-26")
    assert len(pages[3].items.controls) >= 2
    pages[9].title_f.value = ""
    pages[9].add(None)
    assert pages[9].title_f.error_text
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
    assert pages[5].name_field.error_text
    pages[8].text_field.value = ""
    pages[8].save_entry(None)
    assert pages[8].text_field.error_text
    assert not pages[8].feedback.visible
    pages[8].set_mood(4)
    assert sum(button.selected for button in pages[8].mood_buttons) == 1
    pages[8].text_field.value = "Новая запись"
    pages[8].tag_field.value = "работа, прогулка"
    pages[8].save_entry(None)
    assert SAMPLE["diary"][0]["mood"] == "😊"
    assert SAMPLE["diary"][0]["tags"] == ["работа", "прогулка"]
    assert pages[8].feedback.visible and not pages[8].text_field.value
    assert not pages[8].text_field.error_text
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
    assert pages[7].date_field.error_text
    pages[7].date_field.value = "2026-08-26"
    pages[7].save_entry(None)
    assert any(item["date"] == "2026-08-26" for item in SAMPLE["sleep"])
    for time in ("7:30", "8:15"):
        pages[7].alarm_field.value = time
        pages[7].save_alarm(None)
    wake_up = [alarm for alarm in SAMPLE["alarms"] if alarm["label"] == "Пробуждение"]
    assert wake_up == [{"time": "08:15", "label": "Пробуждение"}]
    check_navigation()
    print(f"OK: {len(pages)} pages, mobile and desktop navigation")


if __name__ == "__main__":
    main()
