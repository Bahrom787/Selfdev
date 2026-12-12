import asyncio
import random

import flet as ft

import ui
from pages.quote_library import QUOTES, TOPICS
from ui import update_if_mounted

ITEM_WIDTH = 280
ITEM_GAP = 12


class QuoteMarquee(ft.Column):
    """Magic UI Marquee for browsing the collection, with pause and a still mode."""

    def __init__(self, on_pick):
        super().__init__(spacing=10)
        self.on_pick = on_pick
        self.playing = ui.motion()
        self.static = not ui.motion()
        self._pos = 0.0
        self._loop_running = False
        self.quotes = []
        self.row = ft.Row(spacing=ITEM_GAP, scroll=ft.ScrollMode.HIDDEN)
        self.still = ft.Column(spacing=8)
        self.play_btn = ui.icon_button(ft.Icons.PAUSE_CIRCLE_OUTLINE, "Пауза", self.toggle_play)
        self.mode_switch = ft.Switch(label="Статично", value=self.static, on_change=self.toggle_static,
                                     active_color=ui.PRIMARY)
        self.controls = [
            ft.Row([ft.Text("Лента подборки", size=17, weight=ft.FontWeight.W_700, expand=True),
                    self.play_btn, self.mode_switch], wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self.row,
            self.still,
        ]

    def set_quotes(self, quotes):
        self.quotes = quotes[:10]
        items = [self._item(q) for q in self.quotes]
        # The list is shown twice so the strip can loop without a gap.
        self.row.controls = items + [self._item(q) for q in self.quotes]
        self.still.controls = [self._item(q, still=True) for q in self.quotes[:5]]
        self._pos = 0.0
        self._sync()

    def _item(self, quote, still=False):
        text, author = quote[0], quote[1]
        return ft.Container(
            ft.Column([ft.Text(f"«{text}»", size=13, max_lines=4, overflow=ft.TextOverflow.ELLIPSIS),
                       ui.muted(author, 12, weight=ft.FontWeight.W_600)], spacing=6),
            width=None if still else ITEM_WIDTH, padding=14, border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, border=ft.Border.all(1, ui.OUTLINE),
            ink=True, on_click=lambda e, q=quote: self.on_pick(q), tooltip="Показать крупно",
        )

    def _sync(self):
        self.row.visible = not self.static
        self.still.visible = self.static
        self.play_btn.visible = not self.static and ui.motion()
        self.play_btn.icon = ft.Icons.PAUSE_CIRCLE_OUTLINE if self.playing else ft.Icons.PLAY_CIRCLE_OUTLINE
        self.play_btn.tooltip = "Пауза" if self.playing else "Продолжить"
        update_if_mounted(self)

    def toggle_play(self, e=None):
        self.playing = not self.playing
        self._sync()
        self._start_loop()

    def toggle_static(self, e=None):
        self.static = bool(self.mode_switch.value)
        self._sync()
        self._start_loop()

    def did_mount(self):
        self._mounted = True
        self._start_loop()

    def will_unmount(self):
        self._mounted = False

    def _start_loop(self):
        if self.playing and not self.static and ui.motion() and not self._loop_running:
            ui.run_later(self, self._loop)

    async def _loop(self):
        self._loop_running = True
        try:
            half = len(self.quotes) * (ITEM_WIDTH + ITEM_GAP)
            while getattr(self, "_mounted", False) and self.playing and not self.static and ui.motion() and half:
                self._pos += 160
                await self.row.scroll_to(offset=self._pos, duration=4000, curve=ft.AnimationCurve.LINEAR)
                await asyncio.sleep(4)
                if self._pos >= half:
                    self._pos -= half
                    await self.row.scroll_to(offset=self._pos, duration=0)
        except (RuntimeError, AssertionError):
            pass
        finally:
            self._loop_running = False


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
        self.author = ft.Text(size=15, weight=ft.FontWeight.W_600, color=ui.PRIMARY)
        self.source = ft.TextButton("Источник", icon=ft.Icons.OPEN_IN_NEW)
        self.marquee = QuoteMarquee(self.show)
        self.controls = [ft.Column(
            [
                ui.heading("Цитаты", f"{len(QUOTES)} цитат о действии, стойкости, учёбе и отношениях"),
                self.topic,
                ui.card(
                    ft.Column(
                        [ft.Icon(ft.Icons.FORMAT_QUOTE, size=28, color=ui.PRIMARY), self.quote_text, self.author,
                         ft.Row([self.source], wrap=True)],
                        spacing=12,
                    ),
                    padding=22, tint=ui.PRIMARY, glass=True,
                ),
                ft.Row(
                    [
                        ui.primary_button("Новая цитата", self.next, ft.Icons.ARROW_FORWARD),
                        ui.secondary_button("Копировать", self.copy, ft.Icons.CONTENT_COPY),
                    ],
                    wrap=True, spacing=8, run_spacing=8,
                ),
                self.marquee,
            ],
            width=720, spacing=14,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )]
        self.next(None)
        self._fill_marquee()

    def change_topic(self, e):
        self._remaining.clear()
        self.next(e)
        self._fill_marquee()

    def _fill_marquee(self):
        pool = [quote for quote in QUOTES if self.topic.value in ("all", quote[2])]
        self.marquee.set_quotes(random.sample(pool, min(10, len(pool))))

    def next(self, e):
        if not self._remaining:
            self._remaining = [quote for quote in QUOTES if self.topic.value in ("all", quote[2])]
            random.shuffle(self._remaining)
            if len(self._remaining) > 1 and self._remaining[-1] == self._last_quote:
                self._remaining[0], self._remaining[-1] = self._remaining[-1], self._remaining[0]

        self.show(self._remaining.pop())

    def show(self, quote_row):
        self._last_quote = quote_row
        quote, author, _, volume, date, page = quote_row
        book = "Круг чтения" if volume in (41, 42) else "На каждый день"
        self.quote_text.value = f"«{quote}»"
        self.author.value = author
        self.source.content = f"«{book}» · {date}"
        self.source.url = f"https://tolstoy.ru/online/90/{volume}/" + (f"#{page}" if page else "")
        update_if_mounted(self)

    async def copy(self, e):
        await ft.Clipboard().set(f"{self.quote_text.value}\n— {self.author.value}\n{self.source.url}")
        self.page.show_dialog(ft.SnackBar(ft.Text("Цитата скопирована")))
