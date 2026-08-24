import flet as ft
import threading, time

class PomodoroPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        self.seconds = 25 * 60
        self.running = False
        self.mode = "focus"  # focus / break
        self.sessions = 0

        self.display = ft.Text("25:00", size=72, weight=ft.FontWeight.BOLD)
        self.status = ft.Text("🍅 Фокус", size=18, color=ft.Colors.GREY)
        self.ring = ft.ProgressRing(width=220, height=220, stroke_width=12, value=1.0)

        self.controls = [
            ft.Text("Pomodoro 🍅", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("25 минут работы → 5 минут отдыха", size=14, color=ft.Colors.GREY),
            ft.Stack([
                self.ring,
                ft.Container(
                    content=ft.Column([self.display, self.status],
                                      horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4),
                    alignment=ft.Alignment(0, 0), width=220, height=220,
                ),
            ], width=220, height=220),
            ft.Row([
                ft.ElevatedButton("▶ Старт", on_click=self.start, width=110),
                ft.OutlinedButton("⏸ Пауза", on_click=self.pause, width=110),
                ft.OutlinedButton("↻ Сброс", on_click=self.reset, width=110),
            ], spacing=8),
            ft.Row([
                ft.TextButton("🍅 25 мин", on_click=lambda e: self.set_mode(25)),
                ft.TextButton("☕ 5 мин", on_click=lambda e: self.set_mode(5)),
                ft.TextButton("🌴 15 мин", on_click=lambda e: self.set_mode(15)),
            ]),
            ft.Text(f"Завершено сессий: 0", size=14, color=ft.Colors.GREY),
        ]

    def set_mode(self, m):
        self.seconds = m * 60
        self.mode = "focus" if m == 25 else "break"
        self.status.value = "🍅 Фокус" if self.mode == "focus" else "☕ Отдых"
        self._update_display()
        if getattr(self, "_page", None):
            self.update()

    def _update_display(self):
        m, s = divmod(self.seconds, 60)
        self.display.value = f"{m:02d}:{s:02d}"
        total = 25 * 60 if self.mode == "focus" else 5 * 60
        self.ring.value = self.seconds / total

    def start(self, e):
        if self.running: return
        self.running = True
        threading.Thread(target=self._tick, daemon=True).start()

    def pause(self, e):
        self.running = False

    def reset(self, e):
        self.running = False
        self.seconds = 25 * 60
        self._update_display()
        if getattr(self, "_page", None):
            self.update()

    def _tick(self):
        while self.running and self.seconds > 0:
            time.sleep(1)
            if not self.running: break
            self.seconds -= 1
            self._update_display()
            self.update()
        if self.seconds == 0:
            self.running = False
            self.sessions += 1
            self.status.value = "✅ Готово! Переключи режим"
            self.update()