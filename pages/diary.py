from datetime import datetime

import flet as ft

import ui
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
        self.text_field = ui.field(
            "Запись", hint_text="Что запомнилось сегодня?",
            multiline=True, min_lines=4, max_lines=8,
            text_vertical_align=ft.VerticalAlignment.START,
        )
        self.tag_field = ui.field("Теги через запятую", hint_text="работа, прогулка")
        self.mood_index = 3
        self._just_saved = False
        self.mood_summary = ui.muted(MOOD_LABELS[self.mood_index], 13)
        self.mood_buttons = [
            ft.Chip(
                label=ft.Text(mood, size=20), tooltip=label,
                selected=i == self.mood_index, show_checkmark=False,
                selected_color=ft.Colors.with_opacity(0.20, ui.PRIMARY),
                shape=ft.RoundedRectangleBorder(radius=12),
                on_click=lambda e, index=i: self.set_mood(index),
            )
            for i, (mood, label) in enumerate(zip(MOODS, MOOD_LABELS))
        ]
        self.feedback = ui.SavedNote("Запись сохранена")
        self.entries = ft.Column(spacing=10)
        form = ft.Column(
            [
                ft.Text("Настроение", weight=ft.FontWeight.W_600),
                ft.Row(self.mood_buttons, wrap=True, spacing=6, run_spacing=4),
                self.mood_summary,
                self.text_field,
                self.tag_field,
                ft.Row(
                    [ui.primary_button("Сохранить запись", self.save_entry, ft.Icons.CHECK),
                     self.feedback],
                    wrap=True, spacing=12,
                ),
            ],
            spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self.controls = [ft.Column(
            [
                ui.heading("Дневник", "Пара строк в день, чтобы видеть, как меняется настроение"),
                ui.card(form),
                ui.section_title("Записи"),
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
            self.text_field.error = "Введите запись"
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
        self.text_field.error = None
        self.tag_field.value = ""
        self.feedback.show()
        self._just_saved = True
        self.refresh()

    def refresh(self):
        data = load()
        self.entries.controls.clear()
        if not data["diary"]:
            self.entries.controls.append(ui.empty_state(ft.Icons.EDIT_NOTE, "Записей пока нет"))
        for i, entry in enumerate(data["diary"][:20]):
            body = [
                ft.Row(
                    [
                        ft.Text(entry.get("mood", ""), size=26),
                        ui.muted(entry["date"], 12, expand=True),
                        ui.icon_button(ft.Icons.DELETE_OUTLINE, "Удалить запись", lambda e, idx=i: self.delete(idx)),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Text(entry["text"], size=14),
            ]
            if entry.get("tags"):
                body.append(ft.Row([ui.chip(tag) for tag in entry["tags"]], wrap=True, spacing=6, run_spacing=6))
            item = ui.card(ft.Column(body, spacing=8), padding=16,
                           animate_scale=ft.Animation(240, ft.AnimationCurve.EASE_OUT_BACK))
            if i == 0 and self._just_saved:
                ui.pop(item, 1.02)
                pending = item
            self.entries.controls.append(item)
        update_if_mounted(self)
        if self._just_saved and data["diary"]:
            self._just_saved = False
            ui.settle(pending, 0.14)

    def delete(self, i):
        data = load()
        data["diary"].pop(i)
        save(data)
        self.refresh()
