import os
import tempfile
from copy import deepcopy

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
    storage.FILE = os.path.join(tempfile.gettempdir(), "selfdev_smoke_data.json")
    try:
        storage.save({"theme": "dark"})
        assert storage.load()["theme"] == "dark"
        assert not os.path.exists(f"{storage.FILE}.tmp")
    finally:
        for path in (storage.FILE, f"{storage.FILE}.tmp"):
            if os.path.exists(path):
                os.remove(path)
        storage.FILE = old_file


def main():
    check_storage_roundtrip()

    from ai import coach
    from pages import (
        achievments, ai_coach, alarms, balance, books, breathing, burnout,
        calendar_page, dashboard, diary, goals, habits, install, mood_chart,
        pomodoro, quotes, schedule, sleep, water,
    )

    modules = [
        achievments, ai_coach, alarms, balance, books, breathing, burnout,
        calendar_page, dashboard, diary, goals, habits, install, mood_chart,
        pomodoro, quotes, schedule, sleep, water, coach,
    ]
    patch_storage(*modules)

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
        alarms.AlarmsPage(),
        achievments.AchievementsPage(),
        install.InstallPage(),
        ai_coach.AICoachPage(),
    ]
    pages[10].draw_wheel()
    pages[2].task_field.value = "Новая задача"
    pages[2].date_field.value = "2026-08-26"
    pages[2].add(None)
    assert any(item["text"] == "Новая задача" for item in SAMPLE["schedule"])
    pages[2].task_field.value = ""
    pages[2].add(None)
    assert pages[2].task_field.error_text
    print(f"OK: {len(pages)} pages")


if __name__ == "__main__":
    main()
