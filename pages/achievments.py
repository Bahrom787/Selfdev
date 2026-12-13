import flet as ft
from storage import load, save
from datetime import datetime
from ui import update_if_mounted
from library.reading import READING_ACHIEVEMENTS

ACHIEVEMENTS = [
    ("first_diary", "📝 Первая запись", "Создай запись в дневнике", lambda d: len(d["diary"]) >= 1),
    ("water_master", "💧 Водный баланс", "Выпей 8 стаканов за день",
     lambda d: any(w["glasses"] >= 8 for w in d["water"])),
    ("bookworm", "📚 Книжный червь", "Добавь 5 книг", lambda d: len(d["books"]) >= 5),
    ("streak_7", "🔥 Неделя силы", "Серия привычек 7+ дней",
     lambda d: any(h["streak"] >= 7 for h in d["habits"])),
    ("goals_3", "🎯 Целеустремлённый", "Поставь 3 цели", lambda d: len(d["goals"]) >= 3),
    ("balanced", "⚖️ Баланс", "Оцени все сферы жизни",
     lambda d: len(d["balance"]) >= 8),
    ("sleep_7", "🛌 Здоровый сон", "Спи 7+ часов",
     lambda d: any(s["hours"] >= 7 for s in d["sleep"])),
    ("zen", "🧘 Дзен", "Заверши дыхательную сессию", lambda d: d.get("breathing_sessions", 0) >= 1),
    # Library: «📖 Первая страница», «📅 Неделя чтения», «🏁 Первая книга», «⏳ 10 часов чтения».
    *READING_ACHIEVEMENTS,
]

def check_and_unlock(data):
    unlocked = {a["id"] for a in data["achievements"]}
    new = []
    for aid, title, _, cond in ACHIEVEMENTS:
        if aid not in unlocked and cond(data):
            data["achievements"].append({"id": aid, "unlocked_at": datetime.now().isoformat()})
            new.append(title)
    if new:
        save(data)
    return new

class AchievementsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.controls = [
            ft.Text("Достижения 🏆", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Маленькие победы — большие перемены", size=14, color=ft.Colors.ON_SURFACE_VARIANT),
        ]
        self.list = ft.Column(spacing=10)
        self.controls.append(self.list)
        self.refresh()

    def refresh(self):
        data = load()
        check_and_unlock(data)
        unlocked = {a["id"]: a["unlocked_at"][:10] for a in data["achievements"]}
        self.list.controls.clear()
        for aid, title, desc, _ in ACHIEVEMENTS:
            is_unlocked = aid in unlocked
            self.list.controls.append(ft.Container(
                content=ft.Row([
                    ft.Icon(ft.Icons.EMOJI_EVENTS if is_unlocked else ft.Icons.LOCK_OUTLINE, size=24),
                    ft.Column([
                        ft.Text(title, size=16, weight=ft.FontWeight.BOLD,
                                color=None if is_unlocked else ft.Colors.GREY),
                        ft.Text(desc, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text(f"Открыто: {unlocked[aid]}", size=11, color=ft.Colors.TEAL) if is_unlocked else ft.Container(),
                    ], expand=True, spacing=2),
                ]),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.15 if is_unlocked else 0.04,
                                               ft.Colors.AMBER if is_unlocked else ft.Colors.GREY),
            ))
        update_if_mounted(self)
