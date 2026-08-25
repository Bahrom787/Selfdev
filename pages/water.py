import flet as ft
from storage import load, save
from datetime import datetime
from ui import update_if_mounted

GOAL = 8  # стаканов в день

class WaterPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        self.controls = [
            ft.Text("Вода 💧", size=28, weight=ft.FontWeight.BOLD),
            ft.Text(f"Цель: {GOAL} стаканов в день", size=14, color=ft.Colors.GREY),
        ]
        self.refresh()

    def refresh(self):
        data = load()
        today = datetime.now().date().isoformat()
        entry = next((w for w in data["water"] if w["date"] == today), None)
        count = entry["glasses"] if entry else 0

        # Визуализация стаканов
        glasses = ft.Row(spacing=6, alignment=ft.MainAxisAlignment.CENTER)
        for i in range(GOAL):
            filled = i < count
            glasses.controls.append(ft.Icon(
                ft.Icons.WATER_DROP,
                size=32,
                color=ft.Colors.BLUE_400 if filled else ft.Colors.with_opacity(0.2, ft.Colors.BLUE),
            ))

        self.controls = [
            ft.Text("Вода 💧", size=28, weight=ft.FontWeight.BOLD),
            ft.Text(f"{count} / {GOAL} стаканов", size=18, weight=ft.FontWeight.W_500),
            ft.ProgressRing(width=180, height=180, stroke_width=14, value=min(count, GOAL)/GOAL),
            glasses,
            ft.Row([
                ft.ElevatedButton("+ 1 стакан", on_click=self.add, icon=ft.Icons.ADD),
                ft.OutlinedButton("- 1", on_click=self.remove, icon=ft.Icons.REMOVE),
            ], spacing=8),
            ft.Text("💡 Пей воду равномерно в течение дня", size=13, color=ft.Colors.GREY, text_align=ft.TextAlign.CENTER),
        ]
        update_if_mounted(self)

    def add(self, e):
        data = load()
        today = datetime.now().date().isoformat()
        entry = next((w for w in data["water"] if w["date"] == today), None)
        if entry:
            entry["glasses"] += 1
        else:
            data["water"].append({"date": today, "glasses": 1})
        save(data)
        self.refresh()

    def remove(self, e):
        data = load()
        today = datetime.now().date().isoformat()
        entry = next((w for w in data["water"] if w["date"] == today), None)
        if entry and entry["glasses"] > 0:
            entry["glasses"] -= 1
        save(data)
        self.refresh()
