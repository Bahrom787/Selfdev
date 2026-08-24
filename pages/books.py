import flet as ft
from storage import load, save

STATUSES = {"📖 Читаю": ft.Colors.TEAL, "✅ Прочитано": ft.Colors.GREEN, "📋 В планах": ft.Colors.GREY}

class BooksPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.title_f = ft.TextField(label="Название", expand=True, border_radius=12)
        self.author_f = ft.TextField(label="Автор", width=150, border_radius=12)
        self.list = ft.Column(spacing=10)
        self.controls = [
            ft.Text("Книги 📚", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("Знания — самая ценная инвестиция", size=14, color=ft.Colors.GREY),
            ft.Row([self.title_f, self.author_f,
                    ft.IconButton(ft.Icons.ADD_CIRCLE, icon_size=32, on_click=self.add)]),
            ft.Divider(), self.list,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        self.list.controls.clear()
        for i, b in enumerate(data["books"]):
            status = b.get("status", "📋 В планах")
            color = STATUSES.get(status, ft.Colors.GREY)
            progress = f"{b['pages']}/{b['total']} стр." if b.get("total") else ""
            self.list.controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Column([
                            ft.Text(b["title"], size=16, weight=ft.FontWeight.BOLD),
                            ft.Text(b.get("author", ""), size=13, color=ft.Colors.GREY),
                            ft.Text(progress, size=12) if progress else ft.Container(),
                        ], expand=True, spacing=2),
                        ft.PopupMenuButton(
                            content=ft.Icon(ft.Icons.MORE_VERT),
                            items=[
                                ft.PopupMenuItem(text="📖 Читаю", on_click=lambda e, idx=i: self.set_status(idx, "📖 Читаю")),
                                ft.PopupMenuItem(text="✅ Прочитано", on_click=lambda e, idx=i: self.set_status(idx, "✅ Прочитано")),
                                ft.PopupMenuItem(text="📋 В планах", on_click=lambda e, idx=i: self.set_status(idx, "📋 В планах")),
                                ft.PopupMenuItem(text="🗑 Удалить", on_click=lambda e, idx=i: self.delete(idx)),
                            ]
                        ),
                    ]),
                    ft.Container(
                        content=ft.Text(status, size=12, color=ft.Colors.WHITE),
                        padding=ft.padding.symmetric(4, 10), border_radius=12,
                        bgcolor=color,
                    ),
                ], spacing=8),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ))
        if getattr(self, "_page", None):
            self.update()

    def add(self, e):
        if not self.title_f.value: return
        data = load()
        data["books"].append({"title": self.title_f.value, "author": self.author_f.value,
                              "status": "📋 В планах", "pages": 0, "total": 0})
        save(data)
        self.title_f.value = ""; self.author_f.value = ""
        self.refresh()

    def set_status(self, i, s):
        data = load()
        data["books"][i]["status"] = s
        save(data)
        self.refresh()

    def delete(self, i):
        data = load()
        data["books"].pop(i)
        save(data)
        self.refresh()