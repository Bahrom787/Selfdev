import asyncio
import math
import time
from datetime import date, timedelta

import flet as ft

import ui
from storage import load, save, today_key
from ui import update_if_mounted


MODES = {
    "focus": ("Фокус", 25, "Один конкретный шаг без отвлечений", ui.PRIMARY),
    "short": ("Короткий отдых", 5, "Встань, вода, глаза от экрана", ui.ACCENT),
    "long": ("Длинный отдых", 15, "Спокойная перезагрузка перед новым блоком", ui.ACCENT),
}
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def record_focus_session(day=None):
    """Count one finished focus block for the local date. Breaks are not counted."""
    data = load()
    stats = data.setdefault("pomodoro", {})
    key = day or today_key()
    stats[key] = stats.get(key, 0) + 1
    save(data)
    return stats[key]


def focus_sessions(day=None):
    return load().get("pomodoro", {}).get(day or today_key(), 0)


class PomodoroPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=0,
                         horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        self.mode = "focus"
        self.seconds = 25.0 * 60
        self.total_seconds = self.seconds
        self._deadline = 0.0
        self._timer_task = None

        self.mode_cards = {}
        self.phase = ft.Text("Фокус", size=16, weight=ft.FontWeight.W_700)
        self.hint = ui.muted(MODES["focus"][2], 12, text_align=ft.TextAlign.CENTER, width=170)
        self.display = ft.Text("25:00", size=56, weight=ft.FontWeight.W_800)
        self.percent = ui.muted("100% осталось", 13)
        self.ring = ft.ProgressRing(
            width=236, height=236, stroke_width=10, value=1.0,
            color=ui.PRIMARY, bgcolor=ft.Colors.with_opacity(0.10, ui.PRIMARY),
            stroke_cap=ft.StrokeCap.ROUND,
        )
        self.frame = ui.BorderBeam(
            ft.Stack(
                [
                    self.ring,
                    ft.Container(
                        width=236, height=236, alignment=ft.Alignment.CENTER,
                        content=ft.Column([self.phase, self.display, self.hint],
                                          horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                          alignment=ft.MainAxisAlignment.CENTER, spacing=2),
                    ),
                ],
                width=236, height=236,
            ),
            size=276,
        )
        self.sessions_text = ft.Text("Фокус-сессий сегодня: 0", size=15, weight=ft.FontWeight.W_600)
        self.history = ft.Row(spacing=6, alignment=ft.MainAxisAlignment.CENTER, wrap=True)
        self.start_btn = ui.primary_button("Старт", self.start, ft.Icons.PLAY_ARROW_ROUNDED, width=150)
        self.pause_btn = ui.secondary_button("Пауза", self.pause, ft.Icons.PAUSE_ROUNDED, width=150, disabled=True)
        self.reset_btn = ui.quiet_button("Сброс", self.reset, ft.Icons.REPLAY_ROUNDED, height=46)

        self.controls = [
            ft.Container(
                padding=ft.Padding(4, 8, 4, 16),
                content=ft.Column(
                    [
                        ui.heading("Pomodoro", "Рабочие блоки и отдых без лишнего шума"),
                        ft.Row([self._mode_card(key) for key in MODES], alignment=ft.MainAxisAlignment.CENTER,
                               spacing=8, run_spacing=8, wrap=True),
                        ft.Container(height=6),
                        self.frame,
                        self.percent,
                        ft.Row([self.start_btn, self.pause_btn, self.reset_btn],
                               alignment=ft.MainAxisAlignment.CENTER, spacing=10, run_spacing=10, wrap=True),
                        ui.card(
                            ft.Column([self.sessions_text, ui.muted("Перерывы сюда не входят. Последние 7 дней:", 12),
                                       self.history],
                                      horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
                            padding=16, width=360,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=14,
                ),
            )
        ]
        self.refresh()

    def _mode_card(self, key):
        title, minutes, _, _ = MODES[key]
        title_text = ft.Text(title, size=13, weight=ft.FontWeight.W_700)
        time_text = ui.muted(f"{minutes} мин", 12)
        card = ft.Container(
            width=112,
            padding=ft.Padding(10, 8, 10, 8),
            border_radius=12,
            ink=True,
            data=key,
            on_click=self._select_mode,
            tooltip=f"{title}, {minutes} минут",
            animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            content=ft.Column([title_text, time_text], spacing=0, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        )
        self.mode_cards[key] = (card, title_text, time_text)
        return card

    # ----------------------------------------------------------- state
    @property
    def running(self):
        return self._timer_task is not None

    @property
    def sessions(self):
        return focus_sessions()

    def refresh(self):
        """Reload today's counter (also rolls over to a new day) and the week."""
        stats = load().get("pomodoro", {})
        today = date.today()
        self.sessions_text.value = f"Фокус-сессий сегодня: {stats.get(today.isoformat(), 0)}"
        self.history.controls.clear()
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            count = stats.get(day.isoformat(), 0)
            self.history.controls.append(ft.Container(
                ft.Column([ui.muted(WEEKDAYS[day.weekday()], 11),
                           ft.Text(str(count), size=14, weight=ft.FontWeight.W_700,
                                   color=ui.PRIMARY if count else ui.MUTED)],
                          spacing=0, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                width=38, padding=ft.Padding(0, 6, 0, 6), border_radius=10,
                bgcolor=ft.Colors.with_opacity(min(0.08 + 0.06 * count, 0.4), ui.PRIMARY) if count else None,
                border=ft.Border.all(1.5, ui.PRIMARY) if offset == 0 else ft.Border.all(1, ui.OUTLINE),
                tooltip=day.strftime("%d.%m.%Y"),
            ))
        self._sync_ui()
        update_if_mounted(self)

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
            self.hint.value = "Выбери режим или сбрось таймер"
        else:
            self.phase.value = title if self.running or self.seconds == self.total_seconds else "Пауза"
            self.hint.value = hint
        self.phase.color = color
        self.ring.color = color
        self.ring.bgcolor = ft.Colors.with_opacity(0.10, color)
        if self.frame.color != color:
            self.frame.set_color(color)
        self.frame.set_running(self.running)
        on_color = ft.Colors.ON_PRIMARY if color == ui.PRIMARY else ft.Colors.ON_SECONDARY
        self.start_btn.style.bgcolor = {ft.ControlState.DEFAULT: color,
                                        ft.ControlState.DISABLED: ft.Colors.with_opacity(0.12, ft.Colors.ON_SURFACE)}
        self.start_btn.style.color = {ft.ControlState.DEFAULT: on_color,
                                      ft.ControlState.DISABLED: ft.Colors.with_opacity(0.45, ft.Colors.ON_SURFACE)}
        paused_midway = 0 < self.seconds < self.total_seconds and not self.running
        self.start_btn.content = "Продолжить" if paused_midway else "Старт"
        self.start_btn.disabled = self.running or self.seconds <= 0
        self.pause_btn.disabled = not self.running
        self.reset_btn.disabled = False
        self._update_display()
        for key, (card, title_text, _) in self.mode_cards.items():
            active = key == self.mode
            mode_color = MODES[key][3]
            card.bgcolor = ft.Colors.with_opacity(0.14, mode_color) if active else ft.Colors.SURFACE_CONTAINER_LOW
            card.border = ft.Border.all(1.5 if active else 1, mode_color if active else ui.OUTLINE)
            title_text.color = mode_color if active else None

    def _update_display(self):
        remaining = max(0.0, self.seconds)
        m, s = divmod(math.ceil(remaining), 60)
        progress = max(0.0, min(1.0, remaining / (self.total_seconds or 1)))
        self.display.value = f"{m:02d}:{s:02d}"
        self.ring.value = progress
        self.percent.value = f"{round(progress * 100)}% осталось"

    # --------------------------------------------------------- actions
    async def start(self, e=None):
        if self.running or self.seconds <= 0:
            return
        self._deadline = time.monotonic() + self.seconds
        self._timer_task = asyncio.create_task(self._tick())
        self._sync_ui()
        update_if_mounted(self)

    async def start_focus(self):
        """Quick launch from the home screen."""
        if self.running and self.mode == "focus":
            return
        self.set_mode("focus")
        await self.start()

    async def pause(self, e=None):
        if not self.running:
            return
        self.seconds = max(0.0, self._deadline - time.monotonic())
        self._stop()
        if self.seconds == 0:
            self._finish()
            return
        self._sync_ui()
        update_if_mounted(self)

    async def reset(self, e=None):
        # An unfinished block is dropped: nothing is added to the statistics.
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
        if self.mode == "focus":
            record_focus_session()
        self.refresh()
        ui.pop(self.sessions_text, 1.12)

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
