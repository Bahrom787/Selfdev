import asyncio
import math
import time

import flet as ft

from ui import update_if_mounted


MODES = {
    "focus": ("Фокус", 25, "Один конкретный шаг без отвлечений", ft.Colors.TEAL),
    "short": ("Короткий отдых", 5, "Встань, вода, глаза от экрана", ft.Colors.CYAN),
    "long": ("Длинный отдых", 15, "Спокойная перезагрузка перед новым блоком", ft.Colors.AMBER),
}


class PomodoroPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=0)
        self.mode = "focus"
        self.seconds = 25.0 * 60
        self.total_seconds = self.seconds
        self._deadline = 0.0
        self._timer_task = None
        self.sessions = 0

        self.mode_cards = {}
        self.phase = ft.Text("Фокус", size=18, weight=ft.FontWeight.BOLD)
        self.hint = ft.Text(MODES["focus"][2], size=14, color=ft.Colors.GREY, text_align=ft.TextAlign.CENTER)
        self.display = ft.Text("25:00", size=70, weight=ft.FontWeight.BOLD)
        self.percent = ft.Text("100%", size=14, color=ft.Colors.GREY)
        self.ring = ft.ProgressRing(
            width=240, height=240, stroke_width=13, value=1.0,
            color=ft.Colors.TEAL, bgcolor=ft.Colors.with_opacity(0.10, ft.Colors.TEAL),
            stroke_cap=ft.StrokeCap.ROUND,
        )
        self.bar = ft.ProgressBar(
            width=260, bar_height=8, value=1.0,
            color=ft.Colors.TEAL, bgcolor=ft.Colors.with_opacity(0.10, ft.Colors.TEAL),
            border_radius=8,
        )
        self.sessions_text = ft.Text("Сессий сегодня: 0", size=14, color=ft.Colors.GREY)
        self.start_btn = ft.ElevatedButton(
            "Старт", on_click=self.start, width=150, height=44,
            bgcolor=ft.Colors.TEAL, color=ft.Colors.WHITE, elevation=0,
        )
        self.pause_btn = ft.OutlinedButton("Пауза", on_click=self.pause, width=150, height=44, disabled=True)
        self.reset_btn = ft.TextButton("Сброс", on_click=self.reset, width=120, height=44)

        self.controls = [
            ft.Container(
                expand=True,
                alignment=ft.Alignment(0, -0.25),
                padding=ft.Padding(8, 16, 8, 16),
                content=ft.Column(
                    [
                        ft.Text("Pomodoro", size=34, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER),
                        ft.Text("Рабочие блоки и отдых без лишнего шума", size=14, color=ft.Colors.GREY),
                        ft.Row([self._mode_card(key) for key in MODES], alignment=ft.MainAxisAlignment.CENTER, spacing=10, wrap=True),
                        ft.Container(height=10),
                        ft.Stack(
                            [
                                self.ring,
                                ft.Container(
                                    width=240, height=240, alignment=ft.Alignment(0, 0),
                                    content=ft.Column(
                                        [self.phase, self.display, self.hint],
                                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                        alignment=ft.MainAxisAlignment.CENTER,
                                        spacing=6,
                                    ),
                                ),
                            ],
                            width=240,
                            height=240,
                        ),
                        self.percent,
                        self.bar,
                        ft.Row([self.start_btn, self.pause_btn, self.reset_btn], alignment=ft.MainAxisAlignment.CENTER, spacing=10, wrap=True),
                        self.sessions_text,
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=12,
                    scroll=ft.ScrollMode.AUTO,
                ),
            )
        ]
        self._sync_ui()

    def _mode_card(self, key):
        title, minutes, _, _ = MODES[key]
        title_text = ft.Text(title, size=14, weight=ft.FontWeight.BOLD)
        time_text = ft.Text(f"{minutes} мин", size=12)
        card = ft.Container(
            width=130,
            padding=ft.Padding(14, 10, 14, 10),
            border_radius=8,
            ink=True,
            data=key,
            on_click=self._select_mode,
            content=ft.Column([title_text, time_text], spacing=2, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        )
        self.mode_cards[key] = (card, title_text, time_text)
        return card

    @property
    def running(self):
        return self._timer_task is not None

    async def _select_mode(self, e):
        self.set_mode(e.control.data)

    def set_mode(self, mode):
        self._stop()
        if isinstance(mode, int):
            mode = {25: "focus", 5: "short", 15: "long"}.get(mode, "focus")
        self.mode = mode
        self.seconds = float(MODES[mode][1] * 60)
        self.total_seconds = self.seconds
        self._sync_ui()
        update_if_mounted(self)

    def _sync_ui(self):
        title, _, hint, color = MODES[self.mode]
        if self.seconds <= 0:
            self.phase.value = "Готово"
            self.hint.value = "Переключи режим или сбрось таймер"
        else:
            self.phase.value = title
            self.hint.value = hint
        self.ring.color = color
        self.ring.bgcolor = ft.Colors.with_opacity(0.10, color)
        self.bar.color = color
        self.bar.bgcolor = ft.Colors.with_opacity(0.10, color)
        self.start_btn.bgcolor = color
        self.start_btn.disabled = self.running or self.seconds <= 0
        self.pause_btn.disabled = not self.running
        self.reset_btn.disabled = False
        self._update_display()
        for key, (card, title_text, time_text) in self.mode_cards.items():
            active = key == self.mode
            card.bgcolor = ft.Colors.with_opacity(0.16 if active else 0.04, MODES[key][3])
            border_side = ft.BorderSide(1, ft.Colors.with_opacity(0.50 if active else 0.12, MODES[key][3]))
            card.border = ft.Border(border_side, border_side, border_side, border_side)
            title_text.color = MODES[key][3] if active else None
            time_text.color = ft.Colors.GREY

    def _update_display(self):
        remaining = max(0.0, self.seconds)
        m, s = divmod(math.ceil(remaining), 60)
        progress = max(0.0, min(1.0, remaining / (self.total_seconds or 1)))
        self.display.value = f"{m:02d}:{s:02d}"
        self.ring.value = progress
        self.bar.value = progress
        self.percent.value = f"{round(progress * 100)}% осталось"

    async def start(self, e):
        if self.running or self.seconds <= 0:
            return
        self._deadline = time.monotonic() + self.seconds
        self._timer_task = asyncio.create_task(self._tick())
        self._sync_ui()
        update_if_mounted(self)

    async def pause(self, e):
        if not self.running:
            return
        self.seconds = max(0.0, self._deadline - time.monotonic())
        self._stop()
        if self.seconds == 0:
            self._finish()
            return
        self._sync_ui()
        update_if_mounted(self)

    async def reset(self, e):
        self._stop()
        self.seconds = self.total_seconds
        self._sync_ui()
        update_if_mounted(self)

    def _stop(self):
        if self._timer_task is not None:
            self._timer_task.cancel()
            self._timer_task = None

    def _finish(self):
        self._timer_task = None
        self.sessions += 1
        self.sessions_text.value = f"Сессий сегодня: {self.sessions}"
        self._sync_ui()
        update_if_mounted(self)

    async def _tick(self):
        while True:
            self.seconds = max(0.0, self._deadline - time.monotonic())
            if self.seconds == 0:
                self._finish()
                return
            self._update_display()
            update_if_mounted(self)
            # Wake up when the displayed number of seconds should change.
            await asyncio.sleep(1 + self.seconds - math.ceil(self.seconds))
