from datetime import datetime

import flet as ft

from storage import load, save
from ui import update_if_mounted


class SleepPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.date_field = ft.TextField(label="Дата YYYY-MM-DD", value=datetime.now().strftime("%Y-%m-%d"), border_radius=8)
        self.hours = ft.Slider(min=0, max=12, divisions=24, label="{value} ч", value=7)
        self.quality = ft.Slider(min=1, max=5, divisions=4, label="{value}", value=3)
        self.alarm_field = ft.TextField(label="Время пробуждения HH:MM", border_radius=8)
        self.history = ft.Column(spacing=10)
        self.controls = [
            ft.Text("Сон", size=32, weight=ft.FontWeight.BOLD),
            ft.Text("Фиксируй часы и качество, чтобы видеть восстановление", size=14, color=ft.Colors.GREY),
            ft.Container(
                content=ft.Column(
                    [
                        self.date_field,
                        ft.Text("Часы сна", weight=ft.FontWeight.W_600),
                        self.hours,
                        ft.Text("Качество сна", weight=ft.FontWeight.W_600),
                        self.quality,
                        ft.ElevatedButton("Сохранить", on_click=self.save_entry, height=44),
                    ],
                    spacing=12,
                ),
                padding=18,
                border_radius=8,
                bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.PURPLE),
            ),
            ft.Container(
                content=ft.Column([
                    ft.Text("Будильник пробуждения", weight=ft.FontWeight.W_600),
                    self.alarm_field,
                    ft.ElevatedButton("Сохранить будильник", on_click=self.save_alarm, height=44),
                ], spacing=10),
                padding=18,
                border_radius=8,
                bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.PURPLE),
            ),
            ft.Text("История", size=18, weight=ft.FontWeight.BOLD),
            self.history,
        ]
        self.refresh()

    def save_entry(self, e):
        date_value = (self.date_field.value or "").strip()
        try:
            datetime.strptime(date_value, "%Y-%m-%d")
        except ValueError:
            self.date_field.error_text = "Формат YYYY-MM-DD"
            update_if_mounted(self)
            return
        data = load()
        data["sleep"].insert(0, {"date": date_value, "hours": int(self.hours.value), "quality": int(self.quality.value)})
        save(data)
        self.date_field.error_text = None
        self.refresh()

    def save_alarm(self, e):
        value = (self.alarm_field.value or "").strip()
        try:
            alarm_time = datetime.strptime(value, "%H:%M").strftime("%H:%M")
        except ValueError:
            self.alarm_field.error_text = "Формат HH:MM"
            update_if_mounted(self)
            return
        data = load()
        alarm = next((item for item in data["alarms"] if item.get("label") == "Пробуждение"), None)
        if alarm is None:
            data["alarms"].append({"time": alarm_time, "label": "Пробуждение"})
        else:
            alarm["time"] = alarm_time
        save(data)
        self.alarm_field.value = alarm_time
        self.alarm_field.error_text = None
        update_if_mounted(self)

    def refresh(self):
        data = load()
        self.alarm_field.value = next(
            (item["time"] for item in data["alarms"] if item.get("label") == "Пробуждение"), "",
        )
        self.history.controls.clear()
        if not data["sleep"]:
            self.history.controls.append(ft.Text("Истории сна пока нет", color=ft.Colors.GREY))
        for item in data["sleep"][:14]:
            quality = int(item["quality"])
            color = ft.Colors.GREEN if item["hours"] >= 7 else ft.Colors.ORANGE if item["hours"] >= 6 else ft.Colors.RED
            self.history.controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(item["date"], expand=True, weight=ft.FontWeight.W_600),
                                    ft.Text(f"{item['hours']} ч", color=color, weight=ft.FontWeight.BOLD),
                                ]
                            ),
                            ft.ProgressBar(value=quality / 5, bar_height=8, border_radius=8, color=ft.Colors.PURPLE),
                            ft.Text(f"Качество: {quality}/5", size=12, color=ft.Colors.GREY),
                        ],
                        spacing=8,
                    ),
                    padding=14,
                    border_radius=8,
                    bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.PURPLE),
                )
            )
        update_if_mounted(self)
