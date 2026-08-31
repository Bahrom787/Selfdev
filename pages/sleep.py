import flet as ft
from storage import load, save
from datetime import datetime
from ui import update_if_mounted

class SleepPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.hours = ft.Slider(min=0, max=12, divisions=24, label="{value} ч")
        self.quality = ft.Slider(min=1, max=5, divisions=4, label="{value}")
        self.alarm_field = ft.TextField(label="Будильник пробуждения", hint_text="HH:MM", width=180)
        self.controls = [
            ft.Text("Сон 🛌", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("Качественный сон — основа восстановления", size=14, color=ft.Colors.GREY),
            ft.Container(
                content=ft.Column([
                    ft.Text("Сколько часов ты спал?", weight=ft.FontWeight.W_500),
                    self.hours,
                    ft.Text("Качество сна (1 — ужасно, 5 — отлично)", weight=ft.FontWeight.W_500),
                    self.quality,
                    ft.ElevatedButton("Сохранить", on_click=self.save_entry, height=48),
                ], spacing=12),
                padding=20, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ),
            ft.Container(
                content=ft.Column([
                    ft.Text("Будильник пробуждения", weight=ft.FontWeight.W_600),
                    ft.Text("Настройка привязана к сну и пробуждению, а не к отдельному меню.", size=12, color=ft.Colors.GREY),
                    ft.Row([
                        self.alarm_field,
                        ft.ElevatedButton("Сохранить", on_click=self.save_alarm, height=48),
                    ], spacing=10, wrap=True),
                ], spacing=8),
                padding=20, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.BLACK),
            ),
            ft.Divider(),
            ft.Text("История", weight=ft.FontWeight.BOLD, size=16),
        ]
        self.history = ft.Column(spacing=8)
        self.controls.append(self.history)
        self.refresh()

    def save_entry(self, e):
        data = load()
        data["sleep"].insert(0, {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "hours": int(self.hours.value),
            "quality": int(self.quality.value),
        })
        save(data)
        self.refresh()

    def save_alarm(self, e):
        value = (self.alarm_field.value or "").strip()
        if not value:
            self.alarm_field.error_text = "Введите время"
            update_if_mounted(self)
            return
        try:
            datetime.strptime(value, "%H:%M")
        except ValueError:
            self.alarm_field.error_text = "Формат HH:MM"
            update_if_mounted(self)
            return

        data = load()
        data["alarms"] = [
            {"time": value, "label": "Пробуждение"} if a.get("label") == "Пробуждение" else a
            for a in data.get("alarms", [])
        ]
        if not any(a.get("label") == "Пробуждение" for a in data["alarms"]):
            data["alarms"].append({"time": value, "label": "Пробуждение"})
        save(data)
        self.alarm_field.error_text = None
        update_if_mounted(self)

    def refresh(self):
        data = load()
        self.history.controls.clear()
        alarm_time = next((a["time"] for a in data.get("alarms", []) if a.get("label") == "Пробуждение"), "")
        if alarm_time:
            self.alarm_field.value = alarm_time
        else:
            self.alarm_field.value = ""
        for s in data["sleep"][:14]:
            stars = "⭐" * s["quality"]
            color = ft.Colors.GREEN if s["hours"] >= 7 else ft.Colors.ORANGE if s["hours"] >= 6 else ft.Colors.RED
            self.history.controls.append(ft.Container(
                content=ft.Row([
                    ft.Text(s["date"], size=13, width=100),
                    ft.Text(f"{s['hours']} ч", size=14, weight=ft.FontWeight.BOLD, color=color, width=50),
                    ft.Text(stars, size=14),
                ]),
                padding=ft.Padding(10, 14, 10, 14), border_radius=12,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ))
        update_if_mounted(self)
