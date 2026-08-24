import flet as ft
from storage import load, save
from plyer import notification
import threading, time
from datetime import datetime

class AlarmsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.time_field = ft.TextField(label="Время (ЧЧ:ММ)", width=120)
        self.label_field = ft.TextField(label="Подпись", expand=True)
        self.list = ft.Column()
        self.controls = [
            ft.Text("Будильники ⏰", size=24, weight=ft.FontWeight.BOLD),
            ft.Row([self.time_field, self.label_field]),
            ft.ElevatedButton("Поставить", on_click=self.add),
            ft.Divider(),
            self.list,
        ]
        self.refresh()
        threading.Thread(target=self._watch, daemon=True).start()

    def refresh(self):
        data = load()
        self.list.controls.clear()
        for i, a in enumerate(data["alarms"]):
            self.list.controls.append(ft.Row([
                ft.Text(f"{a['time']} — {a['label']}", expand=True),
                ft.IconButton(ft.Icons.DELETE, on_click=lambda e, idx=i: self.delete(idx)),
            ]))
        if getattr(self, "_page", None):
            self.update()

    def add(self, e):
        data = load()
        data["alarms"].append({"time": self.time_field.value, "label": self.label_field.value})
        save(data)
        self.time_field.value = ""
        self.label_field.value = ""
        self.refresh()

    def delete(self, i):
        data = load()
        data["alarms"].pop(i)
        save(data)
        self.refresh()

    def _watch(self):
        while True:
            now = datetime.now().strftime("%H:%M")
            data = load()
            for a in data["alarms"]:
                if a["time"] == now:
                    try:
                        notification.notify(title="⏰ Будильник", message=a["label"], timeout=10)
                    except Exception:
                        pass
            time.sleep(30)