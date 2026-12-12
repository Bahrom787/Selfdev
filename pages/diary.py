from datetime import datetime

import flet as ft

from storage import load, save
from ui import update_if_mounted


MOODS = ["😔", "😕", "😐", "🙂", "😊", "🤩"]
MOOD_LABELS = ["Очень грустно", "Грустно", "Нейтрально", "Хорошо", "Радостно", "Отлично"]


class DiaryPage(ft.Column):
    def __init__(self):
        super().__init__(
            expand=True, scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self.text_field = ft.TextField(
            label="Запись", hint_text="Что запомнилось сегодня?",
            multiline=True, min_lines=4, max_lines=8, border_radius=10,
            text_vertical_align=ft.VerticalAlignment.START,
        )
        self.tag_field = ft.TextField(label="Теги через запятую", border_radius=10)
        self.mood_index = 3
        self.mood_summary = ft.Text(MOOD_LABELS[self.mood_index])
        self.mood_buttons = [
            ft.Chip(
                label=ft.Text(mood, size=20), tooltip=label,
                selected=i == self.mood_index, show_checkmark=False,
                selected_color=ft.Colors.with_opacity(0.24, ft.Colors.TEAL),
                on_click=lambda e, index=i: self.set_mood(index),
            )
            for i, (mood, label) in enumerate(zip(MOODS, MOOD_LABELS))
        ]
        self.feedback = ft.Text("Запись сохранена", visible=False)
        self.entries = ft.Column(spacing=10)
        form = ft.Column(
            [
                ft.Text("Настроение", weight=ft.FontWeight.W_600),
                ft.Row(self.mood_buttons, wrap=True, spacing=6, run_spacing=4),
                self.mood_summary,
                self.text_field,
                self.tag_field,
                ft.Row(
                    [ft.FilledButton("Сохранить запись", on_click=self.save_entry, height=44),
                     self.feedback],
                    wrap=True,
                ),
            ],
            spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self.controls = [ft.Column(
            [
                ft.Text("Дневник", size=32, weight=ft.FontWeight.BOLD),
                ft.Container(
                    content=form, padding=16, border_radius=12,
                    bgcolor=ft.Colors.with_opacity(0.07, ft.Colors.TEAL),
                ),
                ft.Text("Записи", size=18, weight=ft.FontWeight.BOLD),
                self.entries,
            ],
            width=760, spacing=16,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )]
        self.refresh()

    def set_mood(self, idx):
        self.mood_index = idx
        for i, button in enumerate(self.mood_buttons):
            button.selected = i == idx
        self.mood_summary.value = MOOD_LABELS[idx]
        self.feedback.visible = False
        update_if_mounted(self)

    def save_entry(self, e):
        text = (self.text_field.value or "").strip()
        if not text:
            self.text_field.error_text = "Введите запись"
            self.feedback.visible = False
            update_if_mounted(self)
            return
        data = load()
        tags = [tag.strip() for tag in (self.tag_field.value or "").split(",") if tag.strip()]
        data["diary"].insert(0, {
            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "mood": MOODS[self.mood_index],
            "text": text,
            "tags": tags,
        })
        save(data)
        self.text_field.value = ""
        self.text_field.error_text = None
        self.tag_field.value = ""
        self.feedback.visible = True
        self.refresh()

    def refresh(self):
        data = load()
        self.entries.controls.clear()
        if not data["diary"]:
            self.entries.controls.append(ft.Text("Записей пока нет", color=ft.Colors.GREY))
        for i, entry in enumerate(data["diary"][:20]):
            tags = ft.Row(
                [
                    ft.Container(
                        content=ft.Text(tag, size=11),
                        padding=ft.Padding(8, 4, 8, 4),
                        border_radius=8,
                        bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.TEAL),
                    )
                    for tag in entry.get("tags", [])
                ],
                wrap=True,
                spacing=6,
            )
            self.entries.controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(entry["mood"], size=26),
                                    ft.Text(entry["date"], size=12, color=ft.Colors.GREY, expand=True),
                                    ft.TextButton("Удалить", on_click=lambda e, idx=i: self.delete(idx)),
                                ]
                            ),
                            ft.Text(entry["text"], size=14),
                            tags if entry.get("tags") else ft.Container(),
                        ],
                        spacing=8,
                    ),
                    padding=16,
                    border_radius=8,
                    bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.GREY),
                )
            )
        update_if_mounted(self)

    def delete(self, i):
        data = load()
        data["diary"].pop(i)
        save(data)
        self.refresh()
