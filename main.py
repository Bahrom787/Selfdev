import flet as ft

import storage
import web_store
import ui
from pages.achievments import AchievementsPage
from pages.alarms import AlarmsPage
from pages.balance import BalancePage
from pages.breathing import BreathingPage
from pages.burnout import BurnoutPage
from pages.calendar_page import CalendarPage
from pages.dashboard import DashboardPage
from pages.diary import DiaryPage
from pages.goals import GoalsPage
from pages.habits import HabitsPage
from pages.install import InstallPage
from pages.library import LibraryPage
from pages.mood_chart import MoodChartPage
from pages.pomodoro import PomodoroPage
from pages.quotes import QuotesPage
from pages.schedule import SchedulePage
from pages.settings import SettingsPage
from pages.sleep import SleepPage
from pages.water import WaterPage
from storage import load, save

LIGHT_THEME = ui.theme(ui.LIGHT_SCHEME)
DARK_THEME = ui.theme(ui.DARK_SCHEME)

# (title, icon). The number of a section is its place in this list; MENU is the order on screen.
# The bottom bar on phones shows Home, Library, Tasks, Diary.
SECTIONS = [
    ("Главная", ft.Icons.SPACE_DASHBOARD_OUTLINED),
    ("Pomodoro", ft.Icons.TIMER_OUTLINED),
    ("Задачи", ft.Icons.CHECKLIST),
    ("Календарь", ft.Icons.CALENDAR_MONTH_OUTLINED),
    ("Цели", ft.Icons.FLAG_OUTLINED),
    ("Привычки", ft.Icons.REPEAT),
    ("Вода", ft.Icons.WATER_DROP_OUTLINED),
    ("Сон", ft.Icons.BEDTIME_OUTLINED),
    ("Дневник", ft.Icons.EDIT_NOTE),
    ("Библиотека", ft.Icons.MENU_BOOK_OUTLINED),
    ("Баланс", ft.Icons.DONUT_LARGE),
    ("Настроение", ft.Icons.MOOD),
    ("Дыхание", ft.Icons.AIR),
    ("Анти-выгорание", ft.Icons.SPA_OUTLINED),
    ("Цитаты", ft.Icons.FORMAT_QUOTE),
    ("Будильники", ft.Icons.ALARM),
    ("Достижения", ft.Icons.EMOJI_EVENTS_OUTLINED),
    ("Настройки", ft.Icons.SETTINGS_OUTLINED),
    ("Установить", ft.Icons.DOWNLOAD_OUTLINED),
]
LIBRARY = 9
MENU = (0, LIBRARY, *(i for i in range(1, len(SECTIONS)) if i != LIBRARY))
QUICK_SECTIONS = (0, LIBRARY, 2, 8)
# These trackers repeat what LIFEOS and 2027go do. They keep working and keep every record, but get no new features:
# tasks, calendar, goals, habits, sleep, diary, mood.
FROZEN = frozenset((2, 3, 4, 5, 7, 8, 11))
POMODORO, CALENDAR, SLEEP, MOOD, QUOTES, ALARMS, ACHIEVEMENTS, SETTINGS = 1, 3, 7, 11, 14, 15, 16, 17


def main(page: ft.Page):
    page.title = "SelfDev"
    mobile = page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)
    if not mobile and not page.web:
        page.window.width = 1180
        page.window.height = 820
        page.window.min_width = 320
        page.window.min_height = 520
    page.padding = 0
    page.spacing = 0

    data = load()
    ui.set_motion(not data.get("reduce_motion", False))
    page.theme_mode = ft.ThemeMode.DARK if data["theme"] == "dark" else ft.ThemeMode.LIGHT
    page.theme = LIGHT_THEME
    page.dark_theme = DARK_THEME
    page.bgcolor = ft.Colors.SURFACE

    def show_alarm(alarm):
        page.show_dialog(ft.SnackBar(ft.Text(f"Будильник · {alarm['label']}"), behavior=ft.SnackBarBehavior.FLOATING))

    def show_reading_reminder(text):
        page.show_dialog(ft.SnackBar(ft.Text(text), behavior=ft.SnackBarBehavior.FLOATING,
                                     action="Читать", on_action=lambda e: go_index(LIBRARY)))

    immersive = {"on": False}

    def set_immersive(on):
        """The reader takes the whole window: no side menu, header or bottom bar."""
        immersive["on"] = on
        adapt_layout()
        page.update()

    nav_items = [title for title, _ in SECTIONS]
    alarms = AlarmsPage(show_alarm, use_desktop_notifications=not mobile and not page.web)
    library = LibraryPage(on_immersive=set_immersive, on_reminder=show_reading_reminder,
                          use_desktop_notifications=not mobile and not page.web)
    pomodoro = PomodoroPage()
    settings = SettingsPage(on_motion_change=lambda reduce: refresh_motion(), on_restored=lambda d: restored(d))
    pages = [
        None, pomodoro, SchedulePage(), CalendarPage(),
        GoalsPage(), HabitsPage(), WaterPage(), SleepPage(),
        DiaryPage(), library, BalancePage(), MoodChartPage(),
        BreathingPage(), BurnoutPage(), QuotesPage(), alarms,
        AchievementsPage(), settings, InstallPage(),
    ]
    selected_index = 0
    content = ft.Container(left=0, top=0, right=0, bottom=0)
    frozen_note = ft.Container(
        ft.Row([
            ft.Icon(ft.Icons.INFO_OUTLINE, size=18, color=ui.MUTED),
            ui.muted("Раздел работает как прежде, но больше не развивается. Записи остаются здесь, "
                     "их можно передать в LIFEOS и 2027go.", 13, expand=True),
            ui.quiet_button("Передать", lambda e: go_index(SETTINGS)),
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding(14, 6, 14, 6),
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        border=ft.Border(bottom=ft.BorderSide(1, ui.OUTLINE)),
        visible=False,
    )
    pattern = ui.GridPattern()
    pattern_layer = ft.Container(pattern, expand=True, left=0, top=0, right=0, bottom=0,
                                 ignore_interactions=True)

    # ------------------------------------------------------------ theme
    def set_theme(dark):
        stored = load()
        stored["theme"] = "dark" if dark else "light"
        save(stored)
        page.theme_mode = ft.ThemeMode.DARK if dark else ft.ThemeMode.LIGHT
        for toggle in toggles:
            toggle.set_dark(dark)
        page.update()

    def toggle_theme(e=None):
        set_theme(page.theme_mode != ft.ThemeMode.DARK)

    dark_now = data["theme"] == "dark"
    toggles = [ui.ThemeToggle(dark_now, lambda e: toggle_theme()) for _ in range(2)]

    # ------------------------------------------------------- side menu
    nav_buttons = []

    def nav_button(index):
        title, icon = SECTIONS[index]
        icon_control = ft.Icon(icon, size=20, color=ui.MUTED)
        label = ft.Text(title, size=14, weight=ft.FontWeight.W_600, color=ui.MUTED)
        button = ft.Container(
            ft.Row([icon_control, label], spacing=12),
            padding=ft.Padding(12, 9, 12, 9),
            border_radius=12,
            ink=True,
            on_click=lambda e: go_index(index),
            animate=ft.Animation(160, ft.AnimationCurve.EASE_OUT),
            tooltip=title,
        )
        button.data = (icon_control, label)
        nav_buttons.append(button)
        return button

    sidebar = ft.Container(
        width=232,
        padding=ft.Padding(14, 18, 14, 12),
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        border=ft.Border(right=ft.BorderSide(1, ui.OUTLINE)),
        content=ft.Column(
            [
                ft.Row([
                    ft.Container(ft.Icon(ft.Icons.BOLT_ROUNDED, color=ft.Colors.ON_PRIMARY, size=20),
                                 width=34, height=34, border_radius=10, alignment=ft.Alignment.CENTER,
                                 gradient=ft.LinearGradient(colors=[ui.PRIMARY, ft.Colors.TEAL_400],
                                                            begin=ft.Alignment.TOP_LEFT,
                                                            end=ft.Alignment.BOTTOM_RIGHT)),
                    ft.Column([ft.Text("SelfDev", size=19, weight=ft.FontWeight.W_800),
                               ui.muted("Личный трекер", 12)], spacing=0),
                ], spacing=10),
                ft.Row([ui.muted("Тема", 13, expand=True), toggles[0]],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Divider(height=8, color=ui.OUTLINE),
                ft.Column([nav_button(i) for i in MENU], spacing=2,
                          scroll=ft.ScrollMode.AUTO, expand=True),
            ],
            expand=True,
            spacing=12,
        ),
    )

    # ----------------------------------------------------- phone layout
    async def open_menu(e=None):
        await page.show_drawer()

    async def choose_section(e):
        index = MENU[e.control.selected_index]
        await page.close_drawer()
        go_index(index)

    async def choose_tab(e):
        index = e.control.selected_index
        if index == len(QUICK_SECTIONS):
            e.control.selected_index = (
                QUICK_SECTIONS.index(selected_index) if selected_index in QUICK_SECTIONS else len(QUICK_SECTIONS)
            )
            page.update()
            await open_menu(e)
        else:
            go_index(QUICK_SECTIONS[index])

    drawer = ft.NavigationDrawer(
        controls=[
            ft.NavigationDrawerDestination(label=SECTIONS[i][0], icon=SECTIONS[i][1]) for i in MENU
        ],
        on_change=choose_section,
        indicator_color=ft.Colors.with_opacity(0.16, ui.PRIMARY),
    )
    page.drawer = drawer
    mobile_title = ft.Text(expand=True, size=18, weight=ft.FontWeight.W_700)
    mobile_header = ft.Container(
        ft.Row([
            ft.IconButton(ft.Icons.MENU, tooltip="Все разделы", on_click=open_menu),
            mobile_title,
            toggles[1],
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding(4, 4, 12, 4),
        border=ft.Border(bottom=ft.BorderSide(1, ui.OUTLINE)),
    )
    bottom_nav = ft.NavigationBar(
        destinations=[
            ft.NavigationBarDestination(icon=SECTIONS[index][1], label=SECTIONS[index][0])
            for index in QUICK_SECTIONS
        ] + [ft.NavigationBarDestination(icon=ft.Icons.APPS, label="Ещё")],
        on_change=choose_tab,
        indicator_color=ft.Colors.with_opacity(0.18, ui.PRIMARY),
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        height=68,
    )

    # ------------------------------------------------------- navigation
    def get_page(index):
        if index == 0:
            return DashboardPage(go_index, start_focus=start_focus)
        return pages[index]

    def go_index(index):
        nonlocal selected_index
        previous = pages[selected_index]
        if previous is not None and hasattr(previous, "on_leave") and index != selected_index:
            previous.on_leave()
        selected_index = index
        for i, button in zip(MENU, nav_buttons):
            active = i == selected_index
            icon_control, label = button.data
            button.bgcolor = ft.Colors.with_opacity(0.14, ui.PRIMARY) if active else None
            icon_control.color = ui.PRIMARY if active else ui.MUTED
            label.color = ui.PRIMARY if active else ui.MUTED
        drawer.selected_index = MENU.index(selected_index)
        mobile_title.value = nav_items[selected_index]
        bottom_nav.selected_index = (
            QUICK_SECTIONS.index(index) if index in QUICK_SECTIONS else len(QUICK_SECTIONS)
        )
        if index == CALENDAR:
            calendar = pages[index]
            calendar.show_date(calendar.info.value)
        elif index in (POMODORO, SLEEP, MOOD, ALARMS, ACHIEVEMENTS, LIBRARY):
            pages[index].refresh()
        elif index == SETTINGS:
            settings.refresh_transfer()
        if index == LIBRARY:
            library.on_enter()
        pattern_layer.visible = index == 0
        frozen_note.visible = index in FROZEN
        widget = get_page(index)
        content.content = widget
        page.update()
        if isinstance(widget, DashboardPage) and not DashboardPage.revealed:
            page.run_task(widget.intro)

    def start_focus():
        go_index(POMODORO)
        page.run_task(pomodoro.start_focus)

    def refresh_motion():
        for p in pages:
            if hasattr(p, "marquee"):
                p.marquee.static = p.marquee.static or not ui.motion()
                p.marquee.playing = ui.motion()
                p.marquee.mode_switch.value = p.marquee.static
                p.marquee._sync()
        page.update()

    def restored(_data):
        for p in pages:
            if hasattr(p, "refresh") and p is not settings:
                try:
                    p.refresh()
                except Exception:
                    pass
        stored = load()
        dark = stored.get("theme") == "dark"
        ui.set_motion(not stored.get("reduce_motion", False))
        settings.motion_switch.value = not ui.motion()
        page.theme_mode = ft.ThemeMode.DARK if dark else ft.ThemeMode.LIGHT
        for toggle in toggles:
            toggle.set_dark(dark)
        page.update()

    def adapt_layout(e=None):
        compact = mobile or (page.width or 1180) < 760
        reader = immersive["on"]
        sidebar.visible = not compact and not reader
        mobile_header.visible = compact and not reader
        bottom_nav.visible = compact and not reader
        content.padding = 0 if reader else ft.Padding.symmetric(horizontal=14 if compact else 28,
                                                               vertical=12 if compact else 24)
        if e is not None:
            page.update()

    async def apply_platform_motion():
        """Respect the system's reduced-motion setting where Flet reports it."""
        try:
            features = await ft.SemanticsService().get_accessibility_features()
        except Exception:
            return
        if features.disable_animations or features.reduce_motion:
            ui.set_motion(False)
            settings.motion_switch.value = True
            refresh_motion()

    def show_load_problem():
        problem = storage.LAST_PROBLEM
        if not problem:
            return
        settings.show_problem(problem)
        details = problem["message"]
        if problem.get("corrupt_copy"):
            details += f"\n\nИсходный файл сохранён рядом с данными: {problem['corrupt_copy']}"

        def close(e):
            dialog.open = False
            page.update()

        def open_settings(e):
            close(e)
            go_index(SETTINGS)

        dialog = ft.AlertDialog(
            icon=ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=ft.Colors.ERROR),
            title=ft.Text("Данные не прочитались"),
            content=ft.Text(details),
            actions=[ui.quiet_button("Понятно", close),
                     ui.primary_button("Восстановить из копии", open_settings, ft.Icons.RESTORE)],
        )
        page.show_dialog(dialog)

    page.on_resize = adapt_layout
    adapt_layout()
    page.add(ft.SafeArea(
        ft.Column([
            mobile_header,
            ft.Row([
                sidebar,
                ft.Column([frozen_note, ft.Stack([pattern_layer, content], expand=True)], expand=True, spacing=0),
            ], expand=True, spacing=0),
            bottom_nav,
        ], spacing=0, expand=True),
        expand=True,
    ))
    go_index(0)
    show_load_problem()
    alarm_task = page.run_task(alarms.watch)
    reminder_task = page.run_task(library.watch_reminder)
    page.run_task(apply_platform_motion)

    def closing(e):
        alarm_task.cancel()
        reminder_task.cancel()

    page.on_close = closing


async def web_main(page: ft.Page):
    """Browser build: bring back the data saved in this browser, then start."""
    prefs = page.shared_preferences
    await web_store.restore_files(prefs)
    web_store.attach(page, prefs)
    main(page)


if __name__ == "__main__":
    ft.run(web_main if web_store.IS_BROWSER else main, assets_dir="assets")
