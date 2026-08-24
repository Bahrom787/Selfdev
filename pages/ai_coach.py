import flet as ft
from storage import load, save
from ai.coach import ask_coach
from datetime import datetime

QUICK_ACTIONS = [
    ("🔍 Анализ недели", "Проанализируй мою неделю: привычки, сон, настроение. Что получилось, а что нет? Дай 3 конкретных совета на следующую неделю."),
    ("💪 Мотивация", "Мне не хватает мотивации сегодня. Посмотри на мои цели и привычки и напомни, зачем я начал. Дай короткий вдохновляющий толчок."),
    ("🧘 Помощь при выгорании", "Я чувствую усталость. Посмотри на мой сон, привычки и настроение. Что может быть причиной и как быстро восстановиться?"),
    ("🎯 Помощь с целью", "Помоги мне разобрать одну из моих целей на маленькие шаги. Выбери самую актуальную и предложи план на 7 дней."),
    ("📚 Что почитать?", "Посоветуй книгу или практику, исходя из моего текущего состояния и целей."),
]

class AICoachPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.input = ft.TextField(
            label="Спроси коуча...",
            expand=True, border_radius=20, multiline=False,
            on_submit=self.send,
        )
        self.chat = ft.Column(spacing=10)
        self.loading = ft.Container(visible=False, content=ft.ProgressRing(width=24, height=24))

        self.controls = [
            ft.Row([
                ft.Column([
                    ft.Text("AI-коуч 🤖", size=28, weight=ft.FontWeight.BOLD),
                    ft.Text("Твой персональный помощник", size=14, color=ft.Colors.GREY),
                ], expand=True),
                ft.IconButton(ft.Icons.SETTINGS, on_click=self.open_settings, tooltip="Настройки"),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, on_click=self.clear_chat, tooltip="Очистить чат"),
            ]),
            ft.Container(
                content=ft.Column([
                    ft.Text("⚡ Быстрые запросы", weight=ft.FontWeight.W_500, size=13),
                    ft.Row(
                        [ft.TextButton(label, on_click=lambda e, p=prompt: self.quick(p))
                         for label, prompt in QUICK_ACTIONS],
                        wrap=True, spacing=6, run_spacing=6,
                        run_alignment=ft.MainAxisAlignment.START,
                    ),
                ], spacing=8),
                padding=14, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
            ),
            self.chat,
            ft.Row([self.loading], alignment=ft.MainAxisAlignment.CENTER),
            ft.Container(
                content=ft.Row([
                    self.input,
                    ft.IconButton(ft.Icons.SEND, icon_size=28, on_click=self.send),
                ], spacing=8),
                padding=ft.Padding(left=14, right=14, top=8, bottom=8),
                border_radius=24,
                bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.BLACK),
            ),
        ]
        self.load_history()

    def load_history(self):
        data = load()
        self.chat.controls.clear()
        if not data["chat_history"]:
            self.chat.controls.append(ft.Container(
                content=ft.Column([
                    ft.Text("👋 Привет! Я твой AI-коуч.", size=18, weight=ft.FontWeight.BOLD),
                    ft.Text("Я вижу твои привычки, цели, дневник и сон — и могу давать персональные советы. Просто спроси или выбери быстрый запрос выше.", size=14),
                ], spacing=8),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.TEAL),
            ))
        else:
            for m in data["chat_history"][-20:]:
                self.chat.controls.append(self._bubble(m["role"], m["content"], m.get("timestamp", "")))
        if getattr(self, "_page", None):
            self.update()

    def _bubble(self, role, text, ts):
        is_user = role == "user"
        return ft.Container(
            content=ft.Column([
                ft.Text("Ты" if is_user else "🤖 Коуч", size=11, weight=ft.FontWeight.BOLD,
                        color=ft.Colors.GREY),
                ft.Text(text, size=14),
                ft.Text(ts[:16] if ts else "", size=10, color=ft.Colors.GREY),
            ], spacing=4),
            padding=14, border_radius=16,
            bgcolor=ft.Colors.with_opacity(0.1 if is_user else 0.06,
                                           ft.Colors.TEAL if is_user else ft.Colors.BLACK),
            alignment=ft.Alignment(-1, 0),
        )

    def quick(self, prompt):
        self.input.value = prompt
        self.send(None)

    def send(self, e):
        msg = self.input.value.strip()
        if not msg: return
        data = load()
        data["chat_history"].append({
            "role": "user", "content": msg,
            "timestamp": datetime.now().isoformat(),
        })
        save(data)
        self.input.value = ""
        self.loading.visible = True
        if getattr(self, "_page", None):
            self.update()

        # Запрос к AI в отдельном потоке, чтобы не блокировать UI
        import threading
        def _call():
            answer, err = ask_coach(msg, data["chat_history"][:-1])
            data = load()
            if err:
                data["chat_history"].append({
                    "role": "assistant", "content": err,
                    "timestamp": datetime.now().isoformat(),
                })
            else:
                data["chat_history"].append({
                    "role": "assistant", "content": answer,
                    "timestamp": datetime.now().isoformat(),
                })
            save(data)
            self.loading.visible = False
            self.load_history()

        threading.Thread(target=_call, daemon=True).start()

    def clear_chat(self, e):
        data = load()
        data["chat_history"] = []
        save(data)
        self.load_history()

    def open_settings(self, e):
        data = load()
        key_field = ft.TextField(
            label="OpenAI API Key",
            value=data.get("openai_key", ""),
            password=True, can_reveal_password=True,
            border_radius=12,
        )
        model_dd = ft.Dropdown(
            label="Модель",
            value=data.get("coach_model", "gpt-4o-mini"),
            options=[
                ft.dropdown.Option("gpt-4o-mini", "GPT-4o mini (быстро и дёшево)"),
                ft.dropdown.Option("gpt-4o", "GPT-4o (умнее, дороже)"),
                ft.dropdown.Option("gpt-3.5-turbo", "GPT-3.5 Turbo (самый дешёвый)"),
            ],
            border_radius=12,
        )

        def save_settings(e):
            data = load()
            data["openai_key"] = key_field.value.strip()
            data["coach_model"] = model_dd.value
            save(data)
            dlg.open = False
            self.page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("Настройки AI-коуча"),
            content=ft.Column([
                ft.Text("Получи ключ на platform.openai.com/api-keys", size=13, color=ft.Colors.GREY),
                key_field,
                model_dd,
                ft.Text("💡 Ключ хранится только локально на твоём устройстве.", size=12, italic=True),
            ], tight=True, spacing=12),
            actions=[
                ft.TextButton("Отмена", on_click=lambda e: setattr(dlg, 'open', False) or self.page.update()),
                ft.ElevatedButton("Сохранить", on_click=save_settings),
            ],
        )
        self.page.overlay.append(dlg)
        dlg.open = True
        self.page.update()