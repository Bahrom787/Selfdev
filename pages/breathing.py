import asyncio

import flet as ft

from storage import load, save
from ui import update_if_mounted


PHASES = (("Вдох", 4, 1.25), ("Задержка", 7, 1.25), ("Выдох", 8, 1.0))
CYCLE_COUNT = 4


class BreathingPage(ft.Column):
    def __init__(self):
        super().__init__(
            expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            scroll=ft.ScrollMode.AUTO, spacing=16,
        )
        self.circle = ft.Container(
            width=156,
            height=156,
            shape=ft.BoxShape.CIRCLE,
            bgcolor=ft.Colors.with_opacity(0.26, ft.Colors.TEAL),
            animate_scale=ft.Animation(4000),
        )
        self.label = ft.Text("Готово к старту", size=20, weight=ft.FontWeight.W_600, text_align=ft.TextAlign.CENTER)
        self.phase = ft.Text("Дыхание", size=16, text_align=ft.TextAlign.CENTER)
        self.countdown = ft.Text("4–7–8", size=28, weight=ft.FontWeight.W_700, text_align=ft.TextAlign.CENTER)
        self._task = None
        self.start_button = ft.FilledButton("Старт", icon=ft.Icons.PLAY_ARROW, on_click=self.start, height=44)
        self.stop_button = ft.OutlinedButton("Стоп", icon=ft.Icons.STOP, on_click=self.stop, height=44, disabled=True)
        self.controls = [
            ft.Text("Дыхание", size=28, weight=ft.FontWeight.W_700),
            self.label,
            ft.Stack(
                [
                    self.circle,
                    ft.Column(
                        [self.phase, self.countdown], tight=True, spacing=4,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                ],
                width=204, height=204,
                alignment=ft.Alignment.CENTER,
            ),
            ft.Row(
                [self.start_button, self.stop_button],
                alignment=ft.MainAxisAlignment.CENTER, spacing=10, wrap=True,
            ),
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text("Как выполнять", weight=ft.FontWeight.BOLD),
                        ft.Text("Вдох — 4 секунды"),
                        ft.Text("Задержка — 7 секунд"),
                        ft.Text("Выдох — 8 секунд"),
                        ft.Text("Всего 4 цикла"),
                    ],
                    spacing=5,
                ),
                width=280,
                padding=16,
                border_radius=12,
                bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.TEAL),
            ),
        ]

    async def start(self, e):
        if self._task is not None:
            return
        self.start_button.disabled = True
        self.stop_button.disabled = False
        self._task = self.page.run_task(self._cycle)
        update_if_mounted(self)

    async def stop(self, e):
        if self._task is not None:
            self._task.cancel()
            self._task = None
            self._reset_display("Сессия остановлена")

    def _reset_display(self, status):
        self.label.value = status
        self.phase.value = "Дыхание"
        self.countdown.value = "4–7–8"
        self.circle.scale = 1.0
        self.start_button.disabled = False
        self.stop_button.disabled = True
        update_if_mounted(self)

    async def _cycle(self):
        for cycle in range(1, CYCLE_COUNT + 1):
            self.label.value = f"Цикл {cycle} из {CYCLE_COUNT}"
            for phase, duration, scale in PHASES:
                self.phase.value = phase
                self.circle.scale = scale
                self.circle.animate_scale = ft.Animation(duration * 1000)
                for seconds in range(duration, 0, -1):
                    self.countdown.value = str(seconds)
                    update_if_mounted(self)
                    await asyncio.sleep(1)
        data = load()
        data["breathing_sessions"] += 1
        save(data)
        self._task = None
        self._reset_display("Сессия завершена")
