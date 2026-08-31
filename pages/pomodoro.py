import flet as ft
import threading, time
from ui import update_if_mounted

class PomodoroPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        self.seconds = 25 * 60
        self.total_seconds = self.seconds
        self.running = False
        self.mode = "focus"  # focus / break
        self.sessions = 0

        self.display = ft.Text("25:00", size=72, weight=ft.FontWeight.BOLD)
        self.status_icon = ft.Icon(ft.Icons.TIMER, size=18, color=ft.Colors.TEAL)
        self.status = ft.Text("Фокус", size=18, color=ft.Colors.GREY)
        self.ring = ft.ProgressRing(width=220, height=220, stroke_width=12, value=1.0)
        self.sessions_text = ft.Text("Завершено сессий: 0", size=14, color=ft.Colors.GREY)

        self.controls = [
            ft.Row([
                ft.Text("Pomodoro", size=28, weight=ft.FontWeight.BOLD),
                ft.Icon(ft.Icons.TIMER, size=30, color=ft.Colors.TEAL),
            ], alignment=ft.MainAxisAlignment.CENTER, spacing=8),
            ft.Text("25 минут работы → 5 минут отдыха", size=14, color=ft.Colors.GREY),
            ft.Container(
                content=ft.Column([
                    ft.Text("Напоминание таймера", weight=ft.FontWeight.W_600),
                    ft.Text("Сигнал связан с текущим циклом работы, а не с отдельной секцией меню.", size=12, color=ft.Colors.GREY),
                    ft.Row([
                        ft.TextField(label="Время сигнала", hint_text="HH:MM", width=150),
                        ft.ElevatedButton("Применить", height=48),
                    ], wrap=True, spacing=10),
                ], spacing=8),
                padding=18, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.BLACK),
            ),
            ft.Stack([
                self.ring,
                ft.Container(
                    content=ft.Column([
                        self.display,
                        ft.Row([self.status_icon, self.status], alignment=ft.MainAxisAlignment.CENTER, spacing=6),
                    ],
                                      horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4),
                    alignment=ft.Alignment(0, 0), width=220, height=220,
                ),
            ], width=220, height=220),
            ft.Row([
                ft.ElevatedButton("Старт", icon=ft.Icons.PLAY_ARROW, on_click=self.start, width=120),
                ft.OutlinedButton("Пауза", icon=ft.Icons.PAUSE, on_click=self.pause, width=120),
                ft.OutlinedButton("Сброс", icon=ft.Icons.RESTART_ALT, on_click=self.reset, width=120),
            ], alignment=ft.MainAxisAlignment.CENTER, spacing=8),
            ft.Row([
                ft.TextButton("25 мин", icon=ft.Icons.TIMER, on_click=lambda e: self.set_mode(25)),
                ft.TextButton("5 мин", icon=ft.Icons.COFFEE, on_click=lambda e: self.set_mode(5)),
                ft.TextButton("15 мин", icon=ft.Icons.PARK, on_click=lambda e: self.set_mode(15)),
            ], alignment=ft.MainAxisAlignment.CENTER),
            self.sessions_text,
        ]

    def set_mode(self, m):
        self.seconds = m * 60
        self.total_seconds = self.seconds
        self.mode = "focus" if m == 25 else "break"
        self.status.value = "Фокус" if self.mode == "focus" else "Отдых"
        self.status_icon.name = ft.Icons.TIMER if m == 25 else ft.Icons.COFFEE if m == 5 else ft.Icons.PARK
        self._update_display()
        update_if_mounted(self)

    def _update_display(self):
        m, s = divmod(self.seconds, 60)
        self.display.value = f"{m:02d}:{s:02d}"
        self.ring.value = self.seconds / self.total_seconds

    def start(self, e):
        if self.running: return
        self.running = True
        threading.Thread(target=self._tick, daemon=True).start()

    def pause(self, e):
        self.running = False

    def reset(self, e):
        self.running = False
        self.seconds = self.total_seconds
        self._update_display()
        update_if_mounted(self)

    def _tick(self):
        while self.running and self.seconds > 0:
            time.sleep(1)
            if not self.running: break
            self.seconds -= 1
            self._update_display()
            update_if_mounted(self)
        if self.seconds == 0:
            self.running = False
            self.sessions += 1
            self.sessions_text.value = f"Завершено сессий: {self.sessions}"
            self.status.value = "Готово! Переключи режим"
            self.status_icon.name = ft.Icons.CHECK_CIRCLE
            update_if_mounted(self)
