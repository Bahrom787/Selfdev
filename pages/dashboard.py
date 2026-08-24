import flet as ft
from storage import load
from datetime import datetime

class DashboardPage(ft.Column):
    def __init__(self, go):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        data = load()
        today = datetime.now().date().isoformat()

        # Подсчёт метрик
        today_tasks = len([t for t in data["schedule"] if t["date"] == today])
        streaks = sum(1 for h in data["habits"] if h["streak"] > 0)
        water_today = next((w["glasses"] for w in data["water"] if w["date"] == today), 0)
        sleep_last = data["sleep"][0]["hours"] if data["sleep"] else 0
        diary_count = len(data["diary"])
        books_reading = len([b for b in data["books"] if b.get("status") == "📖 Читаю"])
        achievements = len(data["achievements"])

        hour = datetime.now().hour
        greeting = "Доброе утро ☀️" if hour < 12 else "Добрый день " if hour < 18 else "Добрый вечер 🌙"

        def stat(icon, value, label, color):
            return ft.Container(
                content=ft.Column([
                    ft.Icon(icon, size=24, color=color),
                    ft.Text(str(value), size=20, weight=ft.FontWeight.BOLD),
                    ft.Text(label, size=11, color=ft.Colors.GREY, text_align=ft.TextAlign.CENTER),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                padding=12, border_radius=14, expand=True,
                bgcolor=ft.Colors.with_opacity(0.08, color),
            )

        self.controls = [
            ft.Text(greeting, size=28, weight=ft.FontWeight.BOLD),
            ft.Text(datetime.now().strftime("%A, %d %B").capitalize(), size=14, color=ft.Colors.GREY),
            ft.Row([
                stat(ft.Icons.TASK_ALT, today_tasks, "задач", ft.Colors.TEAL),
                stat(ft.Icons.LOCAL_FIRE_DEPARTMENT, streaks, "серий", ft.Colors.AMBER),
                stat(ft.Icons.WATER_DROP, water_today, "стаканов", ft.Colors.BLUE),
            ], spacing=8),
            ft.Row([
                stat(ft.Icons.BEDTIME, sleep_last, "часов сна", ft.Colors.PURPLE),
                stat(ft.Icons.BOOK, diary_count, "записей", ft.Colors.PINK),
                stat(ft.Icons.MENU_BOOK, books_reading, "книг", ft.Colors.ORANGE),
            ], spacing=8),
            ft.Container(
                content=ft.Row([
                    ft.Icon(ft.Icons.EMOJI_EVENTS, size=32, color=ft.Colors.AMBER),
                    ft.Column([
                        ft.Text(f"{achievements} достижений", size=16, weight=ft.FontWeight.BOLD),
                        ft.Text("Продолжай в том же духе!", size=12, color=ft.Colors.GREY),
                    ], spacing=2),
                ], spacing=12),
                padding=16, border_radius=16,
                gradient=ft.LinearGradient(
                    begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
                    colors=[ft.Colors.with_opacity(0.2, ft.Colors.AMBER),
                            ft.Colors.with_opacity(0.1, ft.Colors.TEAL)],
                ),
            ),
            ft.Container(
                content=ft.Column([
                    ft.Text("💬 Цитата дня", weight=ft.FontWeight.BOLD),
                    ft.Text("«Путь в тысячу ли начинается с первого шага.»", size=18, italic=True),
                    ft.Text("— Лао-цзы", size=13, color=ft.Colors.GREY),
                ], spacing=6),
                padding=20, border_radius=20,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ),
        ]