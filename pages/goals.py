import flet as ft
from storage import load, save

class GoalsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.goal_field = ft.TextField(label="Новая цель", expand=True)
        self.deadline = ft.TextField(label="Дедлайн (ГГГГ-ММ-ДД)")
        self.list = ft.Column()
        self.controls = [
            ft.Text("Мои цели 🎯", size=24, weight=ft.FontWeight.BOLD),
            ft.Row([self.goal_field, self.deadline]),
            ft.ElevatedButton("Добавить цель", on_click=self.add),
            ft.Divider(),
            self.list,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        self.list.controls.clear()
        for i, g in enumerate(data["goals"]):
            self.list.controls.append(ft.Container(
                content=ft.Row([
                    ft.Text(f"{g['text']}  →  до {g['deadline']}", expand=True),
                    ft.IconButton(ft.Icons.DELETE, on_click=lambda e, idx=i: self.delete(idx)),
                ]),
                padding=10, border=ft.Border.all(1, ft.Colors.GREY), border_radius=8
            ))
        if getattr(self, "_page", None):
            self.update()

    def add(self, e):
        if not self.goal_field.value: return
        data = load()
        data["goals"].append({"text": self.goal_field.value, "deadline": self.deadline.value})
        save(data)
        self.goal_field.value = ""
        self.deadline.value = ""
        self.refresh()

    def delete(self, i):
        data = load()
        data["goals"].pop(i)
        save(data)
        self.refresh()