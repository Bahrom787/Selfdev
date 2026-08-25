import flet as ft
from pages.ai_coach import AICoachPage
from storage import load, save
from pages.dashboard import DashboardPage
from pages.calendar_page import CalendarPage
from pages.schedule import SchedulePage
from pages.goals import GoalsPage
from pages.habits import HabitsPage
from pages.diary import DiaryPage
from pages.quotes import QuotesPage
from pages.burnout import BurnoutPage
from pages.alarms import AlarmsPage
from pages.install import InstallPage
# 🆕 Новые страницы
from pages.pomodoro import PomodoroPage
from pages.water import WaterPage
from pages.sleep import SleepPage
from pages.books import BooksPage
from pages.balance import BalancePage
from pages.mood_chart import MoodChartPage
from pages.achievments import AchievementsPage
from pages.breathing import BreathingPage

LIGHT_THEME = ft.Theme(
    color_scheme=ft.ColorScheme(
        primary=ft.Colors.TEAL_700, secondary=ft.Colors.AMBER_600,
        surface=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
    ), font_family="Inter",
)
DARK_THEME = ft.Theme(
    color_scheme=ft.ColorScheme(
        primary=ft.Colors.TEAL_300, secondary=ft.Colors.AMBER_300,
        surface=ft.Colors.with_opacity(0.06, ft.Colors.WHITE),
    ), font_family="Inter",
)

def main(page: ft.Page):
    page.title = "SelfDev — Путь к себе"
    page.window.width = 460
    page.window.height = 900
    page.padding = 0

    data = load()
    page.theme_mode = ft.ThemeMode.DARK if data["theme"] == "dark" else ft.ThemeMode.LIGHT
    page.theme = LIGHT_THEME
    page.dark_theme = DARK_THEME

    content = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO)

    def go(page_widget):
        content.controls.clear()
        content.controls.append(ft.Container(content=page_widget, padding=24, expand=True))
        page.update()

    def toggle_theme(e):
        data = load()
        new_mode = "light" if data["theme"] == "dark" else "dark"
        data["theme"] = new_mode
        save(data)
        page.theme_mode = ft.ThemeMode.DARK if new_mode == "dark" else ft.ThemeMode.LIGHT
        page.update()

    rail = ft.NavigationRail(
        selected_index=0,
        label_type=ft.NavigationRailLabelType.ALL,
        min_width=64, min_extended_width=220,
        leading=ft.Column([
            ft.Icon(ft.Icons.PSYCHOLOGY, size=32, color=ft.Colors.TEAL),
            ft.IconButton(ft.Icons.DARK_MODE, on_click=toggle_theme),
        ], spacing=8),
        destinations=[
            ft.NavigationRailDestination(icon=ft.Icons.HOME, label="Главная"),
            ft.NavigationRailDestination(icon=ft.Icons.TIMER, label="Pomodoro"),
            ft.NavigationRailDestination(icon=ft.Icons.SCHEDULE, label="Задачи"),
            ft.NavigationRailDestination(icon=ft.Icons.CALENDAR_MONTH, label="Календарь"),
            ft.NavigationRailDestination(icon=ft.Icons.FLAG, label="Цели"),
            ft.NavigationRailDestination(icon=ft.Icons.LOCAL_FIRE_DEPARTMENT, label="Привычки"),
            ft.NavigationRailDestination(icon=ft.Icons.WATER_DROP, label="Вода"),
            ft.NavigationRailDestination(icon=ft.Icons.BEDTIME, label="Сон"),
            ft.NavigationRailDestination(icon=ft.Icons.BOOK, label="Дневник"),
            ft.NavigationRailDestination(icon=ft.Icons.MENU_BOOK, label="Книги"),
            ft.NavigationRailDestination(icon=ft.Icons.PIE_CHART, label="Баланс"),
            ft.NavigationRailDestination(icon=ft.Icons.SHOW_CHART, label="Настроение"),
            ft.NavigationRailDestination(icon=ft.Icons.AIR, label="Дыхание"),
            ft.NavigationRailDestination(icon=ft.Icons.PSYCHOLOGY, label="Анти-выгорание"),
            ft.NavigationRailDestination(icon=ft.Icons.FORMAT_QUOTE, label="Цитаты"),
            ft.NavigationRailDestination(icon=ft.Icons.ALARM, label="Будильники"),
            ft.NavigationRailDestination(icon=ft.Icons.EMOJI_EVENTS, label="Достижения"),
            ft.NavigationRailDestination(icon=ft.Icons.QR_CODE_2, label="Установить"),
            ft.NavigationRailDestination(icon=ft.Icons.SMART_TOY, label="AI-коуч"),
        ],
        on_change=lambda e: go(get_page(e.control.selected_index)),
    )

    pages = [
        None, PomodoroPage(), SchedulePage(), CalendarPage(),
        GoalsPage(), HabitsPage(), WaterPage(), SleepPage(),
        DiaryPage(), BooksPage(), BalancePage(), MoodChartPage(),
        BreathingPage(), BurnoutPage(), QuotesPage(), AlarmsPage(),
        AchievementsPage(), InstallPage(), AICoachPage(),
    ]

    def get_page(index):
        return DashboardPage(go) if index == 0 else pages[index]

    go(get_page(0))
    page.add(ft.Row([rail, ft.VerticalDivider(width=1), content], expand=True))

ft.run(main, assets_dir="assets")
