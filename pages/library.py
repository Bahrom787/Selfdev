"""«Библиотека»: the e-library of SelfDev (desktop and mobile, Flet).

Tabs: «Обзор» (continue reading, goal, book of the day, recommendations),
«Каталог» (search across six free sources), «Моя полка» (shelves, files,
collections, history, the old manual list), «Конспекты» and «Поиск»
(pages/library_notes.py) and «Статистика»
(time, goal, streak, calendar, reminder and interests). Network and file work
runs in worker threads so the window never freezes.
"""

import asyncio
import hashlib
import os
import random
from datetime import datetime

import flet as ft

try:  # desktop notifications; not available in the browser build
    from plyer import notification
except Exception:  # pragma: no cover - depends on the platform
    notification = None

import ui
from library import catalog, files, formats, net, reading, recommend
from library import categories as cats
from pages.books import BooksPage
from pages.library_ui import (
    authors_text, book_card, book_row, close_dialog, cover, launch, open_with_system, page_of,
    pill, rights_badge, run_bg, shelf_strip, show_dialog, skeleton_card, toast,
)
from pages.library_assistant import AssistantSettings
from pages.library_notes import LibraryNotes
from pages.reader import ReaderView
from storage import load, save

TABS = [("overview", "Обзор", ft.Icons.AUTO_AWESOME_OUTLINED), ("catalog", "Каталог", ft.Icons.TRAVEL_EXPLORE),
        ("shelf", "Моя полка", ft.Icons.SHELVES), ("conspects", "Конспекты", ft.Icons.EDIT_NOTE),
        ("search", "Поиск", ft.Icons.SEARCH), ("stats", "Статистика", ft.Icons.INSIGHTS)]
SHELF_SECTIONS = [
    ("continue", "Продолжить чтение"), ("reading", "Читаю сейчас"), ("want", "Хочу прочитать"),
    ("read", "Прочитанные"), ("favorites", "Избранное"), ("downloaded", "Скачанные"),
    ("collections", "Мои коллекции"), ("history", "История чтения"), ("nofile", "Без файла"),
]
AGES = {"adult": "Взрослый", "teen": "Подросток", "kids": "Детский"}


def _pypdf_available():
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


class LibraryPage(LibraryNotes, ft.Column):
    def __init__(self, on_immersive=None, on_reminder=None, use_desktop_notifications=False):
        super().__init__(expand=True, spacing=0)
        self.on_immersive = on_immersive
        self.on_reminder = on_reminder
        self.use_desktop_notifications = use_desktop_notifications
        self.tab = "overview"
        self.shelf = "continue"
        self.reader = None
        self.dialog = None
        self.docs = {}
        self._reminded = None
        self.overview = {"loaded": False, "loading": False, "interest": [],
                         "interest_cat": None, "recommended": [], "book_of_day": None, "errors": {}}
        self.books_page = BooksPage()
        self.init_notes()

        # Catalog state survives tab switches.
        data = load()
        p = reading.prefs(data)
        self.query = ""
        self.category = None
        self.cat_lang = ""
        self.cat_access = ""
        self.cat_sources = [s for s in p.get("sources") or catalog.SOURCES if s in catalog.SOURCES] or list(catalog.SOURCES)
        self.results = []
        self.cat_page = 1
        self.more = {}
        self.cat_errors = {}
        self.cat_loading = False
        self.cat_loaded = False
        self._search_token = 0
        self._debounce = 0
        self._build_catalog_controls()

        self.busy_text = ft.Text(size=13, expand=True)
        self.busy = ft.Container(ft.Row([ft.ProgressRing(width=18, height=18, stroke_width=2), self.busy_text],
                                        spacing=10), padding=ft.Padding(14, 10, 14, 10), border_radius=12,
                                 bgcolor=ft.Colors.with_opacity(0.10, ui.PRIMARY), visible=False)
        self.tab_row = ft.Row(spacing=8, scroll=ft.ScrollMode.HIDDEN)
        self.body = ft.Container(expand=True)
        self.main = ft.Column([
            ui.heading("Библиотека", "Тысячи свободных книг — читай прямо в SelfDev"),
            self.tab_row, self.busy, self.body,
        ], expand=True, spacing=12)
        self.controls = [self.main]
        if reading.reconcile_downloads(data, files.exists):
            save(data)
        self.show_tab("overview")

    # ------------------------------------------------------------ plumbing
    def did_mount(self):
        if not self.overview["loaded"]:
            self.load_overview(auto=True)

    def mounted(self):
        return page_of(self) is not None

    def refresh(self):
        if self.reader is None:
            self.show_tab(self.tab)

    def on_leave(self):
        self.save_conspect()
        if self.reader is not None:
            self.reader.set_visible(False)

    def on_enter(self):
        if self.reader is not None:
            self.reader.set_visible(True)

    def set_busy(self, text=None):
        self.busy.visible = bool(text)
        self.busy_text.value = text or ""
        ui.update_if_mounted(self.busy)

    def pick_tab(self, tab):
        self.leave_conspect()
        self.conspect_id = None  # a press on the tab opens the list, not the last conspect
        self.show_tab(tab)

    def show_tab(self, tab):
        self.leave_conspect()
        self.tab = tab
        self.tab_row.controls = [pill(label, tab == key, lambda e, k=key: self.pick_tab(k), icon)
                                 for key, label, icon in TABS]
        self.body.content = self._builder(tab)()
        ui.update_if_mounted(self)
        if tab == "catalog" and not self.cat_loaded and not self.cat_loading and self.mounted():
            self.run_search()
        if tab == "overview" and not self.overview["loaded"] and not self.overview["loading"] and self.mounted():
            self.load_overview(auto=True)

    def _builder(self, tab):
        return {"overview": self.build_overview, "catalog": self.build_catalog, "shelf": self.build_shelf,
                "conspects": self.build_conspects, "search": self.build_search, "stats": self.build_stats}[tab]

    def _rebuild(self):
        if self.reader is None:
            self.body.content = self._builder(self.tab)()
            ui.update_if_mounted(self.body)

    # ------------------------------------------------------------- overview
    def load_overview(self, auto=False):
        """Fetch books on the reader's main interest, then recommendations and the book of the day."""
        if auto and not self.mounted():
            return
        if self.overview["loading"]:
            return
        self.overview["loading"] = True
        data = load()
        p = reading.prefs(data)
        languages = p.get("languages") or []
        top = recommend.top_categories(recommend.profile(data)) or (p.get("categories") or [])[:1] or ["self_dev"]
        interest_cat = top[0]

        def work():
            answers = {"interest": catalog.search("", 1, [interest_cat], languages,
                                                  [s for s in ("gutenberg", "openlibrary") if s in self.cat_sources]
                                                  or ["gutenberg"])}
            return answers

        def done(answers, error):
            self.overview["loading"] = False
            self.overview["loaded"] = True
            if error is not None:
                self.overview["errors"] = {"all": str(error)}
            else:
                self.apply_overview(answers, interest_cat)
            if self.tab == "overview":
                self._rebuild()

        if self.tab == "overview":
            self._rebuild()
        run_bg(self, work, done)

    def apply_overview(self, answers, interest_cat):
        data = load()
        errors = {}
        for key, answer in answers.items():
            for source, message in answer.get("errors", {}).items():
                errors[f"{key}:{source}"] = f"{catalog.SOURCE_LABELS.get(source, source)}: {message}"
        visible = lambda items: [r for r in items if recommend.age_ok(r, reading.prefs(data)["age"])]  # noqa: E731
        self.overview.update({
            "interest": visible(answers["interest"]["items"])[:20],
            "interest_cat": interest_cat, "errors": errors,
        })
        pool = answers["interest"]["items"]
        self.overview["recommended"] = recommend.recommend(data, pool, 16)
        book, changed = recommend.book_of_day(data, recommend.filter_allowed(data, pool))
        self.overview["book_of_day"] = book
        if changed:
            save(data)

    def _section(self, title, records, loading, empty_text, icon=None):
        head = ft.Row([ft.Text(title, size=17, weight=ft.FontWeight.W_700, expand=True)])
        if icon:
            head.controls.insert(0, ft.Icon(icon, color=ui.PRIMARY, size=20))
        if loading:
            strip = shelf_strip([], self.open_book, loading=True)
        elif records:
            strip = shelf_strip(records, self.open_book)
        else:
            strip = ui.muted(empty_text, 13)
        return ft.Column([head, strip], spacing=10)

    def build_overview(self):
        data = load()
        st = reading.stats(data)
        loading = self.overview["loading"]
        goal_ratio = min(1.0, st["today"] / st["goal"]) if st["goal"] else 0
        continue_items = reading.shelf_items(data, "continue")[:12]
        goal_card = ui.card(ft.Column([
            ft.Row([ft.Icon(ft.Icons.LOCAL_LIBRARY_OUTLINED, color=ui.PRIMARY),
                    ft.Text("Чтение сегодня", size=17, weight=ft.FontWeight.W_700, expand=True),
                    ui.chip(f"Серия: {st['streak']}", ui.ACCENT if st["streak"] else ui.MUTED)],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Text(f"{reading.format_duration(st['today'])} из {reading.format_duration(st['goal'])}",
                    size=24, weight=ft.FontWeight.W_800),
            ft.ProgressBar(value=goal_ratio, color=ui.PRIMARY, bar_height=8, border_radius=4,
                           bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY)),
            ui.muted("Цель выполнена — так держать!" if goal_ratio >= 1
                     else "Время считается, только пока вы действительно читаете.", 12),
            ft.Row([
                ui.primary_button("Продолжить", lambda e: self.read(continue_items[0]), ft.Icons.PLAY_ARROW_ROUNDED)
                if continue_items else ui.primary_button("Найти книгу", lambda e: self.show_tab("catalog"),
                                                         ft.Icons.SEARCH),
                ui.quiet_button("Случайная книга", lambda e: self.random_book(), ft.Icons.CASINO_OUTLINED),
            ], wrap=True, spacing=8),
        ], spacing=10), col={"xs": 12, "md": 6})

        book = self.overview.get("book_of_day")
        stored = reading.lib(data).get("book_of_day")
        if book is None and isinstance(stored, dict) and stored.get("date") == reading.today().isoformat():
            book = stored.get("book")
        if book:
            day_card = ui.card(ft.Row([
                ft.Container(cover(book, 92, 136), on_click=lambda e: self.open_book(book)),
                ft.Column([
                    ui.chip("Книга дня", ui.ACCENT),
                    ft.Text(book["title"], size=17, weight=ft.FontWeight.W_700, max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS),
                    ui.muted(authors_text(book), 12, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ui.muted(book.get("description") or "", 12, max_lines=3, overflow=ft.TextOverflow.ELLIPSIS),
                    ui.quiet_button("Подробнее", lambda e: self.open_book(book), ft.Icons.ARROW_FORWARD),
                ], spacing=6, expand=True),
            ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.START), col={"xs": 12, "md": 6},
                interactive=True)
        else:
            day_card = ui.card(ft.Column([
                ui.chip("Книга дня", ui.ACCENT),
                ft.Row([ft.ProgressRing(width=18, height=18, stroke_width=2), ui.muted("Подбираю книгу…", 13)])
                if loading else ui.muted("Книга дня появится, когда загрузится каталог.", 13),
            ], spacing=10), col={"xs": 12, "md": 6})

        sections = [ft.ResponsiveRow([goal_card, day_card], run_spacing=ui.GAP, spacing=ui.GAP)]
        if continue_items:
            sections.append(ft.Column([
                ft.Text("Продолжить чтение", size=17, weight=ft.FontWeight.W_700),
                shelf_strip(continue_items, self.read, progress=lambda r: r.get("progress") or 0),
            ], spacing=10))
        interest = self.overview.get("interest_cat")
        sections += [
            self._section("Рекомендовано для тебя", self.overview["recommended"], loading,
                          "Добавь интересы во вкладке «Статистика» или прочитай пару книг — подборка станет точнее.",
                          ft.Icons.AUTO_AWESOME),
            self._section(f"По твоим интересам · {cats.label(interest)}" if interest else "По твоим интересам",
                          self.overview["interest"], loading, "Выбери интересы во вкладке «Статистика»."),
        ]
        if self.overview["errors"]:
            sections.append(self._errors_note(self.overview["errors"].values()))
        sections.append(ft.Row([ui.quiet_button("Обновить подборки", lambda e: self.reload_overview(), ft.Icons.REFRESH),
                                ui.quiet_button("Настроить интересы", lambda e: self.show_tab("stats"),
                                                ft.Icons.TUNE)], wrap=True))
        return ft.Column(sections, spacing=22, scroll=ft.ScrollMode.AUTO, expand=True)

    def reload_overview(self):
        self.overview["loaded"] = False
        self.load_overview()

    def _errors_note(self, messages):
        messages = list(dict.fromkeys(messages))
        return ft.Container(ft.Row([
            ft.Icon(ft.Icons.CLOUD_OFF_OUTLINED, color=ui.MUTED, size=18),
            ft.Column([ui.muted(m, 12) for m in messages[:6]], spacing=2, expand=True),
        ], vertical_alignment=ft.CrossAxisAlignment.START), padding=12, border_radius=12,
            border=ft.Border.all(1, ui.OUTLINE))

    def random_book(self):
        data = load()
        languages = reading.prefs(data).get("languages") or []
        page_no = random.randint(1, 15)
        self.set_busy("Ищу случайную книгу…")

        def done(answer, error):
            self.set_busy()
            if error is not None:
                toast(self, f"Не удалось: {error}", ok=False)
                return
            pool = recommend.filter_allowed(load(), [r for r in answer["items"] if r["access"] == "full"])
            if not pool:
                message = next(iter(answer["errors"].values()), "Ничего не нашлось, попробуйте ещё раз")
                toast(self, message, ok=False)
                return
            self.open_book(random.choice(pool))

        run_bg(self, catalog.popular, done, languages, page_no)

    # -------------------------------------------------------------- catalog
    def _build_catalog_controls(self):
        self.search_field = ui.field("Название, автор или тема", prefix_icon=ft.Icons.SEARCH, expand=True,
                                     on_change=self._query_changed, on_submit=lambda e: self.run_search())
        self.filters_visible = False
        self.grid = ft.GridView(expand=True, max_extent=176, child_aspect_ratio=0.5, spacing=12, run_spacing=12,
                                on_scroll=self._grid_scrolled, scroll_interval=300)
        self.cat_status = ui.muted("", 12)
        self.cat_empty = ft.Container(visible=False)

    def _query_changed(self, e):
        self.query = self.search_field.value or ""
        self._debounce += 1
        token = self._debounce
        page = page_of(self)
        if page is None:
            return

        async def later():
            await asyncio.sleep(0.4)
            if token == self._debounce:
                self.run_search()

        page.run_task(later)

    def set_category(self, cid):
        self.category = None if cid == self.category else cid
        self._rebuild()
        self.run_search()

    def _set_filter(self, key, value):
        setattr(self, key, value or "")
        if key == "cat_access":
            self.render_grid()
        else:
            self.run_search()

    def toggle_source(self, source):
        if source in self.cat_sources:
            if len(self.cat_sources) == 1:
                toast(self, "Нужен хотя бы один источник", ok=False)
                return
            self.cat_sources.remove(source)
        else:
            self.cat_sources.append(source)
        data = load()
        reading.prefs(data)["sources"] = [s for s in catalog.SOURCES if s in self.cat_sources]
        save(data)
        self._rebuild()
        self.run_search()

    def toggle_filters(self):
        self.filters_visible = not self.filters_visible
        self._rebuild()

    def build_catalog(self):
        self.search_field.value = self.query
        categories_row = ft.Row(
            [pill("Все", self.category is None, lambda e: self.set_category(None))]
            + [pill(f"{c['icon']} {c['label']}", self.category == c["id"],
                    lambda e, cid=c["id"]: self.set_category(cid)) for c in cats.CATEGORIES],
            scroll=ft.ScrollMode.AUTO, spacing=8)
        lang = ft.Dropdown(label="Язык", value=self.cat_lang or "all", width=190, dense=True,
                           options=[ft.DropdownOption(key="all", text="Все языки")]
                           + [ft.DropdownOption(key=k, text=v) for k, v in catalog.LANGUAGE_LABELS.items()],
                           on_select=lambda e: self._set_filter("cat_lang", "" if e.control.value == "all"
                                                                else e.control.value))
        access = ft.Dropdown(label="Права", value=self.cat_access or "all", width=250, dense=True,
                             options=[ft.DropdownOption(key="all", text="Все открытые книги")]
                             + [ft.DropdownOption(key=k, text=v) for k, v in catalog.RIGHTS_GROUPS.items()],
                             on_select=lambda e: self._set_filter("cat_access", "" if e.control.value == "all"
                                                                  else e.control.value))
        sources = ft.Row([pill(catalog.SOURCE_LABELS[s], s in self.cat_sources,
                               lambda e, s=s: self.toggle_source(s)) for s in catalog.SOURCES],
                         wrap=True, spacing=8, run_spacing=8)
        filters = ft.Container(ft.Column([ft.Row([lang, access], wrap=True, spacing=10, run_spacing=10),
                                          ui.muted("Источники", 12), sources], spacing=8),
                               visible=self.filters_visible, padding=12, border_radius=ui.RADIUS,
                               border=ft.Border.all(1, ui.OUTLINE))
        filter_button = ft.IconButton(ft.Icons.TUNE, tooltip="Фильтры: язык, права, источники",
                                      on_click=lambda e: self.toggle_filters(),
                                      icon_color=ui.PRIMARY if self.filters_visible else ui.MUTED)
        self.render_grid(update=False)
        return ft.Column([
            ft.Row([self.search_field, filter_button], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            categories_row, filters, self.cat_status, self.cat_empty, self.grid,
        ], spacing=10, expand=True)

    def displayed(self):
        data = load()
        age = reading.prefs(data).get("age", "adult")
        items = self.results
        if self.cat_access:
            items = [r for r in items if (catalog.rights_of(r) or {}).get("group") == self.cat_access]
        if age != "adult":
            items = [r for r in items if recommend.age_ok(r, age)]
        return items

    def render_grid(self, update=True):
        items = self.displayed()
        controls = [book_card(r, self.open_book) for r in items]
        has_more = any(self.more.values())
        if self.cat_loading and not self.results:
            controls = [skeleton_card() for _ in range(8)]
        elif self.cat_loading:
            controls += [skeleton_card() for _ in range(2)]
        elif has_more and items:
            controls.append(ui.card(ft.Column([
                ft.Icon(ft.Icons.EXPAND_MORE, color=ui.PRIMARY, size=30),
                ft.Text("Показать ещё", weight=ft.FontWeight.W_700, color=ui.PRIMARY),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER),
                on_click=lambda e: self.load_more(), interactive=True))
        self.grid.controls = controls
        parts = []
        if self.results:
            parts.append(f"Найдено книг: {len(items)}" + ("+" if has_more else ""))
        for source, message in self.cat_errors.items():
            parts.append(f"⚠ {catalog.SOURCE_LABELS.get(source, source)}: {message}")
        self.cat_status.value = "\n".join(parts)
        self.cat_status.visible = bool(parts)
        empty = not self.cat_loading and not items and self.cat_loaded
        self.cat_empty.visible = empty
        if empty:
            text = ("Ничего не нашлось. Попробуйте другой запрос, язык или источник."
                    if self.results or self.query or self.category else "Каталог пуст: проверьте интернет.")
            self.cat_empty.content = ui.empty_state(ft.Icons.SEARCH_OFF, text)
        if update:
            for control in (self.grid, self.cat_status, self.cat_empty):
                ui.update_if_mounted(control)

    def run_search(self, more=False):
        """Search the chosen sources (first page, or the next page of those that have more)."""
        self._search_token += 1
        token = self._search_token
        if not more:
            self.results, self.cat_page, self.more, self.cat_errors = [], 1, {}, {}
            sources = list(self.cat_sources)
        else:
            self.cat_page += 1
            sources = [s for s, has in self.more.items() if has]
            if not sources:
                return
        self.cat_loading = True
        self.render_grid()
        page_no = self.cat_page
        query, category = self.query.strip(), self.category
        languages = [self.cat_lang] if self.cat_lang else []

        def done(answer, error):
            if token != self._search_token:
                return  # a newer search started meanwhile
            self.cat_loading = False
            self.cat_loaded = True
            if error is not None:
                self.cat_errors = {"all": str(error)}
            else:
                self.results = catalog.merge(self.results + answer["items"])
                for source in sources:
                    self.more[source] = answer["more"].get(source, False)
                self.cat_errors.update(answer["errors"])
            self.render_grid()

        run_bg(self, catalog.search, done, query, page_no, [category] if category else [], languages, sources)

    def load_more(self):
        if not self.cat_loading and any(self.more.values()):
            self.run_search(more=True)

    def _grid_scrolled(self, e):
        try:
            near_end = e.max_scroll_extent and e.pixels >= e.max_scroll_extent - 600
        except (AttributeError, TypeError):
            return
        if near_end:
            self.load_more()

    # ---------------------------------------------------------- book detail
    def _record(self, rec):
        """The library item when the book is already there (personal state), else the catalog record."""
        item = reading.get_item(load(), rec["id"])
        return item if item is not None else rec

    def open_book(self, rec):
        rec = self._record(rec)
        content = self._detail_content(rec)
        self.dialog = ft.AlertDialog(content=ft.Container(content, width=600), scrollable=True,
                                     actions=[ui.quiet_button("Закрыть", lambda e: self.close_detail())],
                                     content_padding=ft.Padding(20, 20, 20, 8))
        self.dialog_book = rec
        show_dialog(self, self.dialog)
        return self.dialog

    def close_detail(self):
        if self.dialog is not None:
            self.dialog = None
            close_dialog(self)

    def _refresh_detail(self):
        if self.dialog is not None and getattr(self, "dialog_book", None):
            rec = self._record(self.dialog_book)
            self.dialog_book = rec
            self.dialog.content = ft.Container(self._detail_content(rec), width=600)
            ui.update_if_mounted(self.dialog)

    def _detail_content(self, rec):
        data = load()
        item = reading.get_item(data, rec["id"])
        owned = item is not None
        readable = rec.get("local") or catalog.is_readable(rec) or files.find(rec["id"]) is not None
        downloadable = not rec.get("local") and rec.get("access") == "full" and bool(rec.get("formats"))
        meta = [rights_badge(rec),
                ui.chip(catalog.SOURCE_LABELS.get(rec.get("source"), rec.get("source") or ""), ui.MUTED)]
        if rec.get("lang"):
            meta.append(ui.chip(catalog.LANGUAGE_LABELS.get(rec["lang"], rec["lang"].upper()), ui.MUTED))
        if rec.get("year"):
            meta.append(ui.chip(str(rec["year"]), ui.MUTED))
        if rec.get("formats"):
            meta.append(ui.chip(" · ".join(k.upper() for k in rec["formats"]), ui.MUTED))
        if rec.get("mature"):
            meta.append(ui.chip("18+", ft.Colors.ERROR))
        if item and item.get("downloaded"):
            meta.append(ui.chip("Скачана", ui.PRIMARY))

        if readable:
            read_button = ui.primary_button("Читать", lambda e: (self.close_detail(), self.read(rec)),
                                            ft.Icons.MENU_BOOK)
        elif rec.get("access") == "borrow":
            read_button = ui.primary_button("Взять на время на сайте", lambda e: launch(self, rec.get("read_url")
                                                                                         or rec.get("source_url")),
                                            ft.Icons.OPEN_IN_NEW)
        elif rec.get("access") == "partial":
            read_button = ui.primary_button("Читать фрагмент на сайте", lambda e: launch(self, rec.get("read_url")
                                                                                          or rec.get("source_url")),
                                            ft.Icons.OPEN_IN_NEW)
        else:
            read_button = ui.secondary_button("Недоступна для чтения", None, ft.Icons.BLOCK, disabled=True)
        shelf = (item or {}).get("shelf", "")
        shelf_menu = ft.PopupMenuButton(
            content=ft.Container(ft.Row([ft.Icon(ft.Icons.BOOKMARK_ADD_OUTLINED, color=ui.PRIMARY, size=18),
                                         ft.Text(reading.SHELVES.get(shelf, "На полку"), color=ui.PRIMARY,
                                                 weight=ft.FontWeight.W_600)], spacing=6, tight=True),
                                 padding=ft.Padding(12, 10, 12, 10)),
            items=[ft.PopupMenuItem(content=label, checked=shelf == key,
                                    on_click=lambda e, k=key: self.set_shelf(rec, k))
                   for key, label in reading.SHELVES.items()]
            + ([ft.PopupMenuItem(content="Убрать с полки", on_click=lambda e: self.set_shelf(rec, ""))] if shelf else []),
            tooltip="Полка",
        )
        collections = reading.lib(data)["collections"]
        in_cols = set((item or {}).get("collections") or [])
        collection_menu = ft.PopupMenuButton(
            content=ft.Container(ft.Row([ft.Icon(ft.Icons.COLLECTIONS_BOOKMARK_OUTLINED, color=ui.PRIMARY, size=18),
                                         ft.Text("В коллекцию", color=ui.PRIMARY, weight=ft.FontWeight.W_600)],
                                        spacing=6, tight=True), padding=ft.Padding(12, 10, 12, 10)),
            items=[ft.PopupMenuItem(content=c["name"], checked=c["id"] in in_cols,
                                    on_click=lambda e, cid=c["id"]: self.toggle_collection(rec, cid))
                   for c in collections] + [ft.PopupMenuItem(content="Новая коллекция…", icon=ft.Icons.ADD,
                                                             on_click=lambda e: self.ask_collection_name(rec))],
            tooltip="Коллекции",
        )
        favorite = bool((item or {}).get("favorite"))
        actions = [read_button, shelf_menu, collection_menu,
                   ui.quiet_button("В избранном" if favorite else "В избранное", lambda e: self.toggle_favorite(rec),
                                   ft.Icons.FAVORITE if favorite else ft.Icons.FAVORITE_BORDER)]
        if downloadable and not (item and item.get("downloaded")):
            actions.append(ui.quiet_button("Скачать для офлайн", lambda e: self.download(rec), ft.Icons.DOWNLOAD))
        if rec.get("source_url"):
            actions.append(ui.quiet_button("Открыть на сайте источника", lambda e: launch(self, rec["source_url"]),
                                           ft.Icons.OPEN_IN_NEW))
        if owned:
            actions.append(ui.quiet_button("Удалить из библиотеки", lambda e: self.remove_book(rec),
                                           ft.Icons.DELETE_OUTLINE, danger=True))
        extra = []
        if item and item.get("progress"):
            extra.append(ft.Row([ft.ProgressBar(value=item["progress"], color=ui.PRIMARY, bar_height=6,
                                                border_radius=3, expand=True),
                                 ui.muted(f"{round(item['progress'] * 100)}% · "
                                          f"{reading.format_duration(item.get('seconds'))}", 12)], spacing=8))
        if rec.get("categories"):
            extra.append(ft.Row([ui.chip(cats.label(c), ui.PRIMARY) for c in rec["categories"][:6]], wrap=True,
                                spacing=6, run_spacing=6))
        extra.append(ft.Text(rec.get("description") or "Описания нет.", size=14, selectable=True))
        others = [s for s in rec.get("sources") or [] if s.get("source") != rec.get("source")]
        if others:
            extra.append(ui.muted("Также есть в: " + ", ".join(
                f"{catalog.SOURCE_LABELS.get(s['source'], s['source'])} ({catalog.access_label(s.get('access'))})"
                for s in others), 12))
        rights = None if rec.get("local") else catalog.rights_of(rec)
        if rights:
            extra.append(ui.muted(rights["note"], 12))
            if rights.get("url"):
                extra.append(ui.quiet_button("Текст лицензии", lambda e: launch(self, rights["url"]), ft.Icons.OPEN_IN_NEW))
        if rec.get("access") in ("borrow", "partial", "none") and not rec.get("local"):
            extra.append(ui.muted("Книга защищена правами: читать её можно только на сайте источника на его условиях.",
                                  12))
        return ft.Column([
            ft.Row([cover(rec, 112, 166),
                    ft.Column([ft.Text(rec.get("title", ""), size=20, weight=ft.FontWeight.W_800, selectable=True),
                               ui.muted(authors_text(rec), 14),
                               ft.Row(meta, wrap=True, spacing=6, run_spacing=6)], spacing=8, expand=True)],
                   spacing=16, vertical_alignment=ft.CrossAxisAlignment.START, wrap=False),
            *extra,
            ft.Row(actions, wrap=True, spacing=6, run_spacing=6),
        ], spacing=14, tight=True)

    # ------------------------------------------------------------- actions
    def _change(self, rec, change, message=None):
        data = load()
        if reading.get_item(data, rec["id"]) is None:
            reading.add_to_library(data, rec, "")
        result = change(data)
        save(data)
        if message:
            toast(self, message)
        self._refresh_detail()
        self._rebuild()
        return result

    def set_shelf(self, rec, shelf):
        def change(data):
            reading.set_shelf(data, rec["id"], shelf)
            return reading.unlock_achievements(data)
        new = self._change(rec, change, f"«{rec['title']}»: {reading.SHELVES.get(shelf, 'без полки')}")
        if new:
            toast(self, "Новое достижение: " + ", ".join(new))

    def toggle_favorite(self, rec):
        return self._change(rec, lambda data: reading.toggle_favorite(data, rec["id"]))

    def toggle_collection(self, rec, cid):
        def change(data):
            item = reading.get_item(data, rec["id"])
            if cid in item.get("collections", []):
                reading.remove_from_collection(data, rec["id"], cid)
            else:
                reading.add_to_collection(data, rec["id"], cid)
        self._change(rec, change)

    def ask_collection_name(self, rec=None, collection=None):
        field = ui.field("Название коллекции", value=(collection or {}).get("name", ""), autofocus=True)

        def submit(e=None):
            try:
                if collection:
                    data = load()
                    reading.rename_collection(data, collection["id"], field.value)
                    save(data)
                else:
                    self.create_collection(field.value, rec)
            except ValueError as error:
                field.error = str(error)
                ui.update_if_mounted(field)
                return
            close_dialog(self)
            self._refresh_detail()
            self._rebuild()

        field.on_submit = submit
        dialog = ft.AlertDialog(title=ft.Text("Переименовать коллекцию" if collection else "Новая коллекция"),
                                content=field, actions=[ui.quiet_button("Отмена", lambda e: close_dialog(self)),
                                                        ui.primary_button("Сохранить", submit)])
        self.name_dialog = dialog
        self.name_submit = submit
        self.name_field = field
        show_dialog(self, dialog)

    def create_collection(self, name, rec=None):
        data = load()
        collection = reading.create_collection(data, name)
        if rec is not None:
            if reading.get_item(data, rec["id"]) is None:
                reading.add_to_library(data, rec, "")
            reading.add_to_collection(data, rec["id"], collection["id"])
        save(data)
        return collection

    def delete_collection(self, cid):
        data = load()
        reading.delete_collection(data, cid)
        save(data)
        self._rebuild()

    def remove_book(self, rec):
        data = load()
        reading.remove_item(data, rec["id"])
        save(data)
        files.delete(rec["id"])
        self.docs.pop(rec["id"], None)
        self.close_detail()
        toast(self, f"«{rec['title']}» удалена из библиотеки")
        self._rebuild()

    def delete_file(self, book_id):
        files.delete(book_id, cache=False)
        data = load()
        item = reading.get_item(data, book_id)
        if item is not None:
            item["downloaded"] = None
            save(data)
        self._rebuild()

    def clear_cache(self):
        files.clear_book_cache()
        net.clear_cache()
        toast(self, "Кэш очищен")
        self._rebuild()

    # ------------------------------------------------------- files, reading
    def _formats_to_try(self, rec):
        order = ["html", "epub", "txt", "fb2", "pdf"] if rec.get("source") in catalog.WIKI else catalog.FORMATS
        available = rec.get("formats") or {}
        out = [k for k in order if available.get(k)]
        if not _pypdf_available():
            out = [k for k in out if k != "pdf"]
        return out

    def fetch_file(self, rec):
        """Download the first format that works. Returns (bytes, stored format)."""
        last = None
        for kind in self._formats_to_try(rec):
            try:
                if kind == "html" and rec.get("source") in catalog.WIKI:
                    data = catalog.fetch_wiki(rec)
                else:
                    data = files.download(rec["formats"][kind])
                return data, formats.file_kind(data)
            except (net.FetchError, formats.BookFormatError) as error:
                last = error
        if last is not None:
            raise last
        raise formats.BookFormatError("У этой книги нет файла, который можно открыть в приложении")

    def prepare(self, rec):
        """Get the file (on device, in cache or from the source) and parse it. Runs off the UI thread."""
        stored = files.read(rec["id"])
        if stored is not None:
            raw, _fmt, path = stored
        elif rec.get("local"):
            raise formats.BookFormatError("Файл этой книги не найден на устройстве. Загрузите его снова "
                                          "(«Моя полка» → «Загрузить книгу»).")
        else:
            raw, fmt = self.fetch_file(rec)
            path = files.save(rec["id"], fmt, raw, cache=True)
        doc = self.docs.get(rec["id"])
        if doc is None:
            try:
                doc = formats.parse_document(raw, os.path.basename(path))
            except formats.BookFormatError as error:
                error.path = path
                raise
            if len(self.docs) > 3:
                self.docs.pop(next(iter(self.docs)))
            self.docs[rec["id"]] = doc
        return doc, path

    def read(self, rec):
        """Open a book in the reader (downloading it first when needed)."""
        self.save_conspect()
        if self.reader is not None:
            return
        data = load()
        if reading.get_item(data, rec["id"]) is None:
            reading.add_to_library(data, rec, "reading")
            save(data)
        rec = reading.get_item(data, rec["id"])
        if not (rec.get("local") or catalog.is_readable(rec) or files.find(rec["id"])):
            launch(self, rec.get("read_url") or rec.get("source_url"))
            toast(self, "Эта книга читается только на сайте источника — открываю его")
            return
        self.set_busy(f"Открываю «{rec['title']}»…")

        def done(result, error):
            self.set_busy()
            if error is not None:
                path = getattr(error, "path", None)
                message = str(error) if isinstance(error, (net.FetchError, formats.BookFormatError)) else \
                    f"Не удалось открыть книгу: {error}"
                if path and path.endswith(".pdf") and open_with_system(path):
                    message += " PDF открыт в системном просмотрщике."
                toast(self, message, ok=False)
                self.last_error = message
                return
            doc, path = result
            self.open_reader(doc, rec["id"], path)

        run_bg(self, self.prepare, done, rec)

    def open_reader(self, doc, book_id, path=None):
        self.close_detail()
        self.reader = ReaderView(doc, book_id, on_close=self._reader_closed, path=path)
        self.controls = [self.reader]
        if self.on_immersive:
            self.on_immersive(True)
        ui.update_if_mounted(self)
        return self.reader

    def _reader_closed(self, result):
        self.reader = None
        self.controls = [self.main]
        if self.on_immersive:
            self.on_immersive(False)
        self.show_tab(self.tab)
        seconds = (result or {}).get("seconds") or 0
        parts = []
        if seconds:
            parts.append(f"Записано {reading.format_duration(seconds) if seconds >= 60 else str(seconds) + ' с'} чтения")
        if (result or {}).get("goal_met"):
            parts.append("цель на сегодня выполнена")
        if (result or {}).get("achievements"):
            parts.append("достижение: " + ", ".join(result["achievements"]))
        if parts:
            text = " · ".join(parts)
            toast(self, text[0].upper() + text[1:])

    def download(self, rec):
        self.set_busy(f"Скачиваю «{rec['title']}»…")

        def work():
            cached = files.find(rec["id"], cache=True)
            if cached is not None:
                path, fmt = cached
                with open(path, "rb") as f:
                    raw = f.read()
                files.save(rec["id"], fmt, raw)
                files.delete(rec["id"], cache=True)
            else:
                raw, fmt = self.fetch_file(rec)
                formats.detect_kind(raw)  # refuse garbage before keeping it
                files.save(rec["id"], fmt, raw)
            return fmt, len(raw)

        def done(result, error):
            self.set_busy()
            if error is not None:
                toast(self, f"Не удалось скачать: {error}", ok=False)
                return
            fmt, size = result
            data = load()
            if reading.get_item(data, rec["id"]) is None:
                reading.add_to_library(data, rec, "want")
            reading.get_item(data, rec["id"])["downloaded"] = {"format": fmt, "size": size, "at": reading.now_iso()}
            save(data)
            toast(self, f"Скачано для чтения без интернета: {files.human_size(size)}")
            self._refresh_detail()
            self._rebuild()

        run_bg(self, work, done)

    async def pick_upload(self, e=None):
        try:
            picked = await ft.FilePicker().pick_files(
                dialog_title="Выберите книгу (EPUB, PDF, FB2, TXT, HTML)",
                file_type=ft.FilePickerFileType.CUSTOM, allowed_extensions=formats.EXTENSIONS, with_data=True)
        except Exception as error:
            toast(self, f"Не удалось открыть выбор файла: {error}", ok=False)
            return
        if not picked:
            return
        item = picked[0]
        if (getattr(item, "size", 0) or 0) > formats.MAX_UPLOAD:
            toast(self, "Файл больше 100 МБ — такой не загрузить", ok=False)
            return
        raw = item.bytes
        if raw is None and item.path:
            if os.path.getsize(item.path) > formats.MAX_UPLOAD:
                toast(self, "Файл больше 100 МБ — такой не загрузить", ok=False)
                return
            with open(item.path, "rb") as f:
                raw = f.read()
        self.upload_bytes(raw or b"", item.name)

    def upload_bytes(self, raw, name, open_after=True):
        """Check, parse and keep a book file from the device."""
        ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
        if ext not in formats.EXTENSIONS:
            self.upload_error = "Поддерживаются EPUB, PDF, FB2, FB2.ZIP, TXT и HTML"
            toast(self, self.upload_error, ok=False)
            return False
        if len(raw) > formats.MAX_UPLOAD:
            self.upload_error = "Файл больше 100 МБ"
            toast(self, self.upload_error, ok=False)
            return False
        self.set_busy(f"Проверяю «{name}»…")

        def work():
            doc = formats.parse_document(raw, name)
            fmt = formats.file_kind(raw)
            book_id = "local:" + hashlib.sha1(raw).hexdigest()[:16]
            files.save(book_id, fmt, raw)
            if doc.get("cover"):
                files.save_cover(book_id, doc["cover"])
            return doc, fmt, book_id

        def done(result, error):
            self.set_busy()
            if error is not None:
                self.upload_error = str(error) if isinstance(error, formats.BookFormatError) else \
                    f"Файл не открылся: {error}"
                toast(self, self.upload_error, ok=False)
                return
            self.upload_error = None
            doc, fmt, book_id = result
            rec = catalog.record(id=book_id, title=doc["title"], authors=doc["authors"], lang=doc.get("lang", ""),
                                 source="local", access="full", formats={fmt: ""}, local=True,
                                 description=f"Загружено с устройства: {name}")
            data = load()
            item = reading.add_to_library(data, rec, "reading")
            item["local"] = True
            item["downloaded"] = {"format": fmt, "size": len(raw), "at": reading.now_iso()}
            save(data)
            self.docs[book_id] = doc
            toast(self, f"Книга «{doc['title']}» добавлена")
            if open_after:
                self.open_reader(doc, book_id, files.find(book_id)[0])
            else:
                self._rebuild()

        run_bg(self, work, done)
        return True

    # ---------------------------------------------------------------- shelf
    def set_shelf_section(self, key):
        self.shelf = key
        self._rebuild()

    def build_shelf(self):
        data = load()
        chips = ft.Row([pill(label, self.shelf == key, lambda e, k=key: self.set_shelf_section(k))
                        for key, label in SHELF_SECTIONS], wrap=True, spacing=8, run_spacing=8)
        top = ft.Row([ui.primary_button("Загрузить книгу", self.pick_upload, ft.Icons.UPLOAD_FILE),
                      ui.muted("EPUB, PDF, FB2, TXT, HTML · до 100 МБ", 12)], wrap=True, spacing=12,
                     vertical_alignment=ft.CrossAxisAlignment.CENTER)
        if self.shelf == "nofile":
            self.books_page.refresh()
            body = self.books_page
        else:
            body = ft.Column(self._shelf_content(data), spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)
        return ft.Column([top, chips, ft.Container(body, expand=True)], spacing=12, expand=True)

    def _book_menu(self, item):
        return ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, tooltip="Действия", items=[
            ft.PopupMenuItem(content="Читать", icon=ft.Icons.MENU_BOOK, on_click=lambda e: self.read(item)),
            ft.PopupMenuItem(content="Подробнее", icon=ft.Icons.INFO_OUTLINE, on_click=lambda e: self.open_book(item)),
            ft.PopupMenuItem(content="Удалить из библиотеки", icon=ft.Icons.DELETE_OUTLINE,
                             on_click=lambda e: self.remove_book(item)),
        ])

    def _shelf_content(self, data):
        key = self.shelf
        empty_texts = {
            "continue": "Здесь появятся книги, которые вы начали читать.",
            "reading": "Нет книг на полке «Читаю сейчас».", "want": "Отложите книги из каталога на потом.",
            "read": "Прочитанные книги появятся здесь.", "favorites": "Отметьте книги сердечком.",
            "downloaded": "Скачайте книгу, чтобы читать без интернета.",
        }
        if key in ("continue", "reading", "want", "read", "favorites"):
            items = reading.shelf_items(data, key)
            if not items:
                return [ui.empty_state(ft.Icons.MENU_BOOK_OUTLINED, empty_texts[key],
                                       ui.secondary_button("Открыть каталог", lambda e: self.show_tab("catalog"),
                                                           ft.Icons.TRAVEL_EXPLORE))]
            return [book_row(i, self.open_book, self._book_menu(i), progress=i.get("progress") or 0) for i in items]
        if key == "downloaded":
            items = reading.shelf_items(data, "downloaded")
            used = files.total_size()
            cache = files.cache_books_size() + net.cache_size()
            head = ui.card(ft.Row([
                ft.Icon(ft.Icons.SD_STORAGE_OUTLINED, color=ui.PRIMARY),
                ft.Column([ft.Text(f"Занято книгами: {files.human_size(used)}", weight=ft.FontWeight.W_700),
                           ui.muted(f"Кэш каталога и открытых книг: {files.human_size(cache)}", 12),
                           ui.muted(f"Папка: {files.files_dir()}", 11, selectable=True)], spacing=2, expand=True),
                ui.quiet_button("Очистить кэш", lambda e: self.clear_cache(), ft.Icons.CLEANING_SERVICES_OUTLINED),
            ], wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=14)
            rows = [head]
            if not items:
                rows.append(ui.empty_state(ft.Icons.DOWNLOAD_OUTLINED, empty_texts["downloaded"]))
            for item in items:
                info = item.get("downloaded") or {}
                size = files.size_of(item["id"]) or info.get("size") or 0
                rows.append(book_row(item, self.open_book, ui.icon_button(
                    ft.Icons.DELETE_OUTLINE, "Удалить файл", lambda e, i=item["id"]: self.delete_file(i), danger=True),
                    subtitle=f"{authors_text(item)} · {(info.get('format') or '').upper()} · {files.human_size(size)}"))
            return rows
        if key == "collections":
            return self._collections_rows(data)
        if key == "history":
            return self._history_rows(data)
        return []

    def _notes_rows(self, data):
        notes = reading.all_notes(data)
        if not notes:
            return [ui.empty_state(ft.Icons.STICKY_NOTE_2_OUTLINED,
                                   "Заметки и выделения из читалки собираются здесь.")]
        rows = []
        for item, mark, kind in notes[:300]:
            text = mark.get("text", "")
            if kind == "highlights" and mark.get("note"):
                text += f"\n✎ {mark['note']}"
            rows.append(ui.card(ft.Row([
                ft.Icon(ft.Icons.STICKY_NOTE_2_OUTLINED if kind == "notes" else ft.Icons.BORDER_COLOR_OUTLINED,
                        color=ui.PRIMARY),
                ft.Column([ft.Text(text, size=14, max_lines=6, overflow=ft.TextOverflow.ELLIPSIS, selectable=True),
                           ui.muted(f"{item['title']} · {mark.get('created', '')[:10]}", 12)], spacing=4,
                          expand=True),
                ui.icon_button(ft.Icons.OPEN_IN_NEW, "Открыть в книге",
                               lambda e, i=item, m=mark: self.open_at(i, m)),
                ui.icon_button(ft.Icons.DELETE_OUTLINE, "Удалить",
                               lambda e, i=item, m=mark, k=kind: self.delete_mark(i["id"], k, m["id"]),
                               danger=True),
            ], vertical_alignment=ft.CrossAxisAlignment.START), padding=12))
        return rows

    def _collections_rows(self, data):
        name = ui.field("Новая коллекция", hint_text="Например, «Стоики»", expand=True)

        def create(e=None):
            try:
                self.create_collection(name.value)
            except ValueError as error:
                name.error = str(error)
                ui.update_if_mounted(name)
                return
            self._rebuild()

        name.on_submit = create
        rows = [ft.Row([name, ui.primary_button("Создать", create, ft.Icons.ADD)],
                       vertical_alignment=ft.CrossAxisAlignment.START)]
        collections = reading.lib(data)["collections"]
        if not collections:
            rows.append(ui.empty_state(ft.Icons.COLLECTIONS_BOOKMARK_OUTLINED,
                                       "Собирайте книги в свои подборки: создайте коллекцию и добавляйте "
                                       "в неё книги из карточки книги."))
        for c in collections:
            books = reading.collection_items(data, c["id"])
            rows.append(ui.card(ft.Column([
                ft.Row([ft.Icon(ft.Icons.COLLECTIONS_BOOKMARK_OUTLINED, color=ui.PRIMARY),
                        ft.Text(c["name"], size=16, weight=ft.FontWeight.W_700, expand=True),
                        ui.chip(f"{len(books)}", ui.MUTED),
                        ui.icon_button(ft.Icons.EDIT_OUTLINED, "Переименовать",
                                       lambda e, c=c: self.ask_collection_name(collection=c)),
                        ui.icon_button(ft.Icons.DELETE_OUTLINE, "Удалить коллекцию",
                                       lambda e, cid=c["id"]: self.delete_collection(cid), danger=True)],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                shelf_strip(books, self.open_book, height=236) if books
                else ui.muted("Пока пусто: добавьте книгу через её карточку → «В коллекцию».", 12),
            ], spacing=10), padding=14))
        return rows

    def _history_rows(self, data):
        sessions = reading.lib(data)["sessions"]
        items = reading.lib(data)["items"]
        if not sessions:
            return [ui.empty_state(ft.Icons.HISTORY, "История появится после первой сессии чтения.")]
        rows = []
        for s in sessions[:150]:
            item = items.get(s.get("book")) or {}
            start = str(s.get("start", ""))
            rows.append(ft.Container(ft.Row([
                ft.Text(f"{start[:10]} {start[11:16]}", size=12, color=ui.MUTED, width=110),
                ft.Text(item.get("title") or s.get("book", ""), size=14, expand=True, max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS),
                ft.Text(reading.format_duration(s.get("seconds")) if int(s.get("seconds") or 0) >= 60
                        else f"{int(s.get('seconds') or 0)} с", size=13, weight=ft.FontWeight.W_600),
            ], spacing=10), padding=ft.Padding(12, 10, 12, 10), border_radius=12,
                border=ft.Border.all(1, ui.OUTLINE)))
        return rows

    def open_at(self, item, mark):
        data = load()
        stored = reading.get_item(data, item["id"])
        if stored is None:
            return
        stored["position"] = {"chapter": mark.get("chapter", 0), "block": mark.get("block", 0)}
        save(data)
        self.read(stored)

    def delete_mark(self, book_id, kind, mark_id):
        data = load()
        if reading.get_item(data, book_id) is not None:
            reading.remove_mark(data, book_id, kind, mark_id)
            save(data)
        self._rebuild()

    # ---------------------------------------------------------------- stats
    def save_goal(self, value):
        data = load()
        try:
            reading.set_goal(data, int(str(value).strip()))
        except ValueError:
            self.goal_field.error = "Цель — от 1 до 600 минут"
            ui.update_if_mounted(self.goal_field)
            return False
        save(data)
        self.goal_field.error = None
        self._rebuild()
        return True

    def set_pref(self, key, value):
        data = load()
        p = reading.prefs(data)
        if key == "reminder_enabled":
            p["reminder"]["enabled"] = bool(value)
        elif key == "reminder_time":
            try:
                p["reminder"]["time"] = datetime.strptime(str(value).strip(), "%H:%M").strftime("%H:%M")
            except ValueError:
                self.reminder_field.error = "Формат ЧЧ:ММ"
                ui.update_if_mounted(self.reminder_field)
                return False
            self.reminder_field.error = None
        elif key in ("categories", "languages"):
            current = list(p[key])
            p[key] = [x for x in current if x != value] if value in current else current + [value]
        else:
            p[key] = value
        save(data)
        if key in ("categories", "languages", "age"):
            self.overview["loaded"] = False
        self._rebuild()
        return True

    def build_stats(self):
        data = load()
        st = reading.stats(data)
        p = reading.prefs(data)
        self.goal_field = ui.field("Минут в день", value=str(st["goal"] // 60), width=150,
                                   keyboard_type=ft.KeyboardType.NUMBER,
                                   on_submit=lambda e: self.save_goal(self.goal_field.value))
        kpis = [("Сегодня", reading.format_duration(st["today"])), ("За неделю", reading.format_duration(st["week"])),
                ("За месяц", reading.format_duration(st["month"])), ("За год", reading.format_duration(st["year"])),
                ("Прочитано книг", str(st["books_read"])), ("Серия дней", str(st["streak"]))]
        kpi_row = ft.ResponsiveRow([ui.card(ft.Column([ui.muted(label, 12),
                                                       ft.Text(value, size=20, weight=ft.FontWeight.W_800)],
                                                      spacing=2), col={"xs": 6, "sm": 4, "lg": 2}, padding=14)
                                    for label, value in kpis], spacing=ui.GAP, run_spacing=ui.GAP)
        ratio = min(1.0, st["today"] / st["goal"]) if st["goal"] else 0
        goal_card = ui.card(ft.Column([
            ft.Row([ft.Icon(ft.Icons.FLAG_OUTLINED, color=ui.PRIMARY),
                    ft.Text("Ежедневная цель", size=17, weight=ft.FontWeight.W_700, expand=True),
                    ui.chip("Выполнена" if ratio >= 1 else f"{round(ratio * 100)}%", ui.PRIMARY if ratio >= 1 else ui.MUTED)]),
            ft.ProgressBar(value=ratio, color=ui.PRIMARY, bar_height=8, border_radius=4,
                           bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY)),
            ft.Row([self.goal_field, ui.primary_button("Сохранить", lambda e: self.save_goal(self.goal_field.value),
                                                       ft.Icons.CHECK)], wrap=True, spacing=10,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ui.muted("Пропуск одного дня в неделю серию не обрывает. Общее время и история не обнуляются.", 12),
        ], spacing=10))
        weeks = reading.calendar(data, weeks=12)
        heat = ft.Row([ft.Column([ft.Container(
            width=16, height=16, border_radius=4, tooltip=f"{cell['date']}: {reading.format_duration(cell['seconds'])}",
            bgcolor=None if cell["future"] else (ft.Colors.with_opacity(0.25 + 0.75 * cell["ratio"], ui.PRIMARY)
                                                 if cell["seconds"] else ft.Colors.with_opacity(0.08, ui.PRIMARY)),
            border=ft.Border.all(1.5, ui.ACCENT) if cell["date"] == reading.today().isoformat() else None,
        ) for cell in week], spacing=4) for week in weeks], spacing=4, scroll=ft.ScrollMode.AUTO)
        calendar_card = ui.card(ft.Column([
            ft.Text("Календарь чтения · 12 недель", size=17, weight=ft.FontWeight.W_700),
            heat,
            ft.Row([ui.muted("Меньше", 11)] + [ft.Container(width=12, height=12, border_radius=3,
                                                            bgcolor=ft.Colors.with_opacity(a, ui.PRIMARY))
                                               for a in (0.08, 0.4, 0.7, 1.0)] + [ui.muted("цель", 11)], spacing=4),
        ], spacing=10))
        items = reading.lib(data)["items"]
        sessions = reading.lib(data)["sessions"][:8]
        history = ft.Column([ft.Row([
            ui.muted(f"{s.get('start', '')[:10]} {s.get('start', '')[11:16]}", 12),
            ft.Text((items.get(s.get("book")) or {}).get("title") or s.get("book", ""), size=13, expand=True,
                    max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            ft.Text(reading.format_duration(s.get("seconds")) if int(s.get("seconds") or 0) >= 60
                    else f"{int(s.get('seconds') or 0)} с", size=13, weight=ft.FontWeight.W_600),
        ], spacing=10) for s in sessions] or [ui.muted("Пока нет сессий чтения.", 13)], spacing=8)
        history_card = ui.card(ft.Column([
            ft.Row([ft.Text("Последние сессии", size=17, weight=ft.FontWeight.W_700, expand=True),
                    ui.quiet_button("Вся история", lambda e: (setattr(self, "shelf", "history"),
                                                             self.show_tab("shelf")))]),
            history], spacing=10))
        self.reminder_field = ui.field("Время", value=p["reminder"].get("time", "21:00"), width=120, dense=True,
                                       on_submit=lambda e: self.set_pref("reminder_time", self.reminder_field.value),
                                       on_blur=lambda e: self.set_pref("reminder_time", self.reminder_field.value))
        settings_card = ui.card(ft.Column([
            ft.Text("Напоминания и привычки", size=17, weight=ft.FontWeight.W_700),
            ft.Row([ft.Switch(label="Напомнить почитать", value=bool(p["reminder"].get("enabled")),
                              active_color=ui.PRIMARY,
                              on_change=lambda e: self.set_pref("reminder_enabled", e.control.value)),
                    self.reminder_field], wrap=True, spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ui.muted("Напоминание приходит, только если цель на сегодня ещё не выполнена и приложение открыто.", 12),
            ft.Switch(label="Создавать привычку «📚 Чтение», если её нет", value=bool(p.get("habit_link", True)),
                      active_color=ui.PRIMARY, on_change=lambda e: self.set_pref("habit_link", e.control.value)),
            ui.muted("Когда цель выполнена, привычка со словом «чтение» или «read» отмечается сама.", 12),
        ], spacing=10))
        interests_card = ui.card(ft.Column([
            ft.Text("Интересы для рекомендаций", size=17, weight=ft.FontWeight.W_700),
            ft.Row([pill(f"{c['icon']} {c['label']}", c["id"] in p["categories"],
                         lambda e, cid=c["id"]: self.set_pref("categories", cid)) for c in cats.CATEGORIES],
                   wrap=True, spacing=8, run_spacing=8),
            ui.muted("Языки книг", 13),
            ft.Row([pill(label, code in p["languages"], lambda e, code=code: self.set_pref("languages", code))
                    for code, label in catalog.LANGUAGE_LABELS.items()], wrap=True, spacing=8, run_spacing=8),
            ui.muted("Возраст читателя", 13),
            ft.Row([pill(label, p.get("age") == key, lambda e, key=key: self.set_pref("age", key))
                    for key, label in AGES.items()], wrap=True, spacing=8),
            ui.muted("В детском режиме остаются только детские книги, в подростковом — без 18+ и ужасов.", 12),
        ], spacing=10))
        self.assistant_settings = AssistantSettings()
        return ft.Column([goal_card, kpi_row, calendar_card, history_card, ui.card(self.assistant_settings),
                          settings_card, interests_card],
                         spacing=ui.GAP, scroll=ft.ScrollMode.AUTO, expand=True)

    # ------------------------------------------------------------- reminder
    def check_reminder(self, now=None):
        now = now or datetime.now()
        data = load()
        reminder = reading.prefs(data).get("reminder") or {}
        if not reminder.get("enabled") or now.strftime("%H:%M") != reminder.get("time"):
            return False
        day = now.date().isoformat()
        if self._reminded == day or reading.goal_met(data, now.date()):
            return False
        self._reminded = day
        left = max(0, reading.goal_seconds(data) - reading.seconds_on(data, now.date()))
        text = f"Время почитать: до цели {reading.format_duration(left)}"
        if self.on_reminder:
            self.on_reminder(text)
        if self.use_desktop_notifications and notification is not None:
            try:
                notification.notify(title="Время почитать", message=text, timeout=10)
            except Exception:
                pass
        return True

    async def watch_reminder(self):
        while True:
            try:
                self.check_reminder()
            except Exception:
                pass
            await asyncio.sleep(30)
