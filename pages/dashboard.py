from datetime import datetime

import flet as ft

from storage import load


class DashboardPage(ft.Column):
    def __init__(self, go):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=18)
        data = load()
        today = datetime.now().date().isoformat()

        tasks = [t for t in data["schedule"] if t["date"] == today]
        done_tasks = sum(1 for t in tasks if t.get("done"))
        water_today = next((w["glasses"] for w in data["water"] if w["date"] == today), 0)
        sleep_last = data["sleep"][0]["hours"] if data["sleep"] else 0
        active_goals = sum(1 for g in data["goals"] if not g.get("done"))
        habits_done = sum(1 for h in data["habits"] if h.get("days", {}).get(today))
        habits_total = len(data["habits"])

        hour = datetime.now().hour
        greeting = "Доброе утро" if hour < 12 else "Добрый день" if hour < 18 else "Добрый вечер"

        def stat(title, value, detail, color, target):
            return ft.Container(
                content=ft.Column(
                    [
                        ft.Text(title, size=12, color=ft.Colors.GREY),
                        ft.Text(str(value), size=30, weight=ft.FontWeight.BOLD, color=color),
                        ft.Text(detail, size=12, color=ft.Colors.GREY),
                    ],
                    spacing=2,
                ),
                padding=14,
                border_radius=8,
                col={"xs": 6, "sm": 4, "lg": 2},
                bgcolor=ft.Colors.with_opacity(0.08, color),
                ink=True,
                on_click=lambda e: go(target),
            )

        next_items = sorted([t for t in data["schedule"] if not t.get("done")], key=lambda t: t["date"])[:4]
        next_list = ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text(item["date"], width=96, size=12, color=ft.Colors.GREY),
                            ft.Text(item["text"], expand=True),
                        ],
                    ),
                    padding=ft.Padding(12, 10, 12, 10),
                    border_radius=8,
                    bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.TEAL),
                )
                for item in next_items
            ] or [ft.Text("Ближайших задач пока нет", color=ft.Colors.GREY)],
            spacing=8,
        )

        self.controls = [
            ft.Column(
                [
                    ft.Text(greeting, size=34, weight=ft.FontWeight.BOLD),
                    ft.Text(datetime.now().strftime("%d.%m.%Y"), size=14, color=ft.Colors.GREY),
                ],
                spacing=2,
            ),
            ft.ResponsiveRow(
                [
                    stat("Задачи сегодня", f"{done_tasks}/{len(tasks)}", "на сегодня", ft.Colors.TEAL, 2),
                    stat("Вода", f"{water_today}/8", "стаканов", ft.Colors.BLUE, 6),
                    stat("Сон", sleep_last, "часов", ft.Colors.PURPLE, 7),
                    stat("Цели", active_goals, "активных", ft.Colors.AMBER, 4),
                    stat("Привычки", f"{habits_done}/{habits_total}", "сегодня", ft.Colors.GREEN, 5),
                    stat("Дневник", len(data["diary"]), "записей", ft.Colors.PINK, 8),
                ],
                spacing=12,
                run_spacing=12,
            ),
            ft.Container(
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Text("Ближайшие задачи", size=18, weight=ft.FontWeight.BOLD, expand=True),
                                ft.TextButton("Открыть", on_click=lambda e: go(2)),
                            ]
                        ),
                        next_list,
                    ],
                    spacing=10,
                ),
                padding=18,
                border_radius=8,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.GREY),
            ),
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text("Фокус на сегодня", size=18, weight=ft.FontWeight.BOLD),
                        ft.Text("Выбери одну важную задачу, запусти Pomodoro и закрой её без переключений.", color=ft.Colors.GREY),
                        ft.ElevatedButton("Открыть Pomodoro", on_click=lambda e: go(1), height=44),
                    ],
                    spacing=10,
                ),
                padding=18,
                border_radius=8,
                bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.TEAL),
            ),
        ]
