import asyncio
from datetime import datetime

import flet as ft
try:  # desktop notifications; not available in the browser build
    from plyer import notification
except Exception:  # pragma: no cover - depends on the platform
    notification = None

from storage import load, save
from ui import update_if_mounted


class AlarmsPage(ft.Column):
    def __init__(self, on_alarm=None, *, use_desktop_notifications=True):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=16)
        self.on_alarm = on_alarm
        self.use_desktop_notifications = use_desktop_notifications
        self.time_field = ft.TextField(label="Время HH:MM", border_radius=12, focused_border_color=ft.Colors.PRIMARY, focused_border_width=2)
        self.label_field = ft.TextField(label="Подпись", border_radius=12, focused_border_color=ft.Colors.PRIMARY, focused_border_width=2)
        self.list = ft.Column(spacing=10)
        self._last_notified = set()
        self.controls = [
            ft.Text("Будильники", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Напоминания срабатывают при открытом приложении."),
            ft.Container(
                content=ft.Column(
                    [
                        self.time_field,
                        self.label_field,
                        ft.FilledButton("Поставить", on_click=self.add, height=42, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8))),
                    ],
                    spacing=10,
                ),
                padding=16,
                border_radius=12,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ),
            ft.Container(
                content=self.list,
                border_radius=10,
                padding=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                bgcolor=ft.Colors.with_opacity(0.02, ft.Colors.BLACK),
            ),
        ]
        self.refresh()

    def refresh(self):
        data = load()
        self.list.controls.clear()
        if not data["alarms"]:
            self.list.controls.append(ft.Text("Будильников пока нет"))
        for i, alarm in enumerate(data["alarms"]):
            self.list.controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text(alarm["time"], size=22, weight=ft.FontWeight.BOLD),
                            ft.Text(alarm["label"], expand=True),
                            ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip="Удалить", on_click=lambda e, idx=i: self.delete(idx)),
                        ]
                    ),
                    padding=12,
                    border_radius=12,
                    bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.WHITE),
                    border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                )
            )
        update_if_mounted(self)

    def add(self, e):
        alarm_time = (self.time_field.value or "").strip()
        try:
            alarm_time = datetime.strptime(alarm_time, "%H:%M").strftime("%H:%M")
        except ValueError:
            self.time_field.error = "Формат HH:MM"
            update_if_mounted(self)
            return
        data = load()
        data["alarms"].append({"time": alarm_time, "label": (self.label_field.value or "").strip() or "Будильник"})
        save(data)
        self.time_field.value = ""
        self.time_field.error = None
        self.label_field.value = ""
        self.refresh()

    def delete(self, i):
        data = load()
        data["alarms"].pop(i)
        save(data)
        self.refresh()

    def _notify_alarm(self, alarm: dict):
        if self.on_alarm:
            self.on_alarm(alarm)
        if not self.use_desktop_notifications:
            return
        try:
            notification.notify(title="Будильник", message=alarm["label"], timeout=10)
        except Exception:
            pass

    def _check_due_alarms(self, now_dt=None):
        now_dt = now_dt or datetime.now()
        now = now_dt.strftime("%H:%M")
        today = now_dt.strftime("%Y-%m-%d")

        for fired_key in list(self._last_notified):
            fired_day = fired_key.split("|", 1)[0]
            if fired_day != today:
                self._last_notified.discard(fired_key)

        for alarm in load()["alarms"]:
            key = f"{today}|{alarm['time']}|{alarm['label']}"
            if alarm["time"] == now and key not in self._last_notified:
                self._notify_alarm(alarm)
                self._last_notified.add(key)

    async def watch(self):
        while True:
            self._check_due_alarms()
            await asyncio.sleep(30)
