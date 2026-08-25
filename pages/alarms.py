import flet as ft
from storage import load, save
from plyer import notification
import threading, time
from datetime import datetime
from ui import update_if_mounted

class AlarmsPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.time_field = ft.TextField(label="Время (ЧЧ:ММ)", width=120)
        self.label_field = ft.TextField(label="Подпись", expand=True)
        self.list = ft.Column()
        self._last_notified = set()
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
        update_if_mounted(self)

    def add(self, e):
        alarm_time = (self.time_field.value or "").strip()
        try:
            datetime.strptime(alarm_time, "%H:%M")
        except ValueError:
            self.time_field.error_text = "Формат ЧЧ:ММ"
            update_if_mounted(self)
            return
        data = load()
        data["alarms"].append({"time": alarm_time, "label": (self.label_field.value or "").strip() or "Будильник"})
        save(data)
        self.time_field.value = ""
        self.time_field.error_text = None
        self.label_field.value = ""
        self.refresh()

    def delete(self, i):
        data = load()
        data["alarms"].pop(i)
        save(data)
        self.refresh()

    def _watch(self):
        while True:
            now_dt = datetime.now()
            now = now_dt.strftime("%H:%M")
            today = now_dt.strftime("%Y-%m-%d")
            data = load()
            for a in data["alarms"]:
                key = f"{today}|{a['time']}|{a['label']}"
                if a["time"] == now and key not in self._last_notified:
                    try:
                        notification.notify(title="⏰ Будильник", message=a["label"], timeout=10)
                    except Exception:
                        pass
                    self._last_notified.add(key)
            time.sleep(30)
