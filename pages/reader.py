"""Built-in reader: pages or scrolling, table of contents, search, fonts and themes,
bookmarks, highlights, notes, dictionary, translation, reading aloud and an
activity-aware reading timer. Minimal chrome so nothing distracts from the text."""

import asyncio
import time

import flet as ft

import ui
from library import assistant, formats, lookup, reading, tts
from library.net import FetchError
from pages.library_assistant import open_assistant
from pages.library_ui import close_dialog, open_with_system, page_of, run_bg, show_dialog, toast
from storage import load, save

THEMES = {
    "light": {"label": "Светлая", "bg": "#FFFFFF", "fg": "#1F2328", "muted": "#6B7280", "bar": "#F5F6F7"},
    "dark": {"label": "Тёмная", "bg": "#121517", "fg": "#E3E6E8", "muted": "#98A2A8", "bar": "#1A1E21"},
    "sepia": {"label": "Сепия", "bg": "#F4ECD8", "fg": "#4B3B2A", "muted": "#7A6650", "bar": "#EBE0C6"},
}
FONTS = {
    "serif": ("С засечками", "Georgia", ["Noto Serif", "DejaVu Serif", "Times New Roman", "serif"]),
    "sans": ("Без засечек", None, []),
    "mono": ("Моноширинный", "Courier New", ["Menlo", "Consolas", "DejaVu Sans Mono", "monospace"]),
}
HIGHLIGHTS = {"yellow": "#F5C842", "green": "#5DD39E", "blue": "#5AA9E6", "pink": "#F28AB2"}
MODES = {"paged": "Страницы", "scroll": "Прокрутка"}
CHECKPOINT = 300  # seconds of counted reading between automatic saves of the session


def _clamp(value, low, high, default):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def reader_settings(raw):
    raw = raw if isinstance(raw, dict) else {}
    return {
        "theme": raw.get("theme") if raw.get("theme") in THEMES else "light",
        "font": raw.get("font") if raw.get("font") in FONTS else "serif",
        "size": int(_clamp(raw.get("size"), 12, 34, 18)),
        "line": round(_clamp(raw.get("line"), 1.1, 2.4, 1.6), 2),
        "width": int(_clamp(raw.get("width"), 360, 1100, 680)),
        "mode": raw.get("mode") if raw.get("mode") in MODES else "paged",
    }


class ReaderView(ft.Container):
    """Full-screen reader for one parsed document of a library item."""

    def __init__(self, doc, book_id, on_close=None, path=None, title=None):
        self.doc = doc
        self.book_id = book_id
        self.on_close = on_close
        self.path = path
        self.counts = formats.counts(doc)
        data = load()
        item = reading.get_item(data, book_id) or {}
        self.title = title or item.get("title") or doc.get("title") or "Книга"
        self.lang = doc.get("lang") or item.get("lang") or ""
        self.settings = reader_settings(reading.prefs(data).get("reader"))
        chapter, block = reading.position_of(item)
        self.chapter = min(chapter, len(doc["chapters"]) - 1)
        self.block = min(block, max(0, self.counts[self.chapter] - 1))
        self.marks = {k: list(item.get(k) or []) for k in ("bookmarks", "highlights", "notes")}
        self.today_base = reading.seconds_on(data, reading.today())
        self.goal = reading.goal_seconds(data)
        self.timer = reading.ReadingTimer()
        self.timer.touch()
        self.session_start = reading.now_iso()
        self.pending = 0
        self.recorded = 0
        self._page_cache = {}
        self._unsaved = False
        self._last_save = 0.0
        self.running = False
        self.closed = False
        self.sheet = None
        self.search_results = []
        self.lookup_result = None
        self.at_end = False
        self._saved_handlers = None

        self.title_text = ft.Text(self.title, size=15, weight=ft.FontWeight.W_600, expand=True, max_lines=1,
                                  overflow=ft.TextOverflow.ELLIPSIS)
        self.bookmark_btn = ft.IconButton(ft.Icons.BOOKMARK_BORDER, tooltip="Закладка на этой странице",
                                          on_click=lambda e: self.toggle_bookmark())
        self.more_menu = ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, tooltip="Ещё", items=self._menu_items())
        self.top_bar = ft.Container(ft.Row([
            ft.IconButton(ft.Icons.ARROW_BACK, tooltip="Закрыть книгу", on_click=lambda e: self.close()),
            self.title_text,
            ft.IconButton(ft.Icons.TOC, tooltip="Оглавление", on_click=lambda e: self.open_toc()),
            ft.IconButton(ft.Icons.TEXT_FIELDS, tooltip="Шрифт и тема", on_click=lambda e: self.open_settings()),
            self.bookmark_btn,
            self.more_menu,
        ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=ft.Padding(4, 2, 4, 2))
        self.progress_bar = ft.ProgressBar(value=0, bar_height=3, color=ui.PRIMARY)
        self.position_text = ft.Text(size=12, text_align=ft.TextAlign.CENTER, max_lines=1,
                                     overflow=ft.TextOverflow.ELLIPSIS)
        self.time_text = ft.Text(size=11, text_align=ft.TextAlign.CENTER)
        self.prev_btn = ft.IconButton(ft.Icons.CHEVRON_LEFT, tooltip="Назад", on_click=lambda e: self.prev_page())
        self.next_btn = ft.IconButton(ft.Icons.CHEVRON_RIGHT, tooltip="Дальше", on_click=lambda e: self.next_page())
        self.bottom_bar = ft.Container(ft.Column([
            self.progress_bar,
            ft.Row([self.prev_btn,
                    ft.Column([self.position_text, self.time_text], spacing=0, expand=True,
                              horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    self.next_btn], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], spacing=2), padding=ft.Padding(4, 0, 4, 2))
        self.body = ft.Container(expand=True)
        super().__init__(content=ft.Column([self.top_bar, self.body, self.bottom_bar], spacing=0, expand=True),
                         expand=True)
        self.render()

    # ------------------------------------------------------------ lifecycle
    def did_mount(self):
        page = page_of(self)
        if page is None:
            return
        self.running = True
        self._saved_handlers = (page.on_keyboard_event, page.on_app_lifecycle_state_change,
                                getattr(page.window, "on_event", None), page.on_resize)
        page.on_keyboard_event = self._key
        page.on_app_lifecycle_state_change = self._lifecycle
        previous_resize = self._saved_handlers[3]

        def resized(e):
            if previous_resize:
                previous_resize(e)
            self._page_cache.clear()
            self.render()

        page.on_resize = resized
        try:
            page.window.on_event = self._window_event
        except Exception:
            pass
        page.run_task(self._ticker)

    def _restore_handlers(self):
        page = page_of(self)
        if page is None or self._saved_handlers is None:
            return
        keyboard, lifecycle, window_event, resize = self._saved_handlers
        page.on_keyboard_event = keyboard
        page.on_app_lifecycle_state_change = lifecycle
        page.on_resize = resize
        try:
            page.window.on_event = window_event
        except Exception:
            pass
        self._saved_handlers = None

    async def _ticker(self):
        while self.running and not self.closed:
            await asyncio.sleep(5)
            if tts.speaking():
                self.timer.touch()  # listening counts as reading
            self.timer.tick()
            if self.timer.seconds >= CHECKPOINT:
                self.checkpoint()
            if self._unsaved and time.monotonic() - self._last_save > 8:
                self.save_position()
            self._update_time()
            ui.update_if_mounted(self.time_text)

    def _lifecycle(self, e):
        state = getattr(e, "state", None)
        visible = state in (ft.AppLifecycleState.SHOW, ft.AppLifecycleState.RESUME)
        self.timer.set_visible(visible)
        if not visible:
            self.checkpoint()
            self.save_position()

    def _window_event(self, e):
        kind = getattr(e, "type", None)
        if kind in (ft.WindowEventType.BLUR, ft.WindowEventType.MINIMIZE, ft.WindowEventType.HIDE):
            self.timer.set_visible(False)
        elif kind in (ft.WindowEventType.FOCUS, ft.WindowEventType.RESTORE, ft.WindowEventType.SHOW):
            self.timer.set_visible(True)

    def set_visible(self, visible):
        """The app switched to another section (or back)."""
        self.timer.set_visible(visible)

    def _key(self, e):
        key = (getattr(e, "key", "") or "").replace(" ", "").lower()
        if key in ("arrowright", "pagedown", "arrowdown") and self.settings["mode"] == "paged":
            self.next_page()
        elif key in ("arrowleft", "pageup", "arrowup") and self.settings["mode"] == "paged":
            self.prev_page()
        elif key == "escape":
            page = page_of(self)
            if page is not None and getattr(page.window, "full_screen", False):
                self.toggle_fullscreen()
        else:
            self.timer.touch()

    def activity(self, e=None):
        self.timer.touch()

    # --------------------------------------------------------------- layout
    @property
    def palette(self):
        return THEMES[self.settings["theme"]]

    def _width(self):
        page = page_of(self)
        available = (page.width if page is not None and page.width else 1000) - 24
        return max(260, min(self.settings["width"], available))

    def pages(self, chapter=None):
        """Pages of a chapter as (first block, end block): a fixed text budget per page."""
        chapter = self.chapter if chapter is None else chapter
        s = self.settings
        key = (chapter, s["size"], s["line"], self._width())
        if key in self._page_cache:
            return self._page_cache[key]
        budget = 1500 * (18 / s["size"]) ** 2 * (self._width() / 680) * (1.6 / s["line"])
        blocks = self.doc["chapters"][chapter]["blocks"]
        pages, start, used = [], 0, 0
        for i, block in enumerate(blocks):
            cost = 700 if block["t"] == "img" else len(block["text"]) + 70 + (150 if block["t"] == "h" else 0)
            if used and used + cost > budget:
                pages.append((start, i))
                start, used = i, 0
            used += cost
        pages.append((start, len(blocks)))
        self._page_cache[key] = pages
        return pages

    def page_index(self):
        for i, (start, end) in enumerate(self.pages()):
            if start <= self.block < end:
                return i
        return 0

    def _marks_at(self, kind, chapter, block):
        return [m for m in self.marks[kind] if m.get("chapter") == chapter and m.get("block") == block]

    def _text_style(self, kind):
        s, th = self.settings, self.palette
        _, family, fallback = FONTS["mono" if kind == "pre" else s["font"]]
        size = s["size"] * (1.25 if kind == "h" else 0.85 if kind == "pre" else 1)
        return dict(size=size, color=th["fg"], font_family=family, font_family_fallback=fallback or None,
                    weight=ft.FontWeight.W_700 if kind == "h" else None, italic=kind in ("q", "v"),
                    style=ft.TextStyle(height=s["line"]))

    def block_control(self, chapter, index, block):
        kind = block["t"]
        if kind == "img":  # a picture from the book itself (bytes, checked by the parser)
            parts = [ft.Image(src=block["data"], fit=ft.BoxFit.CONTAIN, height=min(420, self._width() * 0.9),
                              error_content=ft.Icon(ft.Icons.BROKEN_IMAGE_OUTLINED, color=self.palette["muted"]),
                              semantics_label=block.get("text") or "Иллюстрация")]
            if block.get("text"):
                parts.append(ft.Text(block["text"], size=12, italic=True, color=self.palette["muted"],
                                     text_align=ft.TextAlign.CENTER))
            return ft.Container(ft.Column(parts, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4),
                                padding=ft.Padding(6, 8, 6, 8), alignment=ft.Alignment.CENTER, key=f"b{index}",
                                on_long_press=lambda e, c=chapter, b=index: self.block_menu(c, b))
        text = ft.Text(block["text"], **self._text_style(kind))
        highlight = self._marks_at("highlights", chapter, index)
        notes = self._marks_at("notes", chapter, index)
        content = text
        extras = []
        if notes or any(h.get("note") for h in highlight):
            extras.append(ft.Icon(ft.Icons.STICKY_NOTE_2_OUTLINED, size=14, color=self.palette["muted"]))
        if self._marks_at("bookmarks", chapter, index):
            extras.append(ft.Icon(ft.Icons.BOOKMARK, size=14, color=ui.ACCENT))
        if extras:
            content = ft.Column([ft.Row(extras, spacing=4), text], spacing=2)
        bg = ft.Colors.with_opacity(0.38, HIGHLIGHTS.get(highlight[-1].get("color"), HIGHLIGHTS["yellow"])) \
            if highlight else None
        return ft.Container(
            content,
            padding=ft.Padding(14 if kind == "q" else 6, 6 if kind == "h" else 3, 6, 3),
            margin=ft.Margin(0, 10 if kind == "h" else 0, 0, 4 if kind == "h" else 0),
            border=ft.Border(left=ft.BorderSide(3, self.palette["muted"])) if kind == "q" else None,
            bgcolor=bg or (ft.Colors.with_opacity(0.06, self.palette["fg"]) if kind == "pre" else None),
            border_radius=6,
            on_click=lambda e, c=chapter, b=index: self.block_menu(c, b),
            on_long_press=lambda e, c=chapter, b=index: self.block_menu(c, b),
            key=f"b{index}",
        )

    def _end_panel(self):
        item = reading.get_item(load(), self.book_id) or {}
        done = item.get("shelf") == "read"
        return ft.Container(ft.Column([
            ft.Icon(ft.Icons.EMOJI_EVENTS_OUTLINED, color=ui.ACCENT, size=34),
            ft.Text("Конец книги", size=18, weight=ft.FontWeight.W_700, color=self.palette["fg"]),
            ui.primary_button("Книга прочитана" if done else "Отметить прочитанной",
                              lambda e: self.mark_finished(), ft.Icons.CHECK, disabled=done),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10), padding=30,
            alignment=ft.Alignment.CENTER)

    def render(self):
        th, s = self.palette, self.settings
        self.bgcolor = th["bg"]
        for bar in (self.top_bar, self.bottom_bar):
            bar.bgcolor = th["bar"]
        self.title_text.color = th["fg"]
        self.position_text.color = th["muted"]
        self.time_text.color = th["muted"]
        for row_owner in (self.top_bar.content, self.bottom_bar.content.controls[1]):
            for control in row_owner.controls:
                if isinstance(control, (ft.IconButton, ft.PopupMenuButton)):
                    control.icon_color = th["fg"]
        chapter = self.doc["chapters"][self.chapter]
        if s["mode"] == "paged":
            start, end = self.pages()[self.page_index()]
            blocks = [self.block_control(self.chapter, i, chapter["blocks"][i]) for i in range(start, end)]
            if self.at_end:
                blocks.append(self._end_panel())
            column = ft.Column(blocks, spacing=4, scroll=ft.ScrollMode.AUTO, on_scroll=lambda e: self.activity())
            text = ft.GestureDetector(content=column, on_horizontal_drag_end=self._swipe)
        else:
            controls = [self.block_control(self.chapter, i, b) for i, b in enumerate(chapter["blocks"])]
            nav = []
            if self.chapter + 1 < len(self.doc["chapters"]):
                nav.append(ui.secondary_button("Следующая глава", lambda e: self.goto(self.chapter + 1, 0),
                                               ft.Icons.ARROW_FORWARD))
            else:
                nav.append(self._end_panel())
            controls.append(ft.Container(ft.Row(nav, alignment=ft.MainAxisAlignment.CENTER, wrap=True),
                                         padding=20))
            text = ft.ListView(controls, spacing=4, expand=True, on_scroll=self._scrolled, scroll_interval=400)
            self.scroll_list = text
        self.body.content = ft.Row(
            [ft.Container(text, width=self._width(), padding=ft.Padding(12, 10, 12, 6))],
            alignment=ft.MainAxisAlignment.CENTER, vertical_alignment=ft.CrossAxisAlignment.STRETCH, expand=True,
        )
        self._update_bars()
        ui.update_if_mounted(self)
        if s["mode"] == "scroll" and self.block > 0:
            page = page_of(self)
            if page is not None:
                async def jump(key=f"b{self.block}", lst=text):
                    await asyncio.sleep(0.05)
                    try:
                        await lst.scroll_to(scroll_key=key)
                    except Exception:
                        pass
                page.run_task(jump)

    def _update_time(self):
        today = self.today_base + self.recorded + int(self.timer.seconds) + self.pending
        self.time_text.value = (f"Сегодня {reading.format_duration(today)} из {reading.format_duration(self.goal)}"
                                + (" · цель выполнена" if today >= self.goal else ""))

    def _update_bars(self):
        chapter = self.doc["chapters"][self.chapter]
        progress = reading.progress_from_position(self.counts, {"chapter": self.chapter, "block": self.block})
        self.progress_bar.value = progress
        if self.settings["mode"] == "paged":
            pages = self.pages()
            where = f"стр. {self.page_index() + 1} из {len(pages)}"
        else:
            where = f"глава {self.chapter + 1} из {len(self.doc['chapters'])}"
        self.position_text.value = f"{chapter['title']} · {where} · {round(progress * 100)}%"
        marked = any(m.get("chapter") == self.chapter and self._on_this_page(m.get("block", -1))
                     for m in self.marks["bookmarks"])
        self.bookmark_btn.icon = ft.Icons.BOOKMARK if marked else ft.Icons.BOOKMARK_BORDER
        self.bookmark_btn.icon_color = ui.ACCENT if marked else self.palette["fg"]
        self.prev_btn.disabled = self.chapter == 0 and (self.settings["mode"] == "scroll" or self.page_index() == 0)
        last_chapter = self.chapter == len(self.doc["chapters"]) - 1
        self.next_btn.disabled = last_chapter and (self.settings["mode"] == "scroll"
                                                   or (self.page_index() == len(self.pages()) - 1 and self.at_end))
        self._update_time()

    def _on_this_page(self, block):
        if self.settings["mode"] == "scroll":
            return True
        start, end = self.pages()[self.page_index()]
        return start <= block < end

    # ----------------------------------------------------------- navigation
    def _moved(self):
        self.timer.touch()
        self._unsaved = True
        self.render()

    def next_page(self):
        if self.settings["mode"] == "scroll":
            if self.chapter + 1 < len(self.doc["chapters"]):
                self.goto(self.chapter + 1, 0)
            return
        pages, index = self.pages(), self.page_index()
        if index + 1 < len(pages):
            self.block = pages[index + 1][0]
        elif self.chapter + 1 < len(self.doc["chapters"]):
            self.chapter, self.block = self.chapter + 1, 0
        else:
            self.at_end = True
        self._moved()

    def prev_page(self):
        self.at_end = False
        if self.settings["mode"] == "scroll":
            if self.chapter > 0:
                self.goto(self.chapter - 1, 0)
            return
        pages, index = self.pages(), self.page_index()
        if index > 0:
            self.block = pages[index - 1][0]
        elif self.chapter > 0:
            self.chapter -= 1
            self.block = self.pages()[-1][0]
        self._moved()

    def goto(self, chapter, block=0):
        self.chapter = max(0, min(int(chapter), len(self.doc["chapters"]) - 1))
        self.block = max(0, min(int(block), max(0, self.counts[self.chapter] - 1)))
        self.at_end = False
        self._hide_sheet()
        self._moved()

    def _swipe(self, e):
        velocity = getattr(e, "primary_velocity", None) or 0
        if velocity < -150:
            self.next_page()
        elif velocity > 150:
            self.prev_page()

    def _scrolled(self, e):
        self.timer.touch()
        try:
            share = e.pixels / e.max_scroll_extent if e.max_scroll_extent else 0
        except (AttributeError, ZeroDivisionError, TypeError):
            return
        block = int(share * max(0, self.counts[self.chapter] - 1))
        if block != self.block:
            self.block = block
            self._unsaved = True
            self._update_bars()
            for control in (self.progress_bar, self.position_text):
                ui.update_if_mounted(control)

    # --------------------------------------------------------------- saving
    def save_position(self):
        data = load()
        if reading.get_item(data, self.book_id) is None:
            return
        reading.save_position(data, self.book_id, {"chapter": self.chapter, "block": self.block}, self.counts,
                              self.doc.get("kind", ""))
        save(data)
        self._unsaved = False
        self._last_save = time.monotonic()

    def checkpoint(self):
        """Store the counted time so far as part of this session."""
        self.pending += self.timer.flush()
        if self.pending < reading.MIN_SESSION and not self.recorded:
            return None
        data = load()
        extend = self.recorded > 0
        if reading.record_session(data, self.book_id, self.session_start, self.pending, extend=extend):
            self.recorded += self.pending
            self.pending = 0
            result = reading.after_reading(data)
            save(data)
            return result
        return None

    def close(self):
        """Save time, position and effects, then hand back to the library."""
        if self.closed:
            return None
        self.closed = True
        self.running = False
        tts.stop()
        self.save_position()
        result = self.checkpoint() or {"goal_met": reading.goal_met(load()), "habit": None, "achievements": []}
        result["seconds"] = self.recorded
        self._hide_sheet()
        self._restore_handlers()
        page = page_of(self)
        if page is not None and getattr(page.window, "full_screen", False):
            page.window.full_screen = False
        if self.on_close:
            self.on_close(result)
        return result

    def mark_finished(self):
        data = load()
        if reading.get_item(data, self.book_id) is None:
            return
        reading.finish_book(data, self.book_id)
        new = reading.unlock_achievements(data)
        save(data)
        toast(self, "Книга отмечена прочитанной" + (" · " + ", ".join(new) if new else ""))
        self.render()

    # ------------------------------------------------------------ settings
    def set_setting(self, key, value):
        self.settings[key] = value
        self.settings = reader_settings(self.settings)
        self._page_cache.clear()
        data = load()
        reading.prefs(data)["reader"] = dict(self.settings)
        save(data)
        self.timer.touch()
        self.render()

    def toggle_fullscreen(self):
        page = page_of(self)
        if page is None or page.web:
            return
        page.window.full_screen = not getattr(page.window, "full_screen", False)
        page.update()

    # ------------------------------------------------------- marks (data)
    def _reload_marks(self, data):
        item = reading.get_item(data, self.book_id) or {}
        self.marks = {k: list(item.get(k) or []) for k in ("bookmarks", "highlights", "notes")}

    def _with_item(self, change):
        data = load()
        if reading.get_item(data, self.book_id) is None:
            return None
        result = change(data)
        save(data)
        self._reload_marks(data)
        self.timer.touch()
        self.render()
        return result

    def toggle_bookmark(self):
        here = [m for m in self.marks["bookmarks"] if m.get("chapter") == self.chapter
                and self._on_this_page(m.get("block", -1))]
        if here:
            return self._with_item(lambda d: [reading.remove_mark(d, self.book_id, "bookmarks", m["id"])
                                              for m in here] and None)
        first = self.doc["chapters"][self.chapter]["blocks"][self.block]["text"]
        label = f"{self.doc['chapters'][self.chapter]['title']}: {first[:60]}"
        return self._with_item(lambda d: reading.add_bookmark(d, self.book_id, self.chapter, self.block, label))

    def highlight(self, chapter, block, color="yellow"):
        text = self.doc["chapters"][chapter]["blocks"][block]["text"]
        mark = self._with_item(lambda d: reading.add_highlight(d, self.book_id, chapter, block, text, color))
        self._hide_sheet()
        return mark

    def remove_highlight(self, chapter, block):
        marks = self._marks_at("highlights", chapter, block)
        self._with_item(lambda d: [reading.remove_mark(d, self.book_id, "highlights", m["id"]) for m in marks])
        self._hide_sheet()

    def add_note(self, chapter, block, text):
        try:
            note = self._with_item(lambda d: reading.add_note(d, self.book_id, chapter, block, text))
        except ValueError as error:
            toast(self, str(error), ok=False)
            return None
        self._hide_sheet()
        toast(self, "Заметка сохранена")
        return note

    def remove_mark(self, kind, mark_id):
        self._with_item(lambda d: reading.remove_mark(d, self.book_id, kind, mark_id))

    def search(self, query):
        self.timer.touch()
        self.search_results = formats.search(self.doc, query)
        return self.search_results

    # ---------------------------------------------------------------- sheets
    def _sheet(self, title, controls, height=None):
        page = page_of(self)
        h = height or min(560, int(((page.height if page is not None and page.height else 800) * 0.75)))
        sheet = ft.BottomSheet(
            ft.Container(ft.Column(
                [ft.Row([ft.Text(title, size=17, weight=ft.FontWeight.W_700, expand=True),
                         ft.IconButton(ft.Icons.CLOSE, tooltip="Закрыть", on_click=lambda e: self._hide_sheet())])]
                + controls, spacing=10, expand=True),
                padding=ft.Padding(18, 8, 18, 18), height=h),
            show_drag_handle=True, scrollable=True,
        )
        self.sheet = sheet
        show_dialog(self, sheet)
        return sheet

    def _hide_sheet(self):
        if self.sheet is not None:
            self.sheet = None
            close_dialog(self)

    def open_toc(self):
        toc = self.doc.get("toc") or [{"title": c["title"], "chapter": i} for i, c in enumerate(self.doc["chapters"])]
        tiles = [ft.ListTile(
            title=ft.Text(entry["title"] or f"Часть {entry['chapter'] + 1}", max_lines=2,
                          overflow=ft.TextOverflow.ELLIPSIS,
                          weight=ft.FontWeight.W_700 if entry["chapter"] == self.chapter else None),
            dense=True, on_click=lambda e, c=entry["chapter"], b=entry.get("block", 0): self.goto(c, b),
        ) for entry in toc]
        return self._sheet("Оглавление", [ft.ListView(tiles, expand=True)])

    def open_search(self):
        results = ft.ListView(expand=True, spacing=2)
        status = ui.muted("Введите слово или фразу", 12)

        def run(e=None):
            found = self.search(field.value)
            status.value = f"Найдено: {len(found)}" + (" (показаны первые 200)" if len(found) >= 200 else "")
            results.controls = [ft.ListTile(
                title=ft.Text(r["snippet"], size=13, max_lines=3, overflow=ft.TextOverflow.ELLIPSIS),
                subtitle=ui.muted(self.doc["chapters"][r["chapter"]]["title"], 11), dense=True,
                on_click=lambda e, c=r["chapter"], b=r["block"]: self.goto(c, b)) for r in found]
            ui.update_if_mounted(results)
            ui.update_if_mounted(status)

        field = ui.field("Поиск в книге", autofocus=True, on_submit=run, prefix_icon=ft.Icons.SEARCH)
        return self._sheet("Поиск в книге", [ft.Row([ft.Container(field, expand=True),
                                                     ui.primary_button("Найти", run)]), status, results])

    def open_marks(self):
        rows = []
        chapters = self.doc["chapters"]

        def where(m):
            c = m.get("chapter", 0)
            return chapters[c]["title"] if 0 <= c < len(chapters) else ""

        for kind, label, icon in (("bookmarks", "Закладки", ft.Icons.BOOKMARK_OUTLINE),
                                  ("highlights", "Выделения", ft.Icons.BORDER_COLOR_OUTLINED),
                                  ("notes", "Заметки", ft.Icons.STICKY_NOTE_2_OUTLINED)):
            marks = self.marks[kind]
            rows.append(ft.Text(f"{label} · {len(marks)}", weight=ft.FontWeight.W_700))
            for m in marks:
                text = m.get("label") or m.get("text") or ""
                if kind == "highlights" and m.get("note"):
                    text += f"\n✎ {m['note']}"
                rows.append(ft.ListTile(
                    leading=ft.Icon(icon, color=ui.PRIMARY), dense=True,
                    title=ft.Text(text, size=13, max_lines=3, overflow=ft.TextOverflow.ELLIPSIS),
                    subtitle=ui.muted(where(m), 11),
                    on_click=lambda e, m=m: self.goto(m.get("chapter", 0), m.get("block", 0)),
                    trailing=ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip="Удалить",
                                           on_click=lambda e, k=kind, i=m["id"]: (self.remove_mark(k, i),
                                                                                  self.open_marks())),
                ))
        return self._sheet("Закладки и заметки", [ft.ListView(rows, expand=True)])

    def open_settings(self):
        s = self.settings

        def choice(key, options):
            return ft.Row([ft.Container(
                ft.Text(label, size=13, weight=ft.FontWeight.W_600,
                        color=ui.PRIMARY if s[key] == value else None),
                padding=ft.Padding(12, 8, 12, 8), border_radius=12, ink=True,
                bgcolor=ft.Colors.with_opacity(0.14, ui.PRIMARY) if s[key] == value else None,
                border=ft.Border.all(1, ui.OUTLINE),
                on_click=lambda e, v=value: (self.set_setting(key, v), self.open_settings()),
            ) for value, label in options], wrap=True, spacing=8, run_spacing=8)

        def slider(key, label, low, high, divisions, fmt):
            text = ui.muted(f"{label}: {fmt(s[key])}", 13)

            def moving(e):
                text.value = f"{label}: {fmt(e.control.value)}"
                ui.update_if_mounted(text)

            return ft.Column([text, ft.Slider(value=s[key], min=low, max=high, divisions=divisions,
                                              active_color=ui.PRIMARY, on_change=moving,
                                              on_change_end=lambda e: self.set_setting(key, e.control.value))],
                             spacing=0)

        controls = ft.Column([
            ui.muted("Тема", 13), choice("theme", [(k, v["label"]) for k, v in THEMES.items()]),
            ui.muted("Шрифт", 13), choice("font", [(k, v[0]) for k, v in FONTS.items()]),
            ui.muted("Режим", 13), choice("mode", list(MODES.items())),
            slider("size", "Размер шрифта", 12, 34, 22, lambda v: f"{int(v)} пт"),
            slider("line", "Межстрочный интервал", 1.1, 2.4, 13, lambda v: f"{float(v):.1f}"),
            slider("width", "Ширина текста", 360, 1100, 37, lambda v: f"{int(v)} пикс."),
        ], spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)
        return self._sheet("Шрифт и тема", [controls])

    def block_menu(self, chapter, block):
        self.timer.touch()
        text = self.doc["chapters"][chapter]["blocks"][block]["text"]
        highlighted = bool(self._marks_at("highlights", chapter, block))
        note_field = ui.field("Заметка к этому абзацу", multiline=True, min_lines=2, max_lines=5, visible=False)
        save_note = ui.primary_button("Сохранить заметку", lambda e: self.add_note(chapter, block, note_field.value),
                                      ft.Icons.SAVE_OUTLINED, visible=False)

        def show_note(e):
            note_field.visible = save_note.visible = True
            ui.update_if_mounted(note_field)
            ui.update_if_mounted(save_note)

        async def copy(e):
            await ft.Clipboard().set(text)
            toast(self, "Текст скопирован")

        colors = ft.Row([ft.Container(width=30, height=30, border_radius=15, bgcolor=hex_color, ink=True,
                                      tooltip=f"Выделить ({name})",
                                      on_click=lambda e, c=name: self.highlight(chapter, block, c))
                         for name, hex_color in HIGHLIGHTS.items()], spacing=10)
        actions = ft.Row([
            ui.quiet_button("Снять выделение" if highlighted else "Выделить",
                            (lambda e: self.remove_highlight(chapter, block)) if highlighted
                            else (lambda e: self.highlight(chapter, block)), ft.Icons.BORDER_COLOR_OUTLINED),
            ui.quiet_button("Заметка", show_note, ft.Icons.STICKY_NOTE_2_OUTLINED),
            ui.quiet_button("Словарь", lambda e: self.open_lookup(text, "define"), ft.Icons.MENU_BOOK_OUTLINED),
            ui.quiet_button("Перевести", lambda e: self.open_lookup(text, "translate"), ft.Icons.TRANSLATE),
            *([ui.quiet_button("Ассистент", lambda e: self.open_assistant(text), ft.Icons.AUTO_AWESOME)]
              if assistant.ready(load()) else []),
            ui.quiet_button("Озвучить", lambda e: self.speak_from(chapter, block), ft.Icons.VOLUME_UP_OUTLINED),
            ui.quiet_button("Копировать", copy, ft.Icons.COPY),
            ui.quiet_button("Закладка", lambda e: (self._with_item(lambda d: reading.add_bookmark(
                d, self.book_id, chapter, block, text[:80])), self._hide_sheet()), ft.Icons.BOOKMARK_ADD_OUTLINED),
        ], wrap=True, spacing=4, run_spacing=4)
        preview = ft.Text(text, size=13, max_lines=4, overflow=ft.TextOverflow.ELLIPSIS, italic=True)
        return self._sheet("Абзац", [preview, colors, actions, note_field, save_note], height=430)

    def open_lookup(self, text, mode="define"):
        words = lookup.words_of(text)
        default_target = "en" if self.lang == "ru" else "ru"
        target = ft.Dropdown(value=default_target, width=170, dense=True, label="Перевести на",
                             options=[ft.DropdownOption(key=k, text=v) for k, v in lookup.TARGETS.items()])
        field = ui.field("Слово", dense=True, on_submit=lambda e: run(field.value))
        result = ft.Column(spacing=6)
        state = {"mode": mode}

        def show(controls):
            result.controls = controls
            ui.update_if_mounted(result)

        def done(answer, error):
            if error is not None:
                message = str(error) if isinstance(error, (FetchError, ValueError)) else "Не удалось получить ответ"
                show([ft.Row([ft.Icon(ft.Icons.ERROR_OUTLINE, color=ft.Colors.ERROR, size=18),
                              ft.Text(message, expand=True, color=ft.Colors.ERROR)])])
                self.lookup_result = {"error": message}
                return
            self.lookup_result = answer
            if state["mode"] == "translate":
                show([ft.Text(answer, size=16, weight=ft.FontWeight.W_600, selectable=True),
                      ui.muted("Перевод: MyMemory", 11)])
            elif not answer:
                show([ui.muted("Значение не найдено. Попробуйте начальную форму слова.", 13)])
            else:
                show([ft.Text(f"{d['pos']}: {d['text']}" if d["pos"] else d["text"], size=13, selectable=True)
                      for d in answer] + [ui.muted("Источник: Викисловарь / Free Dictionary", 11)])

        def run(word, kind=None):
            state["mode"] = kind or state["mode"]
            word = lookup.clean_word(word)
            if not word:
                return
            field.value = word
            ui.update_if_mounted(field)
            self.timer.touch()
            show([ft.ProgressRing(width=20, height=20, stroke_width=2)])
            if state["mode"] == "translate":
                run_bg(self, lookup.translate, done, word, self.lang or "en", target.value or default_target)
            else:
                run_bg(self, lookup.define, done, word, self.lang or "en")

        chips = ft.Row([ft.Container(ft.Text(w, size=13), padding=ft.Padding(10, 5, 10, 5), border_radius=14,
                                     border=ft.Border.all(1, ui.OUTLINE), ink=True,
                                     on_click=lambda e, w=w: run(w)) for w in words],
                       wrap=True, spacing=6, run_spacing=6)
        buttons = ft.Row([ui.quiet_button("Значение", lambda e: run(field.value, "define"), ft.Icons.MENU_BOOK_OUTLINED),
                          ui.quiet_button("Перевод", lambda e: run(field.value, "translate"), ft.Icons.TRANSLATE),
                          target], wrap=True, spacing=6)
        self.lookup_run = run
        return self._sheet("Словарь и перевод" if mode == "define" else "Перевод слова",
                           [ui.muted("Нажмите на слово или введите своё", 12),
                            ft.Column([chips], scroll=ft.ScrollMode.AUTO, height=110), field, buttons,
                            ft.Column([result], scroll=ft.ScrollMode.AUTO, expand=True)])

    def open_assistant(self, paragraph=""):
        chapter = self.doc["chapters"][self.chapter]
        name = chapter.get("title") or f"часть {self.chapter + 1}"
        materials = [{"label": "Этот абзац", "title": self.title, "text": paragraph, "outside": True},
                     {"label": "Эта глава", "title": f"{self.title}, {name}", "outside": True,
                      "text": "\n".join(b.get("text") or "" for b in chapter["blocks"] if b["t"] != "img")}]
        self._hide_sheet()
        return open_assistant(self, materials, ("explain", "summary", "ideas", "questions"),
                              lambda data, label, text: assistant.keep_answer(data, "", self.book_id, label, text))

    def speak_from(self, chapter, block):
        blocks = self.doc["chapters"][chapter]["blocks"][block:]
        text, size = [], 0
        for b in blocks:
            if b["t"] == "img":
                continue
            text.append(b["text"])
            size += len(b["text"])
            if size > 3000:
                break
        self._hide_sheet()
        if tts.speak("\n".join(text), self.lang):
            self.timer.touch()
            toast(self, "Читаю вслух. Остановить — в меню «⋮».")
            return True
        toast(self, "Озвучка недоступна: в системе не найден голос (macOS say, Windows Speech, "
                    "Linux espeak/spd-say)", ok=False)
        return False

    def _menu_items(self):
        items = [
            ft.PopupMenuItem(content="Поиск в книге", icon=ft.Icons.SEARCH, on_click=lambda e: self.open_search()),
            ft.PopupMenuItem(content="Закладки и заметки", icon=ft.Icons.BOOKMARKS_OUTLINED,
                             on_click=lambda e: self.open_marks()),
            ft.PopupMenuItem(content="Читать вслух с этой страницы", icon=ft.Icons.VOLUME_UP_OUTLINED,
                             on_click=lambda e: self.speak_from(self.chapter, self.block)),
            ft.PopupMenuItem(content="Остановить озвучку", icon=ft.Icons.STOP_CIRCLE_OUTLINED,
                             on_click=lambda e: tts.stop()),
            ft.PopupMenuItem(content="Полный экран", icon=ft.Icons.FULLSCREEN,
                             on_click=lambda e: self.toggle_fullscreen()),
            ft.PopupMenuItem(content="Отметить прочитанной", icon=ft.Icons.CHECK_CIRCLE_OUTLINE,
                             on_click=lambda e: self.mark_finished()),
        ]
        if assistant.ready(load()):
            items.insert(2, ft.PopupMenuItem(content="Спросить ассистента", icon=ft.Icons.AUTO_AWESOME,
                                             on_click=lambda e: self.open_assistant()))
        if self.doc.get("kind") == "pdf" and self.path:
            items.append(ft.PopupMenuItem(content="Открыть в системном просмотрщике", icon=ft.Icons.OPEN_IN_NEW,
                                          on_click=lambda e: open_with_system(self.path)))
        return items
