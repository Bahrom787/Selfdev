from datetime import datetime

import flet as ft

from storage import load
from ui import update_if_mounted


class CalendarPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.info = ft.Text(size=18, weight=ft.FontWeight.BOLD)
        self.date_picker = ft.DatePicker(on_change=self._date_changed)
        self.items = ft.Column(spacing=10)
        self.controls = [
            ft.Text("Календарь", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Задачи и цели по выбранной дате", size=14, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.FilledButton("Выбрать дату", on_click=self.open_date_picker, height=44),
            self.info,
            self.items,
        ]
        self.show_date(datetime.now().strftime("%Y-%m-%d"))

    def open_date_picker(self, e):
        self.page.show_dialog(self.date_picker)

    def _date_changed(self, e):
        if self.date_picker.value:
            self.show_date(self.date_picker.value.strftime("%Y-%m-%d"))

    def show_date(self, date_str):
        self.info.value = date_str
        data = load()
        self.items.controls.clear()
        tasks = [t for t in data["schedule"] if t["date"] == date_str]
        goals = [g for g in data["goals"] if g.get("deadline") == date_str]
        for task in tasks:
            self.items.controls.append(self._item("Задача", task["text"], "Готово" if task.get("done") else "В работе", ft.Colors.TEAL))
        for goal in goals:
            self.items.controls.append(self._item("Цель", goal["text"], "Готово" if goal.get("done") else "Активна", ft.Colors.AMBER))
        if not tasks and not goals:
            self.items.controls.append(ft.Text("На эту дату ничего нет", color=ft.Colors.ON_SURFACE_VARIANT))
        update_if_mounted(self)

    def _item(self, title, text, state, color):
        return ft.Container(
            content=ft.Row(
                [
                    ft.Column(
                        [
                            ft.Text(title, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                            ft.Text(text, size=16, weight=ft.FontWeight.W_600),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    ft.Text(state, color=color),
                ]
            ),
            padding=14,
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.06, color),
        )
