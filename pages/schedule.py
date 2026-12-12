from datetime import datetime

import flet as ft

import ui
from storage import load, save
from ui import update_if_mounted


def parse_task(text, date_value, reminder):
    """Check a new task. Returns (task, errors) where errors maps field -> message."""
    text, date_value, reminder = (text or "").strip(), (date_value or "").strip(), (reminder or "").strip()
    errors = {}
    if not text:
        errors["text"] = "Введите задачу"
    try:
        datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError:
        errors["date"] = "Формат ГГГГ-ММ-ДД, например 2026-12-31"
    if reminder:
        try:
            reminder = datetime.strptime(reminder, "%H:%M").strftime("%H:%M")
        except ValueError:
            errors["reminder"] = "Формат ЧЧ:ММ, например 09:30"
    return {"text": text, "date": date_value, "done": False, "reminder": reminder or None}, errors


class TaskForm(ft.Column):
    """Task fields used on the Tasks page and in the quick-add dialog."""

    def __init__(self, on_saved=None, autofocus=False):
        super().__init__(spacing=12)
        self.on_saved = on_saved
        self.task_field = ui.field("Задача", hint_text="Что нужно сделать?", autofocus=autofocus,
                                   col={"xs": 12, "md": 6}, on_submit=self.add)
        self.date_field = ui.field("Дата", value=datetime.now().strftime("%Y-%m-%d"),
                                   helper="ГГГГ-ММ-ДД", col={"xs": 12, "sm": 6, "md": 3})
        self.reminder_field = ui.field("Напоминание", hint_text="09:30", helper="ЧЧ:ММ, можно пусто",
                                       col={"xs": 12, "sm": 6, "md": 3})
        self.saved = ui.SavedNote("Задача добавлена")
        self.controls = [
            ft.ResponsiveRow([self.task_field, self.date_field, self.reminder_field], run_spacing=10, spacing=10),
            ft.Row([ui.primary_button("Добавить", self.add, ft.Icons.ADD), self.saved],
                   wrap=True, spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ]

    def add(self, e):
        task, errors = parse_task(self.task_field.value, self.date_field.value, self.reminder_field.value)
        self.task_field.error = errors.get("text")
        self.date_field.error = errors.get("date")
        self.reminder_field.error = errors.get("reminder")
        self.saved.hide()
        if errors:
            update_if_mounted(self)
            return False
        data = load()
        data["schedule"].append(task)
        save(data)
        self.task_field.value = ""
        self.reminder_field.value = ""
        self.saved.show()
        update_if_mounted(self)
        if self.on_saved:
            self.on_saved(task)
        return True


class SchedulePage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=ui.GAP)
        self.form = TaskForm(on_saved=lambda task: self.refresh(flash=len(load()["schedule"]) - 1))
        # Kept as attributes for callers and the smoke test.
        self.task_field = self.form.task_field
        self.date_field = self.form.date_field
        self.reminder_field = self.form.reminder_field
        self.list_view = ft.Column(spacing=10)
        self.controls = [
            ui.heading("Задачи", "Отмечай сделанное, напоминание сработает при открытом приложении"),
            ui.card(self.form),
            self.list_view,
        ]
        self.refresh()

    def add(self, e):
        self.form.add(e)

    def refresh(self, flash=None):
        data = load()
        tasks = sorted(enumerate(data["schedule"]), key=lambda item: (item[1].get("done", False), item[1]["date"]))
        self.list_view.controls.clear()
        if not tasks:
            self.list_view.controls.append(ui.empty_state(ft.Icons.CHECKLIST, "Задач пока нет. Добавь первую выше."))
        today = datetime.now().date().isoformat()
        pending = None
        for i, task in tasks:
            item = task_row(task, today, lambda e, idx=i: self.toggle(idx, e.control.value),
                            lambda e, idx=i: self.delete(idx))
            if i == flash:
                pending = item
                ui.pop(item)
            self.list_view.controls.append(item)
        update_if_mounted(self)
        if pending is not None:
            ui.settle(pending, 0.12)

    def toggle(self, i, val):
        data = load()
        data["schedule"][i]["done"] = val
        save(data)
        self.refresh(flash=i)

    def delete(self, i):
        data = load()
        data["schedule"].pop(i)
        save(data)
        self.refresh()


def task_row(task, today, on_toggle, on_delete=None, compact=False):
    done = task.get("done", False)
    details = "Сегодня" if task["date"] == today else task["date"]
    if task.get("reminder"):
        details += f" · {task['reminder']}"
    title = ft.Text(
        task["text"], size=15 if compact else 16, weight=ft.FontWeight.W_600,
        color=ui.MUTED if done else None,
        style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if done else None,
    )
    row = [
        ft.Checkbox(value=done, on_change=on_toggle, active_color=ui.PRIMARY,
                    shape=ft.RoundedRectangleBorder(radius=6), tooltip="Отметить выполненной"),
        ft.Column([title, ui.muted(details, 12)], spacing=2, expand=True),
    ]
    if on_delete is not None:
        row.append(ui.icon_button(ft.Icons.DELETE_OUTLINE, "Удалить задачу", on_delete))
    return ft.Container(
        ft.Row(row, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding(6, 6, 6, 6) if compact else ft.Padding(8, 10, 8, 10),
        border_radius=12,
        bgcolor=ft.Colors.with_opacity(0.05, ui.PRIMARY) if done else ft.Colors.SURFACE_CONTAINER_LOW,
        border=None if compact else ft.Border.all(1, ui.OUTLINE),
        animate_scale=ft.Animation(220, ft.AnimationCurve.EASE_OUT_BACK),
    )
