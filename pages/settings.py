import os
from datetime import datetime

import flet as ft

import storage
import transfer
import ui
from ui import update_if_mounted


TRANSFER_NAMES = {"tasks": "задачи", "goals": "цели", "habits": "привычки",
                  "sleep": "сон", "diary": "дневник", "wellbeing": "оценки состояния"}


def count_words(counts):
    return ", ".join(f"{TRANSFER_NAMES[key]}: {n}" for key, n in counts.items())


class SettingsPage(ft.Column):
    """Backup export/restore, transfer to LIFEOS and 2027go, and the reduced-motion switch."""

    def __init__(self, on_motion_change=None, on_restored=None):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=ui.GAP)
        self.on_motion_change = on_motion_change
        self.on_restored = on_restored
        self.status = ft.Text(size=14)
        self.status_box = ft.Container(padding=14, border_radius=12, visible=False)
        self.motion_switch = ft.Switch(
            label="Меньше анимации", value=not ui.motion(), active_color=ui.PRIMARY,
            on_change=self._motion_changed,
        )
        self.problem = ft.Container(visible=False)
        self.personal = {
            key: ft.Checkbox(label=label, value=False, on_change=lambda e: self.refresh_transfer())
            for key, label in (("sleep", "Сон"), ("diary", "Дневник и настроение"), ("wellbeing", "Оценки состояния"))
        }
        self.transfer_preview = ui.muted("", 13)
        self.transfer_status = ft.Text(size=14, color=ui.PRIMARY, visible=False)
        self.controls = [
            ui.heading("Настройки", "Резервная копия, передача записей и оформление"),
            self.problem,
            ui.card(ft.Column(
                [
                    ft.Row([ft.Icon(ft.Icons.SHIELD_OUTLINED, color=ui.PRIMARY),
                            ft.Text("Резервная копия", size=17, weight=ft.FontWeight.W_700)]),
                    ui.muted("Приложение само хранит копию последней корректной версии данных. "
                             "Экспорт сохраняет все записи в отдельный файл, который можно перенести на другое "
                             "устройство.", 13),
                    ft.Row(
                        [
                            ui.primary_button("Экспортировать резервную копию", self.export, ft.Icons.DOWNLOAD),
                            ui.secondary_button("Восстановить из копии", self.pick_restore, ft.Icons.UPLOAD_FILE),
                        ],
                        wrap=True, spacing=10, run_spacing=10,
                    ),
                    self.status_box,
                ],
                spacing=12,
            )),
            ui.card(ft.Column(
                [
                    ft.Row([ft.Icon(ft.Icons.IOS_SHARE, color=ui.PRIMARY),
                            ft.Text("Передать в LIFEOS и 2027go", size=17, weight=ft.FontWeight.W_700)]),
                    ui.muted("Записи копируются в файл, здесь ничего не удаляется. "
                             "Ключи, переписка и настройки в файл не попадают.", 13),
                    ft.Text("Личное добавляется, только если отметить:", size=13, weight=ft.FontWeight.W_600),
                    *self.personal.values(),
                    self.transfer_preview,
                    ft.Row(
                        [
                            ui.primary_button("Файл календаря", self.export_calendar, ft.Icons.CALENDAR_MONTH_OUTLINED),
                            ui.secondary_button("Все записи", self.export_transfer, ft.Icons.DOWNLOAD),
                        ],
                        wrap=True, spacing=10, run_spacing=10,
                    ),
                    ui.muted("Календарь (.ics) с открытыми задачами и сроками целей LIFEOS и 2027go читают уже сейчас. "
                             "2027go берёт только задачи со временем и при повторе добавит их ещё раз. "
                             "«Все записи» (.json) пригодятся, когда обе программы научатся их читать.", 13),
                    self.transfer_status,
                ],
                spacing=12,
            )),
            ui.card(ft.Column(
                [
                    ft.Row([ft.Icon(ft.Icons.MOTION_PHOTOS_OFF_OUTLINED, color=ui.PRIMARY),
                            ft.Text("Движение", size=17, weight=ft.FontWeight.W_700)]),
                    ui.muted("Выключает появление карточек, бегущую строку и бегущую рамку таймера. "
                             "Если в системе включено уменьшение движения, это учитывается автоматически.", 13),
                    self.motion_switch,
                ],
                spacing=10,
            )),
        ]
        self.status_box.content = self.status
        self.show_problem(storage.LAST_PROBLEM)
        self.refresh_transfer()

    # -------------------------------------------------------------- status
    def _status(self, text, ok=True):
        color = ui.PRIMARY if ok else ft.Colors.ERROR
        self.status.value = text
        self.status.color = color
        self.status_box.bgcolor = ft.Colors.with_opacity(0.10, color)
        self.status_box.border = ft.Border.all(1, color)
        self.status_box.visible = True
        update_if_mounted(self)

    def show_problem(self, problem):
        if not problem:
            self.problem.visible = False
            return
        lines = [problem["message"]]
        if problem.get("corrupt_copy"):
            lines.append(f"Исходный файл сохранён: {os.path.basename(problem['corrupt_copy'])}")
        self.problem.content = ft.Row(
            [ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=ft.Colors.ERROR),
             ft.Text("\n".join(lines), expand=True, color=ft.Colors.ON_ERROR_CONTAINER)],
            vertical_alignment=ft.CrossAxisAlignment.START,
        )
        self.problem.padding = 14
        self.problem.border_radius = 12
        self.problem.bgcolor = ft.Colors.ERROR_CONTAINER
        self.problem.visible = True

    # -------------------------------------------------------------- export
    def export_name(self):
        return f"selfdev-backup-{datetime.now():%Y-%m-%d}.json"

    async def export(self, e=None):
        raw = storage.export_bytes()
        try:
            path = await ft.FilePicker().save_file(
                dialog_title="Сохранить резервную копию",
                file_name=self.export_name(),
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["json"],
                src_bytes=raw,
            )
        except Exception as error:  # dialog not available on this platform
            self._status(f"Не удалось открыть окно сохранения: {error}", ok=False)
            return
        if not path and not self.page.web:
            self._status("Экспорт отменён", ok=False)
            return
        if path and not self.page.web and not self.page.platform.is_mobile():
            self.write_export(path, raw)
        self._status("Резервная копия сохранена" + (f": {os.path.basename(path)}" if path else ""))

    @staticmethod
    def write_export(path, raw=None):
        with open(path, "wb") as f:
            f.write(raw if raw is not None else storage.export_bytes())
        return path

    # ------------------------------------------------------------ transfer
    def transfer_file(self):
        chosen = [key for key, box in self.personal.items() if box.value]
        return transfer.build(storage.load(), chosen, now=datetime.now().astimezone())

    def refresh_transfer(self):
        file = self.transfer_file()
        text = f"В файл войдут {count_words(file['counts'])}."
        if file["left"]:
            text += f" Без названия или с неверной датой, останутся только в SelfDev: {count_words(file['left'])}."
        self.transfer_preview.value = text
        update_if_mounted(self)

    async def export_calendar(self, e=None):
        await self._save_transfer("calendar", "ics", transfer.to_ics(self.transfer_file()).encode("utf-8"))

    async def export_transfer(self, e=None):
        await self._save_transfer("transfer", "json", transfer.to_json(self.transfer_file()).encode("utf-8"))

    async def _save_transfer(self, kind, extension, raw):
        name = f"selfdev-{kind}-{datetime.now():%Y-%m-%d}.{extension}"
        try:
            path = await ft.FilePicker().save_file(
                dialog_title="Сохранить записи для LIFEOS и 2027go",
                file_name=name,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=[extension],
                src_bytes=raw,
            )
            if not path and not self.page.web:
                message = "Сохранение отменено"
            else:
                if path and not self.page.web and not self.page.platform.is_mobile():
                    self.write_export(path, raw)
                message = f"Файл сохранён: {os.path.basename(path) if path else name}. Записи в SelfDev не изменены."
        except Exception as error:  # dialog not available, or the file cannot be written
            message = f"Не удалось сохранить файл: {error}"
        self.transfer_status.value = message
        self.transfer_status.visible = True
        update_if_mounted(self)

    # ------------------------------------------------------------- restore
    async def pick_restore(self, e=None):
        try:
            files = await ft.FilePicker().pick_files(
                dialog_title="Выберите резервную копию SelfDev",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["json"],
                with_data=True,
            )
        except Exception as error:
            self._status(f"Не удалось открыть выбор файла: {error}", ok=False)
            return
        if not files:
            return
        picked = files[0]
        raw = picked.bytes
        if raw is None and picked.path:
            with open(picked.path, "rb") as f:
                raw = f.read()
        self.restore_bytes(raw, picked.name)

    def restore_bytes(self, raw, name="копия"):
        """Restore from exported bytes. An invalid file leaves the records unchanged."""
        try:
            data = storage.restore(raw or b"")
        except storage.InvalidData as error:
            self._status(f"Файл «{name}» не подходит: {error}. Текущие записи не изменены.", ok=False)
            return False
        storage.LAST_PROBLEM = None
        self.show_problem(None)
        self._status(
            f"Данные восстановлены из «{name}»: задач {len(data['schedule'])}, "
            f"привычек {len(data['habits'])}, записей в дневнике {len(data['diary'])}."
        )
        if self.on_restored:
            self.on_restored(data)
        return True

    # -------------------------------------------------------------- motion
    def _motion_changed(self, e):
        reduce = bool(self.motion_switch.value)
        data = storage.load()
        data["reduce_motion"] = reduce
        storage.save(data)
        ui.set_motion(not reduce)
        if self.on_motion_change:
            self.on_motion_change(reduce)
