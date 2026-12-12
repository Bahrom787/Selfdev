import flet as ft
from storage import load
from datetime import datetime, timedelta
from ui import update_if_mounted

MOOD_SCORE = {"😔": 1, "😕": 2, "😐": 3, "🙂": 4, "😊": 5, "🤩": 6}


class MoodChartPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.controls = [
            ft.Text("График настроения 📈", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Последние 14 дней", size=14, color=ft.Colors.ON_SURFACE_VARIANT),
        ]
        self.chart = ft.Container(height=220, padding=16, border_radius=16,
                                  bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK))
        self.controls.append(self.chart)
        self.stats = ft.Row(spacing=12)
        self.controls.append(self.stats)
        self.refresh()

    def refresh(self):
        data = load()
        today = datetime.now().date()
        days = []
        for day_offset in range(13, -1, -1):
            date = (today - timedelta(days=day_offset)).strftime("%Y-%m-%d")
            entries = [e for e in data["diary"] if e["date"].startswith(date)]
            avg = sum(MOOD_SCORE.get(e["mood"], 3) for e in entries) / len(entries) if entries else 0
            days.append((date[-5:], avg))

        bars = ft.Row(
            spacing=4, vertical_alignment=ft.CrossAxisAlignment.END, height=188,
            scroll=ft.ScrollMode.AUTO,
        )
        for date, value in days:
            height = int(value * 28) if value else 4
            color = (ft.Colors.RED if value <= 2 else ft.Colors.ORANGE if value <= 3
                     else ft.Colors.AMBER if value <= 4 else ft.Colors.TEAL if value <= 5
                     else ft.Colors.GREEN)
            bars.controls.append(ft.Column([
                ft.Container(width=18, height=height,
                            border_radius=ft.BorderRadius(top_left=6, top_right=6, bottom_left=0, bottom_right=0),
                             bgcolor=color),
                ft.Text(date[-2:], size=9, color=ft.Colors.ON_SURFACE_VARIANT),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4))

        self.chart.content = bars
        values = [value for _, value in days if value > 0]
        average = sum(values) / len(values) if values else 0
        best = max(values) if values else 0
        worst = min(values) if values else 0
        self.stats.controls = [
            self._stat("Среднее", f"{average:.1f}", ft.Colors.TEAL),
            self._stat("Лучший", f"{best:.1f}", ft.Colors.GREEN),
            self._stat("Худший", f"{worst:.1f}", ft.Colors.RED),
        ]
        update_if_mounted(self)

    def _stat(self, label, value, color):
        return ft.Container(
            content=ft.Column([
                ft.Text(label, size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Text(value, size=22, weight=ft.FontWeight.BOLD, color=color),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
            padding=12, border_radius=12, expand=True,
            bgcolor=ft.Colors.with_opacity(0.08, color),
        )
