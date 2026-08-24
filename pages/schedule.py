import flet as ft
from storage import load, save
from datetime import datetime

class SchedulePage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.title = ft.Text("Расписание", size=24, weight=ft.FontWeight.BOLD)
        self.task_field = ft.TextField(label="Что нужно сделать?", expand=True)
        self.date_field = ft.TextField(
            label="Дата (ГГГГ-ММ-ДД)",
            value=datetime.now().strftime("%Y-%m-%d")
        )
        self.list_view = ft.Column()
        self.build()

    def build(self):
        self.controls = [
            self.title,
            ft.Row([self.task_field, self.date_field]),
            ft.ElevatedButton("Добавить", on_click=self.add),
            ft.Divider(),
            self.list_view,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        self.list_view.controls.clear()
        for i, t in enumerate(data["schedule"]):
            self.list_view.controls.append(
                ft.Row([
                    ft.Checkbox(value=t.get("done", False),
                                on_change=lambda e, idx=i: self.toggle(idx, e.control.value)),
                    ft.Text(f"{t['date']} — {t['text']}", expand=True),
                    ft.IconButton(ft.Icons.DELETE, on_click=lambda e, idx=i: self.delete(idx)),
                ])
            )
        if getattr(self, "_page", None):
            self.update()

    def add(self, e):
        if not self.task_field.value: return
        data = load()
        data["schedule"].append({
            "text": self.task_field.value,
            "date": self.date_field.value,
            "done": False
        })
        save(data)
        self.task_field.value = ""
        self.refresh()

    def toggle(self, i, val):
        data = load()
        data["schedule"][i]["done"] = val
        save(data)

    def delete(self, i):
        data = load()
        data["schedule"].pop(i)
        save(data)
        self.refresh()