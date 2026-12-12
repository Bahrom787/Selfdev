import flet as ft

from pages.achievments import AchievementsPage
from pages.alarms import AlarmsPage
from pages.balance import BalancePage
from pages.books import BooksPage
from pages.breathing import BreathingPage
from pages.burnout import BurnoutPage
from pages.calendar_page import CalendarPage
from pages.dashboard import DashboardPage
from pages.diary import DiaryPage
from pages.goals import GoalsPage
from pages.habits import HabitsPage
from pages.install import InstallPage
from pages.mood_chart import MoodChartPage
from pages.pomodoro import PomodoroPage
from pages.quotes import QuotesPage
from pages.schedule import SchedulePage
from pages.sleep import SleepPage
from pages.water import WaterPage
from storage import load, save


LIGHT_THEME = ft.Theme(
    color_scheme=ft.ColorScheme(
        primary=ft.Colors.TEAL_700,
        secondary=ft.Colors.AMBER_600,
        surface=ft.Colors.GREY_50,
    ),
    font_family="Inter",
)
DARK_THEME = ft.Theme(
    color_scheme=ft.ColorScheme(
        primary=ft.Colors.TEAL_300,
        secondary=ft.Colors.AMBER_300,
        surface="#172023",
    ),
    font_family="Inter",
)


def main(page: ft.Page):
    page.title = "SelfDev"
    mobile = page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)
    if not mobile and not page.web:
        page.window.width = 1180
        page.window.height = 820
        page.window.min_width = 360
        page.window.min_height = 520
    page.padding = 0
    page.spacing = 0

    data = load()
    page.theme_mode = ft.ThemeMode.DARK if data["theme"] == "dark" else ft.ThemeMode.LIGHT
    page.theme = LIGHT_THEME
    page.dark_theme = DARK_THEME

    def show_alarm(alarm):
        page.show_dialog(ft.SnackBar(ft.Text(f"Будильник · {alarm['label']}")))

    alarms = AlarmsPage(show_alarm, use_desktop_notifications=not mobile and not page.web)
    content = ft.Container(expand=True)
    selected_index = 0
    nav_buttons = []
    nav_items = [
        "Главная", "Pomodoro", "Задачи", "Календарь", "Цели", "Привычки",
        "Вода", "Сон", "Дневник", "Книги", "Баланс", "Настроение",
        "Дыхание", "Анти-выгорание", "Цитаты", "Будильники",
        "Достижения", "Установить",
    ]

    pages = [
        None, PomodoroPage(), SchedulePage(), CalendarPage(),
        GoalsPage(), HabitsPage(), WaterPage(), SleepPage(),
        DiaryPage(), BooksPage(), BalancePage(), MoodChartPage(),
        BreathingPage(), BurnoutPage(), QuotesPage(), alarms,
        AchievementsPage(), InstallPage(),
    ]

    def go(page_widget):
        content.content = page_widget
        page.update()

    def toggle_theme(e):
        data = load()
        data["theme"] = "light" if data["theme"] == "dark" else "dark"
        save(data)
        page.theme_mode = ft.ThemeMode.DARK if data["theme"] == "dark" else ft.ThemeMode.LIGHT
        page.update()

    def nav_button(label, index):
        text = ft.Text(label, size=14, weight=ft.FontWeight.W_600)
        button = ft.Container(
            content=text,
            padding=ft.Padding(10, 8, 10, 8),
            border_radius=8,
            ink=True,
            on_click=lambda e: go_index(index),
        )
        nav_buttons.append(button)
        return button

    nav_list = ft.Column(
        [nav_button(label, i) for i, label in enumerate(nav_items)],
        spacing=5,
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )

    sidebar = ft.Container(
        width=170,
        padding=ft.Padding(12, 14, 12, 12),
        bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.BLACK),
        border=ft.Border(
            left=ft.BorderSide(0, ft.Colors.TRANSPARENT),
            right=ft.BorderSide(1, ft.Colors.GREY_400),
            top=ft.BorderSide(0, ft.Colors.TRANSPARENT),
            bottom=ft.BorderSide(0, ft.Colors.TRANSPARENT),
        ),
        content=ft.Column(
            [
                ft.Text("SelfDev", size=22, weight=ft.FontWeight.BOLD),
                ft.Text("Личный трекер", size=12),
                ft.Container(height=8),
                ft.TextButton("Сменить тему", on_click=toggle_theme, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8))),
                ft.Divider(height=12),
                nav_list,
            ],
            expand=True,
            spacing=6,
        ),
    )

    def get_page(index):
        return DashboardPage(go_index) if index == 0 else pages[index]

    def go_index(index):
        nonlocal selected_index
        selected_index = index
        for i, button in enumerate(nav_buttons):
            active = i == selected_index
            button.bgcolor = ft.Colors.with_opacity(0.14, ft.Colors.TEAL) if active else None
        drawer.selected_index = selected_index
        mobile_title.value = nav_items[selected_index]
        bottom_nav.selected_index = (
            quick_sections.index(index) if index in quick_sections else len(quick_sections)
        )
        if index == 3:
            calendar = pages[index]
            calendar.show_date(calendar.info.value)
        elif index in (7, 11, 15, 16):
            pages[index].refresh()
        go(get_page(index))

    quick_sections = (0, 2, 5, 8)

    async def open_menu(e):
        await page.show_drawer()

    async def choose_section(e):
        index = e.control.selected_index
        await page.close_drawer()
        go_index(index)

    async def choose_tab(e):
        index = e.control.selected_index
        if index == len(quick_sections):
            e.control.selected_index = (
                quick_sections.index(selected_index)
                if selected_index in quick_sections else len(quick_sections)
            )
            page.update()
            await open_menu(e)
        else:
            go_index(quick_sections[index])

    drawer = ft.NavigationDrawer(
        controls=[
            ft.NavigationDrawerDestination(label=label, icon=ft.Icons.CHEVRON_RIGHT)
            for label in nav_items
        ],
        on_change=choose_section,
    )
    page.drawer = drawer
    mobile_title = ft.Text(expand=True, size=18, weight=ft.FontWeight.BOLD)
    mobile_header = ft.Row([
        ft.IconButton(ft.Icons.MENU, tooltip="Все разделы", on_click=open_menu),
        mobile_title,
        ft.IconButton(ft.Icons.CONTRAST, tooltip="Сменить тему", on_click=toggle_theme),
    ])
    bottom_nav = ft.NavigationBar(
        destinations=[
            ft.NavigationBarDestination(icon=icon, label=nav_items[index])
            for index, icon in zip(
                quick_sections, (ft.Icons.HOME, ft.Icons.CHECKLIST, ft.Icons.REPEAT, ft.Icons.BOOK)
            )
        ] + [ft.NavigationBarDestination(icon=ft.Icons.APPS, label="Ещё")],
        on_change=choose_tab,
    )

    def adapt_layout(e=None):
        compact = mobile or (page.width or 1180) < 760
        sidebar.visible = not compact
        mobile_header.visible = compact
        bottom_nav.visible = compact
        content.padding = ft.Padding.symmetric(
            horizontal=12 if compact else 24, vertical=8 if compact else 20
        )
        if e is not None:
            page.update()

    page.on_resize = adapt_layout
    adapt_layout()
    page.add(ft.SafeArea(
        ft.Column([
            mobile_header,
            ft.Row([sidebar, content], expand=True, spacing=0),
            bottom_nav,
        ], spacing=0, expand=True),
        expand=True,
    ))
    go_index(0)
    alarm_task = page.run_task(alarms.watch)
    page.on_close = lambda e: alarm_task.cancel()


if __name__ == "__main__":
    ft.run(main, assets_dir="assets")
