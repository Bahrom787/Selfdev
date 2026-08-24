import flet as ft
from storage import load, save
from datetime import datetime, timedelta

class HabitsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.name_field = ft.TextField(label="Новая привычка", expand=True, border_radius=12)
        self.list = ft.Column(spacing=12)
        self.controls = [
            ft.Text("Привычки 🔥", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("Маленькие шаги — большие перемены", size=14, color=ft.Colors.GREY),
            ft.Row([self.name_field, ft.IconButton(ft.Icons.ADD_CIRCLE, on_click=self.add, icon_size=32)]),
            ft.Divider(),
            self.list,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        self.list.controls.clear()
        today = datetime.now().date()
        for i, h in enumerate(data["habits"]):
            # Сетка последних 30 дней
            grid = ft.Row(spacing=3, wrap=ft.WrapAlignment.START)
            for d in range(29, -1, -1):
                day = (today - timedelta(days=d)).isoformat()
                done = h["days"].get(day, False)
                grid.controls.append(ft.Container(
                    width=14, height=14, border_radius=3,
                    bgcolor=ft.Colors.TEAL if done else ft.Colors.with_opacity(0.1, ft.Colors.TEAL),
                    tooltip=day,
                ))
            self.list.controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(h["name"], size=18, weight=ft.FontWeight.W_500, expand=True),
                        ft.Container(
                            content=ft.Text(f"🔥 {h['streak']}", size=14, weight=ft.FontWeight.BOLD),
                            padding=ft.padding.symmetric(6, 12),
                            border_radius=20,
                            bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.AMBER),
                        ),
                        ft.IconButton(ft.Icons.DELETE_OUTLINE, on_click=lambda e, idx=i: self.delete(idx)),
                    ]),
                    grid,
                    ft.ElevatedButton(
                        "Отметить сегодня ✓" if not h["days"].get(today.isoformat()) else "✓ Выполнено",
                        on_click=lambda e, idx=i: self.toggle(idx),
                        disabled=h["days"].get(today.isoformat(), False),
                    ),
                ], spacing=8),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK if load()["theme"]=="light" else ft.Colors.WHITE),
            ))
        if getattr(self, "_page", None):
            self.update()

    def add(self, e):
        if not self.name_field.value: return
        data = load()
        data["habits"].append({"name": self.name_field.value, "streak": 0, "days": {}})
        save(data)
        self.name_field.value = ""
        self.refresh()

    def toggle(self, i):
        data = load()
        today = datetime.now().date().isoformat()
        h = data["habits"][i]
        if h["days"].get(today): return
        h["days"][today] = True
        # пересчёт серии
        streak = 0
        d = datetime.now().date()
        while h["days"].get(d.isoformat()):
            streak += 1
            d -= timedelta(days=1)
        h["streak"] = streak
        save(data)
        self.refresh()

    def delete(self, i):
        data = load()
        data["habits"].pop(i)
        save(data)
        self.refresh()