from datetime import datetime

import flet as ft

import ui
from storage import format_hours, load, save
from ui import update_if_mounted


def half_hours(value):
    """Round a slider value to the nearest half hour (7.5 stays 7.5)."""
    return round(float(value) * 2) / 2


class SleepPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=ui.GAP)
        self.date_field = ui.field("Дата", value=datetime.now().strftime("%Y-%m-%d"), helper="ГГГГ-ММ-ДД")
        self.hours_label = ft.Text("7 ч", size=22, weight=ft.FontWeight.W_700, color=ui.PRIMARY)
        self.hours = ft.Slider(min=0, max=12, divisions=24, value=7, label="{value} ч",
                               active_color=ui.PRIMARY, on_change=self._hours_changed)
        self.quality = ft.Slider(min=1, max=5, divisions=4, label="{value}", value=3, active_color=ui.PRIMARY)
        self.alarm_field = ui.field("Время пробуждения", hint_text="07:30", helper="ЧЧ:ММ")
        self.saved = ui.SavedNote("Сон записан")
        self.alarm_saved = ui.SavedNote("Будильник сохранён")
        self.history = ft.Column(spacing=10)
        self.controls = [
            ui.heading("Сон", "Фиксируй часы и качество, чтобы видеть восстановление"),
            ft.ResponsiveRow(
                [
                    ui.card(ft.Column(
                        [
                            self.date_field,
                            ft.Row([ft.Text("Длительность", weight=ft.FontWeight.W_600, expand=True), self.hours_label]),
                            self.hours,
                            ft.Text("Качество сна", weight=ft.FontWeight.W_600),
                            self.quality,
                            ft.Row([ui.primary_button("Сохранить", self.save_entry, ft.Icons.CHECK), self.saved],
                                   wrap=True, spacing=12),
                        ],
                        spacing=10,
                    ), col={"xs": 12, "md": 7}),
                    ui.card(ft.Column(
                        [
                            ft.Row([ft.Icon(ft.Icons.ALARM, color=ui.PRIMARY),
                                    ft.Text("Будильник пробуждения", weight=ft.FontWeight.W_700)]),
                            ft.Container(
                                ft.Row([ft.Icon(ft.Icons.INFO_OUTLINE, size=18, color=ui.MUTED),
                                        ui.muted("На телефоне будильник напомнит о себе, только пока SelfDev открыт. "
                                                 "Звонка при закрытом приложении нет.", 13, expand=True)],
                                       vertical_alignment=ft.CrossAxisAlignment.START, spacing=8),
                                padding=12, border_radius=12,
                                bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE),
                            ),
                            self.alarm_field,
                            ft.Row([ui.secondary_button("Сохранить будильник", self.save_alarm, ft.Icons.ALARM_ADD),
                                    self.alarm_saved], wrap=True, spacing=12),
                        ],
                        spacing=12,
                    ), col={"xs": 12, "md": 5}),
                ],
                spacing=ui.GAP, run_spacing=ui.GAP,
            ),
            ui.section_title("История"),
            self.history,
        ]
        self.refresh()

    def _hours_changed(self, e):
        self.hours_label.value = format_hours(half_hours(self.hours.value))
        update_if_mounted(self.hours_label)

    def save_entry(self, e):
        date_value = (self.date_field.value or "").strip()
        try:
            datetime.strptime(date_value, "%Y-%m-%d")
        except ValueError:
            self.date_field.error = "Формат ГГГГ-ММ-ДД, например 2026-12-31"
            self.saved.hide()
            update_if_mounted(self)
            return
        hours = half_hours(self.hours.value)
        data = load()
        data["sleep"].insert(0, {
            "date": date_value,
            "hours": int(hours) if hours.is_integer() else hours,
            "quality": int(self.quality.value),
        })
        save(data)
        self.date_field.error = None
        self.saved.show()
        self.refresh()

    def save_alarm(self, e):
        value = (self.alarm_field.value or "").strip()
        try:
            alarm_time = datetime.strptime(value, "%H:%M").strftime("%H:%M")
        except ValueError:
            self.alarm_field.error = "Формат ЧЧ:ММ, например 07:30"
            self.alarm_saved.hide()
            update_if_mounted(self)
            return
        data = load()
        alarm = next((item for item in data["alarms"] if item.get("label") == "Пробуждение"), None)
        if alarm is None:
            data["alarms"].append({"time": alarm_time, "label": "Пробуждение"})
        else:
            alarm["time"] = alarm_time
        save(data)
        self.alarm_field.value = alarm_time
        self.alarm_field.error = None
        self.alarm_saved.show()
        update_if_mounted(self)

    def refresh(self):
        data = load()
        self.alarm_field.value = next(
            (item["time"] for item in data["alarms"] if item.get("label") == "Пробуждение"), "",
        )
        self._hours_changed(None)
        self.history.controls.clear()
        if not data["sleep"]:
            self.history.controls.append(ui.empty_state(ft.Icons.BEDTIME_OUTLINED, "Истории сна пока нет"))
        for item in data["sleep"][:14]:
            hours = float(item["hours"])
            quality = int(item.get("quality", 3))
            color = ui.PRIMARY if hours >= 7 else ui.ACCENT if hours >= 6 else ft.Colors.ERROR
            self.history.controls.append(
                ui.card(
                    ft.Column(
                        [
                            ft.Row([
                                ft.Text(item["date"], expand=True, weight=ft.FontWeight.W_600),
                                ft.Text(format_hours(hours), color=color, weight=ft.FontWeight.W_700),
                            ]),
                            ft.ProgressBar(value=quality / 5, bar_height=6, border_radius=6, color=ui.PRIMARY,
                                           bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY)),
                            ui.muted(f"Качество: {quality} из 5", 12),
                        ],
                        spacing=8,
                    ),
                    padding=14,
                )
            )
        update_if_mounted(self)
