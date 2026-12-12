import random

import flet as ft

from pages.quote_library import QUOTES, TOPICS
from ui import update_if_mounted


class QuotesPage(ft.Column):
    def __init__(self):
        super().__init__(
            expand=True, scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self._remaining = []
        self._last_quote = None
        self.topic = ft.Dropdown(
            label="Тема", value="all",
            options=[ft.DropdownOption(key="all", text="Все темы")]
            + [ft.DropdownOption(key=topic) for topic in TOPICS],
            on_select=self.change_topic,
        )
        self.quote_text = ft.Text(size=22, weight=ft.FontWeight.W_600, selectable=True)
        self.author = ft.Text(size=15, weight=ft.FontWeight.W_500)
        self.source = ft.TextButton("Источник", icon=ft.Icons.OPEN_IN_NEW)
        self.controls = [ft.Column(
            [
                ft.Text("Цитаты", size=32, weight=ft.FontWeight.BOLD),
                ft.Text(f"{len(QUOTES)} цитат о действии, стойкости, учёбе и отношениях"),
                self.topic,
                ft.Container(
                    content=ft.Column(
                        [ft.Icon(ft.Icons.FORMAT_QUOTE, size=28), self.quote_text, self.author,
                         ft.Row([self.source], wrap=True)],
                        spacing=12,
                    ),
                    padding=20,
                    border_radius=14,
                    bgcolor=ft.Colors.with_opacity(0.10, ft.Colors.TEAL),
                ),
                ft.Row(
                    [
                        ft.FilledButton("Новая цитата", icon=ft.Icons.ARROW_FORWARD, on_click=self.next, height=44),
                        ft.OutlinedButton("Копировать", icon=ft.Icons.CONTENT_COPY, on_click=self.copy, height=44),
                    ],
                    wrap=True, spacing=8, run_spacing=8,
                ),
            ],
            width=720, spacing=14,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )]
        self.next(None)

    def change_topic(self, e):
        self._remaining.clear()
        self.next(e)

    def next(self, e):
        if not self._remaining:
            self._remaining = [quote for quote in QUOTES if self.topic.value in ("all", quote[2])]
            random.shuffle(self._remaining)
            if len(self._remaining) > 1 and self._remaining[-1] == self._last_quote:
                self._remaining[0], self._remaining[-1] = self._remaining[-1], self._remaining[0]

        self._last_quote = self._remaining.pop()
        quote, author, _, volume, date, page = self._last_quote
        book = "Круг чтения" if volume in (41, 42) else "На каждый день"
        self.quote_text.value = f"«{quote}»"
        self.author.value = author
        self.source.content = f"«{book}» · {date}"
        self.source.url = f"https://tolstoy.ru/online/90/{volume}/" + (f"#{page}" if page else "")
        update_if_mounted(self)

    async def copy(self, e):
        await ft.Clipboard().set(f"{self.quote_text.value}\n— {self.author.value}\n{self.source.url}")
        self.page.show_dialog(ft.SnackBar(ft.Text("Цитата скопирована")))
