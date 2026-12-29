from datetime import datetime

import flet as ft

import ui
from library import reading
from pages.schedule import TaskForm, task_row
from storage import format_hours, load, save, today_key
from ui import update_if_mounted

MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря")
WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")


def greeting_for(hour):
    return "Доброе утро" if 5 <= hour < 12 else "Добрый день" if hour < 18 else "Добрый вечер"


class DashboardPage(ft.Column):
    """Bento home: today's tasks and the Pomodoro launch are the two big cards."""

    revealed = False  # the entrance animation plays once per app start

    def __init__(self, go, start_focus=None):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=ui.GAP)
        self.go = go
        self.start_focus = start_focus
        self._animate_in = ui.motion() and not DashboardPage.revealed
        if not ui.motion():
            DashboardPage.revealed = True
        self.build()

    # ---------------------------------------------------------- layout
    def build(self, flash=None):
        data = load()
        today = today_key()
        now = datetime.now()

        self.greeting = ui.WordPullUp(greeting_for(now.hour), size=32, animate_in=self._animate_in)
        date_line = ui.muted(f"{WEEKDAYS[now.weekday()].capitalize()}, {now.day} {MONTHS[now.month - 1]}", 15)
        hero = ft.Column([self.greeting, date_line], spacing=4)

        self.tasks_card = self._tasks_card(data, today, flash)
        self.focus_card = self._focus_card(data, today)
        tiles = self._tiles(data, today)
        library_card = self._library_card(data)
        self.cards = [self.tasks_card, self.focus_card, *tiles, library_card]
        if self._animate_in:
            ui.prepare_reveal(self.cards)

        self.controls = [
            hero,
            ft.ResponsiveRow([self.tasks_card, self.focus_card], spacing=ui.GAP, run_spacing=ui.GAP),
            ft.ResponsiveRow([library_card], spacing=ui.GAP, run_spacing=ui.GAP),
            ft.ResponsiveRow(tiles, spacing=ui.GAP, run_spacing=ui.GAP),
            ft.Container(height=8),
        ]

    async def intro(self):
        """Word Pull Up for the greeting, Blur Fade for the cards (first open only)."""
        if not self._animate_in:
            return
        DashboardPage.revealed = True
        self._animate_in = False
        page = self.page
        page.run_task(self.greeting.play)
        await ui.reveal(self.cards, 0.07)

    def refresh(self, flash=None):
        self.build(flash)
        update_if_mounted(self)

    # ----------------------------------------------------------- cards
    def _tasks_card(self, data, today, flash):
        everything = data["schedule"]
        todays = [(i, t) for i, t in enumerate(everything) if t["date"] == today]
        done = sum(1 for _, t in todays if t.get("done"))
        items = []
        pending = None
        for i, task in sorted(todays, key=lambda it: it[1].get("done", False))[:6]:
            row = task_row(task, today, lambda e, idx=i: self.toggle(idx, e.control.value), compact=True)
            if i == flash:
                ui.pop(row)
                pending = row
            items.append(row)
        if pending is not None:
            ui.settle(pending, 0.12)

        if not everything:
            body = ui.empty_state(
                ft.Icons.ROCKET_LAUNCH_OUTLINED,
                "Здесь появятся задачи на сегодня.",
                ui.primary_button("Добавить первую задачу", self.open_task_dialog, ft.Icons.ADD),
            )
        elif not todays:
            upcoming = sorted((t for t in everything if not t.get("done") and t["date"] >= today),
                              key=lambda t: t["date"])[:2]
            body = ft.Column(
                [ui.muted("На сегодня задач нет.", 14)]
                + [ui.muted(f"Дальше: {t['text']} · {t['date']}", 13) for t in upcoming],
                spacing=6,
            )
        else:
            body = ft.Column(items, spacing=4)

        progress = done / len(todays) if todays else 0
        header = ui.section_title(
            "Задачи на сегодня",
            ui.chip(f"{done} из {len(todays)}") if todays else None,
        )
        footer = ft.Row(
            [
                ui.quiet_button("Добавить задачу", self.open_task_dialog, ft.Icons.ADD) if everything else ft.Container(),
                ui.quiet_button("Все задачи", lambda e: self.go(2), ft.Icons.ARROW_FORWARD),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True,
        )
        column = [header]
        if todays:
            column.append(ft.ProgressBar(value=progress, bar_height=6, border_radius=6, color=ui.PRIMARY,
                                         bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY)))
        column += [body, footer]
        return ui.card(ft.Column(column, spacing=12), col={"xs": 12, "md": 7, "xl": 8})

    def _focus_card(self, data, today):
        sessions = data.get("pomodoro", {}).get(today, 0)
        return ui.card(
            ft.Column(
                [
                    ft.Row([ft.Icon(ft.Icons.TIMER_OUTLINED, color=ui.ACCENT),
                            ft.Text("Pomodoro", size=17, weight=ft.FontWeight.W_700)], spacing=8),
                    ft.Text(str(sessions), size=44, weight=ft.FontWeight.W_800, color=ui.ACCENT),
                    ui.muted("Фокус-сессий сегодня", 13),
                    ui.muted("25 минут на одну задачу без переключений.", 13),
                    ft.Row([ui.accent_button("Начать фокус", self._start_focus, ft.Icons.PLAY_ARROW_ROUNDED,
                                             expand=True)]),
                ],
                spacing=8,
            ),
            col={"xs": 12, "md": 5, "xl": 4},
            tint=ui.ACCENT, glass=True,
        )

    def _library_card(self, data):
        """The book being read, or a way to find one."""
        book = next(iter(reading.shelf_items(data, "continue")), None)
        goal = f"Сегодня {reading.seconds_on(data, reading.today()) // 60} из {reading.goal_seconds(data) // 60} мин чтения"
        rows = [ft.Row([ft.Icon(ft.Icons.MENU_BOOK_OUTLINED, color=ui.PRIMARY),
                        ft.Text("Библиотека", size=17, weight=ft.FontWeight.W_700, expand=True), ui.muted(goal, 12)],
                       spacing=8)]
        if book:
            rows += [ft.Text(book["title"], size=16, weight=ft.FontWeight.W_600),
                     ft.ProgressBar(value=min(1, book.get("progress") or 0), bar_height=6, border_radius=6,
                                    color=ui.PRIMARY, bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY))]
        else:
            rows.append(ui.muted("Свободные книги, свои файлы, заметки и конспекты.", 13))
        return ui.card(ft.Column(rows, spacing=8), col=12, padding=16, interactive=True,
                       on_click=lambda e: self.go(9), tooltip="Открыть «Библиотека»")

    def _tiles(self, data, today):
        water = next((w.get("glasses", 0) for w in data["water"] if w["date"] == today), 0)
        sleep = data["sleep"][0]["hours"] if data["sleep"] else None
        goals = sum(1 for g in data["goals"] if not g.get("done"))
        habits_done = sum(1 for h in data["habits"] if h.get("days", {}).get(today))
        diary = data["diary"]

        def tile(icon, title, value, detail, target, col, progress=None):
            items = [
                ft.Row([ft.Icon(icon, size=20, color=ui.PRIMARY), ui.muted(title, 13, weight=ft.FontWeight.W_600)],
                       spacing=8),
                ft.Text(value, size=24, weight=ft.FontWeight.W_700),
                ui.muted(detail, 12),
            ]
            if progress is not None:
                items.insert(2, ft.ProgressBar(value=progress, bar_height=5, border_radius=5, color=ui.PRIMARY,
                                               bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY)))
            return ui.card(ft.Column(items, spacing=6), col=col, padding=16, interactive=True,
                           on_click=lambda e: self.go(target), tooltip=f"Открыть «{title}»")

        small = {"xs": 6, "md": 4}
        return [
            tile(ft.Icons.WATER_DROP_OUTLINED, "Вода", f"{water} из 8", "стаканов сегодня", 6, small,
                 min(water, 8) / 8),
            tile(ft.Icons.BEDTIME_OUTLINED, "Сон", format_hours(sleep) if sleep is not None else "нет",
                 "последняя запись", 7, small),
            tile(ft.Icons.REPEAT, "Привычки", f"{habits_done} из {len(data['habits'])}", "отмечено сегодня", 5,
                 {"xs": 12, "sm": 6, "md": 4}, habits_done / len(data["habits"]) if data["habits"] else None),
            tile(ft.Icons.FLAG_OUTLINED, "Цели", str(goals), "активных", 4, {"xs": 6, "md": 6}),
            tile(ft.Icons.EDIT_NOTE, "Дневник", str(len(diary)),
                 f"последняя запись {diary[0]['date'][:10]}" if diary else "записей пока нет", 8, {"xs": 6, "md": 6}),
        ]

    # --------------------------------------------------------- actions
    def toggle(self, i, value):
        data = load()
        data["schedule"][i]["done"] = value
        save(data)
        self.refresh(flash=i)

    def _start_focus(self, e):
        if self.start_focus:
            self.start_focus()
        else:
            self.go(1)

    def open_task_dialog(self, e=None):
        def saved(task):
            dialog.open = False
            update_if_mounted(dialog)
            self.refresh(flash=len(load()["schedule"]) - 1)

        self.task_form = TaskForm(on_saved=saved, autofocus=True)
        dialog = ft.AlertDialog(
            title=ft.Text("Новая задача", weight=ft.FontWeight.W_700),
            content=ft.Container(self.task_form, width=520),
            actions=[ui.quiet_button("Отмена", lambda ev: self._close(dialog))],
            shape=ft.RoundedRectangleBorder(radius=20),
        )
        self.task_dialog = dialog
        try:
            self.page.show_dialog(dialog)
        except RuntimeError:
            pass  # not mounted (tests)
        return dialog

    def _close(self, dialog):
        dialog.open = False
        update_if_mounted(dialog)
