import flet as ft
from storage import load, save
from datetime import datetime

class SleepPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.hours = ft.Slider(min=0, max=12, divisions=24, label="{value} ч")
        self.quality = ft.Slider(min=1, max=5, divisions=4, label="{value}")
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

    def refresh(self):
        data = load()
        self.history.controls.clear()
        for s in data["sleep"][:14]:
            stars = "⭐" * s["quality"]
            color = ft.Colors.GREEN if s["hours"] >= 7 else ft.Colors.ORANGE if s["hours"] >= 6 else ft.Colors.RED
            self.history.controls.append(ft.Container(
                content=ft.Row([
                    ft.Text(s["date"], size=13, width=100),
                    ft.Text(f"{s['hours']} ч", size=14, weight=ft.FontWeight.BOLD, color=color, width=50),
                    ft.Text(stars, size=14),
                ]),
                padding=ft.padding.symmetric(10, 14), border_radius=12,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ))
        if getattr(self, "_page", None):
            self.update()