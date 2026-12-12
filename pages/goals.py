from datetime import datetime

import flet as ft

from storage import load, save
from ui import update_if_mounted


class GoalsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.goal_field = ft.TextField(label="Цель", border_radius=12, focused_border_color=ft.Colors.PRIMARY, focused_border_width=2, col={"xs": 12, "md": 8})
        self.deadline = ft.TextField(label="Дедлайн YYYY-MM-DD", border_radius=12, focused_border_color=ft.Colors.PRIMARY, focused_border_width=2, col={"xs": 12, "md": 4})
        self.summary = ft.Column(spacing=8)
        self.list = ft.Column(spacing=10)
        self.controls = [
            ft.Text("Цели", size=28, weight=ft.FontWeight.W_700),
            ft.Container(
                content=ft.Column(
                    [
                        ft.ResponsiveRow([self.goal_field, self.deadline], run_spacing=8),
                        ft.FilledButton("Добавить цель", on_click=self.add, height=44),
                    ],
                    spacing=10,
                ),
                padding=16,
                border_radius=12,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            ),
            self.summary,
            self.list,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        done = sum(1 for g in data["goals"] if g.get("done"))
        total = len(data["goals"])
        self.summary.controls = [
            ft.Row(
                [
                    ft.Text("Прогресс", weight=ft.FontWeight.BOLD, expand=True),
                    ft.Text(f"{done}/{total}", color=ft.Colors.ON_SURFACE_VARIANT),
                ]
            ),
            ft.ProgressBar(value=done / total if total else 0, bar_height=8, border_radius=12, color=ft.Colors.TEAL),
        ]
        self.list.controls.clear()
        if not data["goals"]:
            self.list.controls.append(ft.Text("Целей пока нет", color=ft.Colors.ON_SURFACE_VARIANT))
        for i, goal in enumerate(data["goals"]):
            done = goal.get("done", False)
            self.list.controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Checkbox(value=done, on_change=lambda e, idx=i: self.toggle(idx, e.control.value)),
                            ft.Column(
                                [
                                    ft.Text(goal["text"], size=16, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT if done else None),
                                    ft.Text(f"до {goal['deadline']}", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.TextButton("Удалить", on_click=lambda e, idx=i: self.delete(idx)),
                        ],
                    ),
                    padding=14,
                    border_radius=12,
                    bgcolor=ft.Colors.with_opacity(0.08 if not done else 0.04, ft.Colors.AMBER),
                )
            )
        update_if_mounted(self)

    def add(self, e):
        goal = (self.goal_field.value or "").strip()
        deadline = (self.deadline.value or "").strip()
        if not goal:
            self.goal_field.error = "Введите цель"
            update_if_mounted(self)
            return
        try:
            datetime.strptime(deadline, "%Y-%m-%d")
        except ValueError:
            self.deadline.error = "Формат YYYY-MM-DD"
            update_if_mounted(self)
            return
        data = load()
        data["goals"].append({"text": goal, "deadline": deadline, "done": False})
        save(data)
        self.goal_field.value = ""
        self.goal_field.error = None
        self.deadline.value = ""
        self.deadline.error = None
        self.refresh()

    def toggle(self, i, val):
        data = load()
        data["goals"][i]["done"] = val
        save(data)
        self.refresh()

    def delete(self, i):
        data = load()
        data["goals"].pop(i)
        save(data)
        self.refresh()
