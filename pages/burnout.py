from datetime import datetime

import flet as ft

from storage import load, save
from ui import update_if_mounted


TIPS = [
    "Сделай 10 медленных вдохов и выдохов",
    "Выпей стакан воды",
    "Выйди на 10-минутную прогулку без телефона",
    "Убери уведомления на 1 час",
    "Ложись спать раньше сегодня",
    "Запиши 3 вещи, за которые благодарен",
]


class BurnoutPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.mood = ft.Slider(min=1, max=10, divisions=9, label="{value}", value=5)
        self.result = ft.Text("Оцени состояние и получи короткий совет", size=16, color=ft.Colors.ON_SURFACE_VARIANT)
        self.controls = [
            ft.Text("Анти-выгорание", size=28, weight=ft.FontWeight.W_700),
            ft.Text("1 — совсем тяжело, 10 — отличное состояние", color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Container(
                content=ft.Column(
                    [
                        self.mood,
                        ft.FilledButton("Получить совет", on_click=self.give_tip, height=44),
                        self.result,
                    ],
                    spacing=12,
                ),
                padding=18,
                border_radius=12,
                bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.AMBER),
            ),
            ft.Text("Базовые практики", size=18, weight=ft.FontWeight.BOLD),
            ft.Column([ft.Text(f"{i + 1}. {tip}") for i, tip in enumerate(TIPS)], spacing=8),
        ]

    def give_tip(self, e):
        val = int(self.mood.value)
        data = load()
        data["burnout_checks"].insert(0, {"date": datetime.now().isoformat(), "score": val})
        save(data)
        if val <= 3:
            self.result.value = "Сейчас лучше снизить нагрузку: пауза, вода, короткий разговор с близким."
        elif val <= 6:
            self.result.value = "Состояние среднее. Сделай один спокойный блок: дыхание 4-7-8 или прогулка."
        else:
            self.result.value = "Состояние хорошее. Закрепи его: закончи одну важную задачу и не перегружай вечер."
        self.result.color = None
        update_if_mounted(self)
