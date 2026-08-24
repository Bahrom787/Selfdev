import flet as ft
from storage import load, save
from datetime import datetime

MOODS = ["😔", "😕", "😐", "🙂", "😊", "🤩"]

class DiaryPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.text_field = ft.TextField(
            label="Как прошёл твой день?",
            multiline=True, min_lines=4, max_lines=8,
            border_radius=12,
        )
        self.mood_idx = ft.Text("🙂", size=40)
        self.tag_field = ft.TextField(label="Теги через запятую (работа, спорт, семья)", border_radius=12)
        self.entries = ft.Column(spacing=12)

        mood_row = ft.Row(
            [ft.TextButton(m, on_click=lambda e, idx=MOODS.index(m): self.set_mood(idx)) for m in MOODS],
            alignment=ft.MainAxisAlignment.CENTER,
        )

        self.controls = [
            ft.Text("Дневник 📖", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("Запиши мысли — они станут яснее", size=14, color=ft.Colors.GREY),
            ft.Container(
                content=ft.Column([
                    ft.Text("Настроение:", weight=ft.FontWeight.W_500),
                    mood_row,
                    self.mood_idx,
                ]),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ),
            self.text_field,
            self.tag_field,
            ft.ElevatedButton("Сохранить запись ✍️", on_click=self.save_entry, height=48),
            ft.Divider(),
            ft.Text("Прошлые записи", weight=ft.FontWeight.BOLD, size=16),
            self.entries,
        ]
        self.refresh()

    def set_mood(self, idx):
        self.mood_idx.value = MOODS[idx]
        if getattr(self, "_page", None):
            self.update()

    def save_entry(self, e):
        if not self.text_field.value.strip(): return
        data = load()
        tags = [t.strip() for t in self.tag_field.value.split(",") if t.strip()]
        data["diary"].insert(0, {
            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "mood": self.mood_idx.value,
            "text": self.text_field.value,
            "tags": tags,
        })
        save(data)
        self.text_field.value = ""
        self.tag_field.value = ""
        self.refresh()

    def refresh(self):
        data = load()
        self.entries.controls.clear()
        for i, entry in enumerate(data["diary"][:20]):
            tags_row = ft.Row([
                ft.Container(
                    content=ft.Text(t, size=11),
                    padding=ft.padding.symmetric(4, 10),
                    border_radius=12,
                    bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.TEAL),
                ) for t in entry.get("tags", [])
            ], wrap=ft.WrapAlignment.START, spacing=4)
            self.entries.controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(entry["mood"], size=28),
                        ft.Column([
                            ft.Text(entry["date"], size=12, color=ft.Colors.GREY),
                        ], spacing=0),
                        ft.IconButton(ft.Icons.DELETE_OUTLINE,
                                      on_click=lambda e, idx=i: self.delete(idx)),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Text(entry["text"], size=14),
                    tags_row if entry.get("tags") else ft.Container(),
                ], spacing=8),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ))
        if getattr(self, "_page", None):
            self.update()

    def delete(self, i):
        data = load()
        data["diary"].pop(i)
        save(data)
        self.refresh()