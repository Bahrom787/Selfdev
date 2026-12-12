from datetime import datetime, timedelta

import flet as ft

from storage import load, save
from ui import update_if_mounted


class HabitsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.name_field = ft.TextField(label="Новая привычка", border_radius=8)
        self.list = ft.Column(spacing=10)
        self.controls = [
            ft.Text("Привычки", size=32, weight=ft.FontWeight.BOLD),
            ft.Text("Отмечай только то, что реально сделал сегодня", size=14, color=ft.Colors.GREY),
            ft.Container(
                content=ft.Column([self.name_field, ft.ElevatedButton("Добавить", on_click=self.add, height=44)]),
                padding=16,
                border_radius=8,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.GREY),
            ),
            self.list,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        today = datetime.now().date()
        self.list.controls.clear()
        if not data["habits"]:
            self.list.controls.append(ft.Text("Привычек пока нет", color=ft.Colors.GREY))
        for i, habit in enumerate(data["habits"]):
            grid = ft.Row(spacing=4, wrap=True)
            for offset in range(29, -1, -1):
                day = (today - timedelta(days=offset)).isoformat()
                done = habit["days"].get(day, False)
                grid.controls.append(
                    ft.Container(
                        width=15,
                        height=15,
                        border_radius=3,
                        bgcolor=ft.Colors.TEAL if done else ft.Colors.with_opacity(0.10, ft.Colors.TEAL),
                        tooltip=day,
                    )
                )
            marked_today = habit["days"].get(today.isoformat(), False)
            self.list.controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(habit["name"], size=17, weight=ft.FontWeight.W_600, expand=True),
                                    ft.Text(f"Серия: {habit['streak']}", color=ft.Colors.GREY),
                                    ft.TextButton("Удалить", on_click=lambda e, idx=i: self.delete(idx)),
                                ]
                            ),
                            grid,
                            ft.ElevatedButton(
                                "Выполнено сегодня" if marked_today else "Отметить сегодня",
                                on_click=lambda e, idx=i: self.toggle(idx),
                                disabled=marked_today,
                                height=40,
                            ),
                        ],
                        spacing=10,
                    ),
                    padding=16,
                    border_radius=8,
                    bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.TEAL),
                )
            )
        update_if_mounted(self)

    def add(self, e):
        name = (self.name_field.value or "").strip()
        if not name:
            self.name_field.error_text = "Введите привычку"
            update_if_mounted(self)
            return
        data = load()
        data["habits"].append({"name": name, "streak": 0, "days": {}})
        save(data)
        self.name_field.value = ""
        self.name_field.error_text = None
        self.refresh()

    def toggle(self, i):
        data = load()
        today = datetime.now().date().isoformat()
        habit = data["habits"][i]
        if habit["days"].get(today):
            return
        habit["days"][today] = True
        streak = 0
        day = datetime.now().date()
        while habit["days"].get(day.isoformat()):
            streak += 1
            day -= timedelta(days=1)
        habit["streak"] = streak
        save(data)
        self.refresh()

    def delete(self, i):
        data = load()
        data["habits"].pop(i)
        save(data)
        self.refresh()
