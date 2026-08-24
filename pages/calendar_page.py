import flet as ft
from datetime import datetime

class CalendarPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.info = ft.Text("Выберите дату", size=16)
        self.date_picker = ft.DatePicker(on_change=self._date_changed)
        self.controls = [
            ft.Text("Календарь", size=24, weight=ft.FontWeight.BOLD),
            ft.ElevatedButton("Выбрать дату", on_click=self.open_date_picker),
            self.info,
        ]

    def open_date_picker(self, e):
        self.page.open(self.date_picker)

    def _date_changed(self, e):
        if self.date_picker.value:
            self.show_date(self.date_picker.value.strftime("%Y-%m-%d"))

    def show_date(self, date_str):
        self.info.value = f"Выбрано: {date_str}"
        if getattr(self, "_page", None):
            self.update()