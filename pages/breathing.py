import flet as ft
import threading, time

class BreathingPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        self.circle = ft.Container(width=180, height=180, border_radius=90,
                                   bgcolor=ft.Colors.with_opacity(0.3, ft.Colors.TEAL),
                                   animate_opacity=500, animate_scale=ft.Animation(4000))
        self.label = ft.Text("Нажми Старт", size=22, weight=ft.FontWeight.BOLD)
        self.phase = ft.Text("", size=16, color=ft.Colors.GREY)
        self.running = False

        self.controls = [
            ft.Text("Дыхание 🌬", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("Техника 4-7-8: успокаивает за 90 секунд", size=14, color=ft.Colors.GREY),
            ft.Stack([
                self.circle,
                ft.Container(content=ft.Column([self.label, self.phase],
                                               horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                             alignment=ft.Alignment(0, 0), width=180, height=180),
            ], width=180, height=180),
            ft.Row([
                ft.ElevatedButton("▶ Старт", on_click=self.start),
                ft.OutlinedButton("⏹ Стоп", on_click=self.stop),
            ]),
            ft.Container(
                content=ft.Column([
                    ft.Text("📖 Как делать:", weight=ft.FontWeight.BOLD),
                    ft.Text("• Вдох 4 секунды", size=13),
                    ft.Text("• Задержка 7 секунд", size=13),
                    ft.Text("• Выдох 8 секунд", size=13),
                    ft.Text("Повтори 4 цикла", size=13, color=ft.Colors.GREY),
                ], spacing=4),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ),
        ]

    def start(self, e):
        if self.running: return
        self.running = True
        threading.Thread(target=self._cycle, daemon=True).start()

    def stop(self, e):
        self.running = False
        self.phase.value = ""
        self.circle.scale = 1.0
        self.update()

    def _cycle(self):
        while self.running:
            # Вдох
            self.phase.value = "Вдох..."
            self.circle.scale = 1.3
            self.update(); time.sleep(4)
            if not self.running: break
            # Задержка
            self.phase.value = "Задержка..."
            self.update(); time.sleep(7)
            if not self.running: break
            # Выдох
            self.phase.value = "Выдох..."
            self.circle.scale = 1.0
            self.update(); time.sleep(8)