import flet as ft

TIPS = [
    "🌿 Сделай 10 медленных вдохов и выдохов",
    "💧 Выпей стакан воды — обезвоживание усиливает стресс",
    "🚶 Выйди на 10-минутную прогулку без телефона",
    "📵 Устрой цифровой детокс на 1 час",
    "🛌 Ложись спать до 23:00 сегодня",
    "📝 Запиши 3 вещи, за которые ты благодарен",
    "🎵 Включи любимую спокойную музыку",
]

class BurnoutPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.mood = ft.Slider(min=1, max=10, divisions=9, label="{value}")
        self.result = ft.Text(size=16)
        self.controls = [
            ft.Text("Анти-выгорание 🧘", size=24, weight=ft.FontWeight.BOLD),
            ft.Text("Оцени своё состояние (1 — ужасно, 10 — отлично):"),
            self.mood,
            ft.ElevatedButton("Получить совет", on_click=self.give_tip),
            self.result,
            ft.Divider(),
            ft.Text("Базовые практики:", weight=ft.FontWeight.BOLD),
        ]
        for t in TIPS:
            self.controls.append(ft.Text(t, size=14))

    def give_tip(self, e):
        val = int(self.mood.value)
        if val <= 3:
            self.result.value = "🫂 Тебе сейчас тяжело. Сделай паузу, поговори с близким человеком. Отдых — это не слабость."
        elif val <= 6:
            self.result.value = "🌱 Ты держишься. Попробуй технику 4-7-8: вдох 4 сек, задержка 7, выдох 8."
        else:
            self.result.value = "☀️ Отличное состояние! Закрепи его — поделись энергией с кем-то."
        if getattr(self, "_page", None):
            self.update()