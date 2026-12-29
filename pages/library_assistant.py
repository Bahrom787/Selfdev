"""The reading assistant on screen (desktop): its settings and the conversation about a text. Nothing is sent
before a press, and only to the server chosen in the settings. Rules: library/assistant.py."""

import asyncio

import flet as ft

import ui
from library import assistant
from pages.library_ui import close_dialog, page_of, show_dialog, toast
from storage import load, save


def run(control, work, *args):
    """Start a coroutine of the assistant; without a page (tests) it runs at once."""
    page = page_of(control)
    return page.run_task(work, *args) if page is not None else asyncio.run(work(*args))


class AssistantSettings(ft.Column):
    def __init__(self):
        super().__init__(spacing=10)
        self.build()

    def build(self):
        now = assistant.settings(load())
        self.status = ui.muted(f"Модель: {now['model']}" if now["model"] else "Нажмите «Найти модели» и выберите одну.", 13)
        self.models = ft.Column(spacing=6)
        self.address = ui.field("Адрес сервера, если он не обычный", value=now["base_url"], dense=True)
        server = ft.Dropdown(label="Программа с моделью", value=now["kind"], width=300, dense=True,
                             options=[ft.DropdownOption(key=k, text=v) for k, v in assistant.SERVERS.items()],
                             on_select=lambda e: self.change(kind=e.control.value, base_url="", model=""))
        self.controls = [
            ft.Text("Локальный ассистент", size=17, weight=ft.FontWeight.W_700),
            ui.muted("Объясняет отрывок, коротко излагает главу, помогает с конспектом. Текст уходит только в модель, "
                     "запущенную на этом компьютере или в домашней сети, и только когда вы сами спросите. Без ассистента "
                     "библиотека работает как обычно.", 12),
            ft.Switch(label="Включить ассистента", value=now["on"], active_color=ui.PRIMARY,
                      on_change=lambda e: self.change(on=bool(e.control.value))),
        ]
        if now["on"]:
            self.controls += [server, self.address,
                              ft.Row([ui.secondary_button("Найти модели", lambda e: run(self, self.find), ft.Icons.SEARCH)]),
                              self.status, self.models]

    def change(self, **values):
        data = load()
        assistant.set_settings(data, **values)
        save(data)
        self.build()
        ui.update_if_mounted(self)

    async def find(self):
        conn, self.models.controls, self.status.value = None, [], "Спрашиваю сервер…"
        ui.update_if_mounted(self)
        try:
            data = load()
            assistant.set_settings(data, base_url=(self.address.value or "").strip())
            save(data)
            now = assistant.settings(data)
            conn = assistant.connection(now)
            found = await assistant.find_models(now)
            self.status.value = "Выберите модель:" if found else ("Сервер отвечает, но моделей в нём нет. "
                                                                 "Скачайте модель в самой программе.")
            for m in found:
                about = ["загружена" if m.loaded else "загрузится с первым вопросом" if m.loaded is False else "",
                         f"контекст {m.window}" if m.window else "", m.quantization or ""]
                self.models.controls.append(ft.Container(
                    ft.Column([ft.Text(m.name or m.id, weight=ft.FontWeight.W_600),
                               ui.muted(" · ".join(x for x in about if x), 12)], spacing=2),
                    padding=ft.Padding(12, 10, 12, 10), border_radius=12, border=ft.Border.all(1, ui.OUTLINE), ink=True,
                    on_click=lambda e, name=m.id: self.change(model=name)))
        except Exception as error:  # shown in words; the library works on
            self.status.value = assistant.explain_error(error, conn)
        ui.update_if_mounted(self)


class AssistantPanel(ft.Column):
    """``materials`` are texts to ask about ({"label", "title", "text", "outside"}), ``keep`` puts an answer where it
    belongs: keep(data, label, text)."""

    def __init__(self, materials, tasks, keep):
        super().__init__(spacing=12, scroll=ft.ScrollMode.AUTO, tight=True)
        self.materials = [m for m in materials if m["text"].strip()]
        self.chosen = self.materials[0] if self.materials else None
        self.keep, self.turns, self.task, self.asking = keep, [], None, False
        self.choice = ft.Row(wrap=True, spacing=8)
        self.task_row = ft.Row([ui.secondary_button(assistant.TASKS[t][0], lambda e, t=t: self.start(*assistant.TASKS[t]))
                                for t in tasks], wrap=True, spacing=8, run_spacing=8)
        self.answers = ft.Column(spacing=10)
        self.question = ui.field("Свой вопрос по этому тексту", multiline=True, min_lines=1, max_lines=4)
        self.send = ui.primary_button("Спросить", lambda e: self.start((self.question.value or "").strip()[:60],
                                                                       self.question.value or ""))
        self.stop_button = ui.secondary_button("Остановить", lambda e: self.stop(), visible=False)
        self.status = ui.muted("", 12)
        model = assistant.settings(load())["model"]
        self.controls = [self.choice, self.task_row, self.answers, self.question,
                         ft.Row([self.send, self.stop_button], spacing=8), self.status,
                         ui.muted(f"Модель {model} на вашем компьютере. Она может ошибаться, проверяйте по книге.", 12)]
        self.pick(self.chosen)

    def pick(self, material):
        self.stop()
        self.chosen, self.turns, self.answers.controls = material, [], []
        self.choice.controls = [
            (ui.primary_button if m is material else ui.secondary_button)(m["label"], lambda e, m=m: self.pick(m))
            for m in self.materials] if len(self.materials) > 1 else []
        self.show_size()
        self.set_busy(False)

    def show_size(self):
        self.status.value = (f"Модель получит: {self.chosen['label'].lower()}, "
                             f"{min(len(self.chosen['text']), assistant.LIMIT)} знаков.") if self.chosen else (
            "Здесь нет текста: похоже, это скан или картинка.")

    def set_busy(self, busy):
        self.asking = busy
        for button in (*self.task_row.controls, self.send):
            button.disabled = busy or self.chosen is None
        self.stop_button.visible = busy
        ui.update_if_mounted(self)

    def start(self, label, question):
        if self.asking or self.chosen is None or not question.strip():
            return
        self.set_busy(True)
        self.task = run(self, self.answer, label, question.strip())

    def stop(self):
        if self.task is not None and hasattr(self.task, "cancel"):
            self.task.cancel()
        self.task = None

    async def answer(self, label, question):
        text, notes, foot = ft.Text("", selectable=True), ui.muted("", 12), ft.Row(wrap=True)
        self.answers.controls.append(ui.card(ft.Column(
            [ft.Text(label, weight=ft.FontWeight.W_700), text, notes, foot], spacing=6), padding=14))
        self.status.value = "Модель читает текст…"
        ui.update_if_mounted(self)
        now, material, conn = assistant.settings(load()), self.chosen, None
        try:
            conn = assistant.connection(now)
            async for kind, part in assistant.ask(now, material, question, self.turns):
                if kind == "text":
                    text.value += part
                    self.status.value = "Модель отвечает…"
                elif kind == "thinking" and not text.value:
                    self.status.value = "Модель думает…"
                elif kind == "notice":
                    notes.value = f"{notes.value} {part}".strip()
                ui.update_if_mounted(self)
            self.turns = [*self.turns, (question, text.value)][-4:]
            if (self.question.value or "").strip() == question:
                self.question.value = ""
            self.show_size()
        except asyncio.CancelledError:
            self.status.value = "Остановлено."
            notes.value = "Ответ не закончен."
        except Exception as error:  # shown in words; the library works on
            self.status.value = assistant.explain_error(error, conn)
            notes.value = "Ответ не закончен." if text.value else "Не получилось."
        if text.value.strip():
            foot.controls = [ui.secondary_button("В конспект", lambda e: self.keep_text(e, label, text.value), ft.Icons.ADD)]
        if material is self.chosen:
            self.set_busy(False)

    def keep_text(self, e, label, text):
        data = load()
        try:
            self.keep(data, label, text)
            save(data)
        except (ValueError, OSError) as error:
            toast(self, str(error), ok=False)
            return
        if e is not None:
            e.control.disabled = True
            ui.update_if_mounted(e.control)
        toast(self, "Ответ добавлен в конспект")


def open_assistant(control, materials, tasks, keep):
    panel = AssistantPanel(materials, tasks, keep)

    def close(e=None):
        panel.stop()
        close_dialog(control)

    show_dialog(control, ft.AlertDialog(title=ft.Text("Ассистент"), content=ft.Container(panel, width=620),
                                        actions=[ui.quiet_button("Закрыть", close)], on_dismiss=lambda e: panel.stop()))
    return panel
