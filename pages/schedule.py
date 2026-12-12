from datetime import datetime

import flet as ft

from storage import load, save
from ui import update_if_mounted


class SchedulePage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.task_field = ft.TextField(label="Задача", border_radius=8, col={"xs": 12, "md": 6})
        self.date_field = ft.TextField(
            label="Дата YYYY-MM-DD", value=datetime.now().strftime("%Y-%m-%d"),
            border_radius=8, col={"xs": 12, "md": 3},
        )
        self.reminder_field = ft.TextField(
            label="Напоминание HH:MM", border_radius=8, col={"xs": 12, "md": 3},
        )
        self.list_view = ft.Column(spacing=10)
        self.controls = [
            ft.Text("Задачи", size=32, weight=ft.FontWeight.BOLD),
            ft.Container(
                content=ft.Column(
                    [
                        ft.ResponsiveRow(
                            [self.task_field, self.date_field, self.reminder_field], run_spacing=8,
                        ),
                        ft.ElevatedButton("Добавить", on_click=self.add, height=44),
                    ],
                    spacing=10,
                ),
                padding=16,
                border_radius=8,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.GREY),
            ),
            self.list_view,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        tasks = sorted(enumerate(data["schedule"]), key=lambda item: (item[1]["date"], item[1].get("done", False)))
        self.list_view.controls.clear()
        if not tasks:
            self.list_view.controls.append(ft.Text("Задач пока нет", color=ft.Colors.GREY))
        for i, task in tasks:
            done = task.get("done", False)
            details = task["date"]
            if task.get("reminder"):
                details += f" · {task['reminder']}"
            self.list_view.controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Checkbox(value=done, on_change=lambda e, idx=i: self.toggle(idx, e.control.value)),
                            ft.Column(
                                [
                                    ft.Text(task["text"], size=16, weight=ft.FontWeight.W_600, color=ft.Colors.GREY if done else None),
                                    ft.Text(details, size=12, color=ft.Colors.GREY),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.TextButton("Удалить", on_click=lambda e, idx=i: self.delete(idx)),
                        ],
                    ),
                    padding=14,
                    border_radius=8,
                    bgcolor=ft.Colors.with_opacity(0.08 if not done else 0.04, ft.Colors.TEAL),
                )
            )
        update_if_mounted(self)

    def add(self, e):
        task = (self.task_field.value or "").strip()
        date_value = (self.date_field.value or "").strip()
        reminder = (self.reminder_field.value or "").strip()
        if not task:
            self.task_field.error_text = "Введите задачу"
            update_if_mounted(self)
            return
        try:
            datetime.strptime(date_value, "%Y-%m-%d")
        except ValueError:
            self.date_field.error_text = "Формат YYYY-MM-DD"
            update_if_mounted(self)
            return
        if reminder:
            try:
                reminder = datetime.strptime(reminder, "%H:%M").strftime("%H:%M")
            except ValueError:
                self.reminder_field.error_text = "Формат HH:MM"
                update_if_mounted(self)
                return
        data = load()
        data["schedule"].append({
            "text": task, "date": date_value, "done": False, "reminder": reminder or None,
        })
        save(data)
        self.task_field.value = ""
        self.task_field.error_text = None
        self.date_field.error_text = None
        self.reminder_field.value = ""
        self.reminder_field.error_text = None
        self.refresh()

    def toggle(self, i, val):
        data = load()
        data["schedule"][i]["done"] = val
        save(data)
        self.refresh()

    def delete(self, i):
        data = load()
        data["schedule"].pop(i)
        save(data)
        self.refresh()
