from datetime import datetime, timedelta

import flet as ft

import ui
from storage import load, save
from ui import update_if_mounted


def streak_word(n):
    if n % 10 == 1 and n % 100 != 11:
        return "день"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "дня"
    return "дней"


class HabitsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=ui.GAP)
        self.name_field = ui.field("Новая привычка", hint_text="Например, 20 минут чтения",
                                   on_submit=self.add, expand=True)
        self.saved = ui.SavedNote("Привычка добавлена")
        self.list = ft.Column(spacing=12)
        self.controls = [
            ui.heading("Привычки", "Отмечай только то, что реально сделал сегодня"),
            ui.card(ft.Column([
                ft.Row([self.name_field], vertical_alignment=ft.CrossAxisAlignment.START),
                ft.Row([ui.primary_button("Добавить", self.add, ft.Icons.ADD), self.saved], wrap=True, spacing=12),
            ], spacing=12)),
            self.list,
        ]
        self.refresh()

    def refresh(self, flash=None):
        data = load()
        today = datetime.now().date()
        self.list.controls.clear()
        if not data["habits"]:
            self.list.controls.append(ui.empty_state(ft.Icons.REPEAT, "Привычек пока нет. Начни с одной маленькой."))
        pending = None
        for i, habit in enumerate(data["habits"]):
            days = habit.get("days", {})
            grid = ft.Row(spacing=4, run_spacing=4, wrap=True)
            for offset in range(29, -1, -1):
                day = (today - timedelta(days=offset)).isoformat()
                done = days.get(day, False)
                grid.controls.append(ft.Container(
                    width=14, height=14, border_radius=4,
                    bgcolor=ui.PRIMARY if done else ft.Colors.with_opacity(0.10, ui.PRIMARY),
                    border=ft.Border.all(1.5, ui.PRIMARY) if offset == 0 else None,
                    tooltip=day,
                ))
            marked_today = days.get(today.isoformat(), False)
            streak = habit.get("streak", 0)
            if marked_today:
                action = ft.FilledTonalButton(
                    "Выполнено сегодня", icon=ft.Icons.CHECK_CIRCLE, disabled=True, height=44,
                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=12),
                                         color={ft.ControlState.DISABLED: ui.PRIMARY},
                                         bgcolor={ft.ControlState.DISABLED: ft.Colors.with_opacity(0.14, ui.PRIMARY)},
                                         icon_color={ft.ControlState.DISABLED: ui.PRIMARY}),
                )
            else:
                action = ui.primary_button("Отметить сегодня", lambda e, idx=i: self.toggle(idx),
                                           ft.Icons.CHECK, height=44)
            item = ui.card(
                ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Text(habit["name"], size=17, weight=ft.FontWeight.W_700, expand=True),
                                ui.chip(f"Серия: {streak} {streak_word(streak)}", ui.ACCENT if streak else ui.MUTED),
                                ui.icon_button(ft.Icons.DELETE_OUTLINE, "Удалить привычку",
                                               lambda e, idx=i: self.delete(idx)),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ui.muted("Последние 30 дней", 12),
                        grid,
                        action,
                    ],
                    spacing=10,
                ),
                padding=16,
                animate_scale=ft.Animation(240, ft.AnimationCurve.EASE_OUT_BACK),
            )
            if i == flash:
                ui.pop(item, 1.03)
                pending = item
            self.list.controls.append(item)
        update_if_mounted(self)
        if pending is not None:
            ui.settle(pending, 0.14)

    def add(self, e):
        name = (self.name_field.value or "").strip()
        if not name:
            self.name_field.error = "Введите привычку"
            self.saved.hide()
            update_if_mounted(self)
            return
        data = load()
        data["habits"].append({"name": name, "streak": 0, "days": {}})
        save(data)
        self.name_field.value = ""
        self.name_field.error = None
        self.saved.show()
        self.refresh(flash=len(data["habits"]) - 1)

    def toggle(self, i):
        data = load()
        today = datetime.now().date().isoformat()
        habit = data["habits"][i]
        habit.setdefault("days", {})
        if habit["days"].get(today):
            return
        habit["days"][today] = True
        streak = 0
        day = datetime.now().date()
        while habit["days"].get(day.isoformat()):
            streak += 1
            day -= timedelta(days=1)
        habit["streak"] = streak
        save(data)
        self.refresh(flash=i)
        if self.page_safe():
            ui.toast(self.page, f"«{habit['name']}» отмечена на сегодня")

    def page_safe(self):
        try:
            return self.page is not None
        except RuntimeError:
            return False

    def delete(self, i):
        data = load()
        data["habits"].pop(i)
        save(data)
        self.refresh()
