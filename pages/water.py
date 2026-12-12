from datetime import datetime

import flet as ft

from storage import load, save
from ui import update_if_mounted


GOAL = 8


class WaterPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.refresh()

    def refresh(self):
        data = load()
        today = datetime.now().date().isoformat()
        entry = next((w for w in data["water"] if w["date"] == today), None)
        count = entry["glasses"] if entry else 0
        progress = min(count, GOAL) / GOAL

        marks = ft.Row(
            [
                ft.Container(
                    width=28,
                    height=28,
                    border_radius=6,
                    bgcolor=ft.Colors.BLUE_400 if i < count else ft.Colors.with_opacity(0.10, ft.Colors.BLUE),
                )
                for i in range(GOAL)
            ],
            spacing=7,
            alignment=ft.MainAxisAlignment.CENTER,
            wrap=True,
        )

        history = ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text(w["date"], expand=True),
                            ft.Text(f"{w['glasses']} стак.", color=ft.Colors.ON_SURFACE_VARIANT),
                        ]
                    ),
                    padding=ft.Padding(12, 10, 12, 10),
                    border_radius=12,
                    bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLUE),
                )
                for w in sorted(data["water"], key=lambda w: w["date"], reverse=True)[:7]
            ] or [ft.Text("Истории пока нет", color=ft.Colors.ON_SURFACE_VARIANT)],
            spacing=8,
        )

        self.controls = [
            ft.Text("Вода", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Цель: 8 стаканов в день", size=14, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text(f"{count}/{GOAL}", size=56, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER),
                        ft.ProgressBar(value=progress, bar_height=10, border_radius=12, color=ft.Colors.BLUE),
                        marks,
                        ft.Row(
                            [
                                ft.FilledButton("+1 стакан", on_click=self.add, height=44),
                                ft.OutlinedButton("-1", on_click=self.remove, height=44),
                            ],
                            alignment=ft.MainAxisAlignment.CENTER,
                            spacing=10,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=16,
                ),
                padding=20,
                border_radius=12,
                bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.BLUE),
            ),
            ft.Text("История", size=18, weight=ft.FontWeight.BOLD),
            history,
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
