import flet as ft
from storage import load, save
from ui import update_if_mounted

STATUSES = {"📖 Читаю": ft.Colors.TEAL, "✅ Прочитано": ft.Colors.GREEN, "📋 В планах": ft.Colors.GREY}

class BooksPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.title_f = ft.TextField(label="Название", border_radius=12, focused_border_color=ft.Colors.PRIMARY, focused_border_width=2, col={"xs": 12, "md": 5})
        self.author_f = ft.TextField(label="Автор", border_radius=12, focused_border_color=ft.Colors.PRIMARY, focused_border_width=2, col={"xs": 8, "md": 4})
        self.total_f = ft.TextField(
            label="Страниц", border_radius=12, col={"xs": 4, "md": 3},
            keyboard_type=ft.KeyboardType.NUMBER,
        )
        self.list = ft.Column(spacing=10)
        self.controls = [
            ft.Text("Книги 📚", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Знания — самая ценная инвестиция", size=14, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.ResponsiveRow([self.title_f, self.author_f, self.total_f], run_spacing=8),
            ft.FilledButton("Добавить книгу", icon=ft.Icons.ADD, on_click=self.add),
            ft.Divider(), self.list,
        ]
        self.refresh()

    def refresh(self):
        data = load()
        self.list.controls.clear()
        if not data["books"]:
            self.list.controls.append(ft.Text("Книг пока нет", color=ft.Colors.ON_SURFACE_VARIANT))
        for i, b in enumerate(data["books"]):
            status = b.get("status", "📋 В планах")
            color = STATUSES.get(status, ft.Colors.GREY)
            progress = f"{b['pages']}/{b['total']} стр." if b.get("total") else ""
            self.list.controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Column([
                            ft.Text(b["title"], size=16, weight=ft.FontWeight.BOLD),
                            ft.Text(b.get("author", ""), size=13, color=ft.Colors.ON_SURFACE_VARIANT),
                            ft.Text(progress, size=12) if progress else ft.Container(),
                        ], expand=True, spacing=2),
                        ft.PopupMenuButton(
                            content=ft.Icon(ft.Icons.MORE_VERT),
                            items=[
                                ft.PopupMenuItem("📖 Читаю", on_click=lambda e, idx=i: self.set_status(idx, "📖 Читаю")),
                                ft.PopupMenuItem("✅ Прочитано", on_click=lambda e, idx=i: self.set_status(idx, "✅ Прочитано")),
                                ft.PopupMenuItem("📋 В планах", on_click=lambda e, idx=i: self.set_status(idx, "📋 В планах")),
                                ft.PopupMenuItem("+10 стр.", on_click=lambda e, idx=i: self.add_pages(idx, 10)),
                                ft.PopupMenuItem("🗑 Удалить", on_click=lambda e, idx=i: self.delete(idx)),
                            ]
                        ),
                    ]),
                    ft.Container(
                        content=ft.Text(status, size=12, color=ft.Colors.WHITE),
                        padding=ft.Padding(4, 10, 4, 10), border_radius=12,
                        bgcolor=color,
                    ),
                ], spacing=8),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ))
        update_if_mounted(self)

    def add(self, e):
        title = (self.title_f.value or "").strip()
        if not title:
            self.title_f.error = "Введите название"
            update_if_mounted(self)
            return
        try:
            total = int(self.total_f.value or 0)
            if total < 0:
                raise ValueError
        except ValueError:
            self.total_f.error = "Только число"
            update_if_mounted(self)
            return
        data = load()
        data["books"].append({"title": title, "author": (self.author_f.value or "").strip(),
                              "status": "📋 В планах", "pages": 0, "total": total})
        save(data)
        self.title_f.error = None
        self.total_f.error = None
        self.title_f.value = ""; self.author_f.value = ""; self.total_f.value = ""
        self.refresh()

    def set_status(self, i, s):
        data = load()
        data["books"][i]["status"] = s
        save(data)
        self.refresh()

    def add_pages(self, i, count):
        data = load()
        book = data["books"][i]
        total = book.get("total", 0)
        book["pages"] = min(total, book.get("pages", 0) + count) if total else book.get("pages", 0) + count
        if total and book["pages"] >= total:
            book["status"] = "✅ Прочитано"
        save(data)
        self.refresh()

    def delete(self, i):
        data = load()
        data["books"].pop(i)
        save(data)
        self.refresh()
