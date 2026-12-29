"""«Конспекты» and «Поиск» of the library (desktop): the reader's own texts, and one search over own books,
conspects, highlights, notes and the full text of the books kept on this device. Rules: library/reading.py."""

import asyncio
import re

import flet as ft

import ui
from library import assistant, files, formats, reading
from pages.library_assistant import open_assistant
from pages.library_ui import close_dialog, page_of, run_bg, show_dialog, toast
from storage import load, save


def _line(before, hit, after):
    mark = ft.TextStyle(weight=ft.FontWeight.W_700, bgcolor=ft.Colors.with_opacity(0.35, ft.Colors.AMBER))
    return ft.Text(spans=[ft.TextSpan(before), ft.TextSpan(hit, mark), ft.TextSpan(after)], size=14)


def _first_lines(text):
    lines = [re.sub(r"^[#>\s*-]+", "", line).strip() for line in str(text).split("\n")]
    return " · ".join([line for line in lines if line][:3])[:180]


class LibraryNotes:
    """Mixed into LibraryPage: uses its open_book, open_at, read, _rebuild and _shelf_content."""

    def init_notes(self):
        self.conspect_id = None  # the conspect on screen, "" for a new one
        self.conspect_book = ""
        self.conspect_text = None
        self.typed = 0
        self.find_query = ""
        self.find_token = 0
        self.texts = {}  # book id -> (file path and size, chapters), so a second search is quick

    # ------------------------------------------------------------- conspects
    def build_conspects(self):
        self.leave_conspect()
        data = load()
        if self.conspect_id is not None:
            conspect = next((c for c in reading.conspects_of(data) if c["id"] == self.conspect_id), None)
            if conspect or self.conspect_id == "":
                return self._conspect_editor(data, conspect or {"id": "", "book": self.conspect_book, "title": "",
                                                                "text": ""})
            self.conspect_id = None
        items = reading.lib(data)["items"]
        marked = [i for i in items.values() if reading.book_marks(i)]
        top = [ui.primary_button("Новый конспект", lambda e: self.open_conspect(""), ft.Icons.ADD)]
        if marked:
            top.append(ft.PopupMenuButton(
                content=ft.Container(ft.Row([ft.Icon(ft.Icons.AUTO_STORIES_OUTLINED, color=ui.PRIMARY, size=18),
                                             ft.Text("Собрать из выделений", color=ui.PRIMARY,
                                                     weight=ft.FontWeight.W_600)], spacing=6, tight=True),
                                     padding=ft.Padding(12, 10, 12, 10)),
                items=[ft.PopupMenuItem(content=i["title"], on_click=lambda e, b=i["id"]: self.collect_conspect(b))
                       for i in marked], tooltip="Выделения и заметки одной книги станут началом конспекта"))
        rows = [ft.Row(top, wrap=True, spacing=10)]
        for c in reading.conspects_of(data):
            book = (items.get(c.get("book")) or {}).get("title")
            info = " · ".join(x for x in (book if book != c["title"] else "", (c.get("updated") or "")[:10]) if x)
            rows.append(ui.card(ft.Column([
                ft.Text(c["title"], size=16, weight=ft.FontWeight.W_700),
                ui.muted(_first_lines(c["text"]) or "Пока пусто", 13, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ui.muted(info, 12)], spacing=4), padding=14, interactive=True,
                on_click=lambda e, cid=c["id"]: self.open_conspect(cid)))
        if len(rows) == 1:
            rows.append(ui.empty_state(ft.Icons.EDIT_NOTE, "Конспект — это ваши выводы о книге или теме. Напишите "
                                                           "его с нуля или соберите из выделений и заметок."))
        rows += [ft.Text("Выделения и заметки", size=17, weight=ft.FontWeight.W_700), *self._notes_rows(data)]
        return ft.Column(rows, spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

    def open_conspect(self, conspect_id, book=""):
        self.leave_conspect()
        self.conspect_id, self.conspect_book = conspect_id, book
        self.show_tab("conspects")

    def collect_conspect(self, book_id, conspect_id=None):
        self.leave_conspect()
        data = load()
        if conspect_id is None:
            have = reading.conspects_of(data, book_id)
            conspect_id = have[0]["id"] if have else ""
        names = [c.get("title") for c in (self.docs.get(book_id) or {}).get("chapters", [])]
        conspect = reading.collect_marks(data, book_id, conspect_id, names)
        save(data)
        self.open_conspect(conspect["id"])
        return conspect

    def _conspect_editor(self, data, conspect):
        item = reading.get_item(data, conspect.get("book"))
        self.conspect_title = ui.field("Название", value=conspect["title"], max_length=200)
        self.conspect_text = ui.field("Главные мысли, вопросы, выводы…", value=conspect["text"], multiline=True,
                                      min_lines=14, max_lines=None)
        self.conspect_status = ui.muted("Сохраняется само" if conspect["id"] else
                                        "Сохранится само, как только начнёте писать", 12)
        for control in (self.conspect_title, self.conspect_text):
            control.on_blur = lambda e: self.save_conspect()
            control.on_change = lambda e: self._conspect_typed()
        rows = [ft.Row([ui.quiet_button("Все конспекты", lambda e: self.close_conspect(), ft.Icons.ARROW_BACK),
                        self.conspect_status], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
                self.conspect_title]
        if item:
            rows.append(ft.Row([ui.muted(f"К книге «{item['title']}»", 13),
                                ui.quiet_button("Открыть книгу", lambda e: self.read(item), ft.Icons.MENU_BOOK)],
                               wrap=True))
            fresh = len(reading.fresh_marks(item, conspect)) if conspect["id"] else 0
            if fresh:
                rows.append(ui.secondary_button(
                    f"Добавить новые выделения и заметки: {fresh}",
                    lambda e: self.collect_conspect(item["id"], conspect["id"]), ft.Icons.ADD))
        helper = [ui.quiet_button("Ассистент", lambda e: self.ask_assistant(), ft.Icons.AUTO_AWESOME)] if (
            assistant.ready(data)) else []
        rows += [self.conspect_text,
                 ft.Row([*helper, ui.secondary_button("Сохранить в файл .md", self.export_conspect, ft.Icons.DOWNLOAD),
                         ui.quiet_button("Удалить", lambda e: self.ask_delete_conspect(), ft.Icons.DELETE_OUTLINE,
                                         danger=True)], wrap=True)]
        return ft.Column(rows, spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)

    def _conspect_typed(self):
        """Save a moment after the last letter, not on every one."""
        self.typed = token = self.typed + 1
        page = page_of(self)
        if page is None:
            self.save_conspect()
            return

        async def later():
            await asyncio.sleep(0.8)
            if token == self.typed:
                self.save_conspect()

        page.run_task(later)

    def leave_conspect(self):
        """Called before another screen takes the place of the editor."""
        self.typed += 1
        if self.conspect_id is not None and self.conspect_text is not None:
            self.save_conspect()
        self.conspect_text = None

    def save_conspect(self):
        if self.conspect_text is None:
            return None
        title, text = self.conspect_title.value or "", self.conspect_text.value or ""
        if not self.conspect_id and not title.strip() and not text.strip():
            return None
        data = load()
        have = next((c for c in reading.conspects_of(data) if c["id"] == self.conspect_id), None)
        if have and have["title"] == title.strip() and have["text"] == text:
            return have
        try:
            kept = reading.save_conspect(data, self.conspect_id or "", self.conspect_book, title, text)
            save(data)
            self.conspect_id, status = kept["id"], "Сохранено"
        except (ValueError, OSError) as error:
            kept, status = None, f"Не сохранено: {error}"
        self.conspect_status.value = status
        ui.update_if_mounted(self.conspect_status)
        return kept

    def ask_assistant(self):
        kept = self.save_conspect()
        if kept is None:
            return None

        def keep(data, label, text):
            self.conspect_text.value = assistant.keep_answer(data, kept["id"], kept.get("book") or "", label, text)["text"]
            ui.update_if_mounted(self.conspect_text)

        return open_assistant(self, [{"label": "Конспект", "title": kept["title"], "text": kept["text"]}],
                              ("gaps", "summary", "questions"), keep)

    def close_conspect(self):
        self.leave_conspect()
        self.conspect_id = None
        self._rebuild()

    async def export_conspect(self, e=None):
        name = re.sub(r'[\\/:*?"<>|\n]+', " ", (self.conspect_title.value or "Конспект")).strip()[:80] or "Конспект"
        content = (self.conspect_text.value or "").encode("utf-8")
        try:
            path = await ft.FilePicker().save_file(dialog_title="Сохранить конспект", file_name=f"{name}.md",
                                                   src_bytes=content)
            if path:  # on a computer the dialog only gives the place
                with open(path, "wb") as f:
                    f.write(content)
                toast(self, "Конспект сохранён в файл")
        except Exception as error:
            toast(self, f"Не удалось сохранить: {error}", ok=False)

    def ask_delete_conspect(self):
        def confirmed(e):
            close_dialog(self)
            self.delete_conspect()

        show_dialog(self, ft.AlertDialog(
            title=ft.Text("Удалить конспект?"), content=ft.Text(self.conspect_title.value or "Без названия"),
            actions=[ui.quiet_button("Отмена", lambda e: close_dialog(self)),
                     ui.primary_button("Удалить", confirmed)]))

    def delete_conspect(self):
        if self.conspect_id:
            data = load()
            reading.delete_conspect(data, self.conspect_id)
            save(data)
        self.conspect_text = None
        self.close_conspect()

    # ---------------------------------------------------------------- search
    def build_search(self):
        self.find_field = ui.field("Слово, мысль, автор", value=self.find_query, prefix_icon=ft.Icons.SEARCH,
                                   on_submit=lambda e: self.find(self.find_field.value))
        self.find_results = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)
        if self.find_query:
            self.find(self.find_query)
        else:
            self.find_results.controls = [ui.muted(
                "Ищу сразу везде: в названиях и авторах ваших книг, в конспектах, выделениях, заметках и в тексте "
                "книг, которые сохранены на этом компьютере. Введите слова и нажмите Enter.", 13)]
        return ft.Column([self.find_field, self.find_results], spacing=12, expand=True)

    def _found_row(self, line, info, action):
        return ft.Container(ft.Column([line, ui.muted(info, 12)], spacing=2), padding=ft.Padding(12, 10, 12, 10),
                            border_radius=12, border=ft.Border.all(1, ui.OUTLINE), ink=True, on_click=action)

    def book_text(self, book_id):
        """The text of a stored book by chapters. Runs off the UI thread."""
        path, _fmt = files.find(book_id)
        key = (path, files.size_of(book_id))
        if self.texts.get(book_id, (None,))[0] != key:
            with open(path, "rb") as f:
                doc = formats.parse_document(f.read(), path)
            self.texts[book_id] = (key, [[b.get("text") or "" for b in c["blocks"]] for c in doc["chapters"]])
        return self.texts[book_id][1]

    def find(self, query):
        self.find_query = query = (query or "").strip()
        self.find_token += 1
        token, data = self.find_token, load()
        items = reading.lib(data)["items"]
        if len(query) < 2:
            self.find_results.controls = [ui.muted("Введите хотя бы 2 буквы.", 13)]
            ui.update_if_mounted(self.find_results)
            return
        found = reading.search_library(data, query)
        title = lambda text: ft.Text(text, size=17, weight=ft.FontWeight.W_700)  # noqa: E731
        rows = []
        if found["books"]:
            rows += [title("Книги")] + [self._found_row(
                _line(*reading.snippet(b["title"], query)), ", ".join(b.get("authors") or []) or "Автор не указан",
                lambda e, b=b: self.open_book(b)) for b in found["books"][:30]]
        if found["conspects"]:
            rows += [title("Конспекты")] + [self._found_row(
                _line(*reading.snippet(c["text"], query)), c["title"],
                lambda e, cid=c["id"]: self.open_conspect(cid)) for c in found["conspects"][:30]]
        if found["marks"]:
            rows += [title("Выделения и заметки")] + [self._found_row(
                _line(*reading.snippet(f"{m.get('text')} {m.get('note') or ''}", query)), item["title"],
                lambda e, i=item, m=m: self.open_at(i, m)) for item, m, _kind in found["marks"][:50]]
        stored = [i for i in items.values() if files.find(i["id"], cache=False)]
        busy = ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2),
                       ui.muted(f"Читаю сохранённые книги: {len(stored)}", 13)])
        self.find_results.controls = rows + ([busy] if stored else [])

        def work():
            answers, unread = [], 0
            for item in stored:
                if token != self.find_token:
                    break
                try:
                    answers.append((item, reading.search_text(self.book_text(item["id"]), query)))
                except (OSError, formats.BookFormatError):
                    unread += 1
            return answers, unread

        def done(result, error):
            if token != self.find_token:
                return
            texts, total = [], 0
            for item, answer in (result or ([], 0))[0]:
                if not answer["count"]:
                    continue
                total += answer["count"]
                pdf = "page" in (item.get("position") or {})
                texts.append(ui.muted(f"{item['title']} · {answer['count']}", 13))
                texts += [self._found_row(_line(x["before"], x["hit"], x["after"]),
                                          f"{'Страница' if pdf else 'Глава'} {x['chapter'] + 1}",
                                          lambda e, i=item, x=x: self.open_at(i, x)) for x in answer["hits"]]
            if texts:
                texts.insert(0, title(f"В тексте книг: {total}"))
            if error is not None or (result and result[1]):
                texts.append(ui.muted("Некоторые книги прочитать не удалось.", 12))
            self.find_results.controls = rows + texts or [ui.empty_state(ft.Icons.SEARCH_OFF, "Ничего не нашлось")]
            ui.update_if_mounted(self.find_results)

        ui.update_if_mounted(self.find_results)
        if stored:
            run_bg(self, work, done)
        else:
            done(None, None)
