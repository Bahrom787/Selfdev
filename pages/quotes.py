import flet as ft
import random

QUOTES = [
    ("«Путь в тысячу ли начинается с первого шага.»", "Лао-цзы"),
    ("«Мы — то, что мы делаем постоянно.»", "Аристотель"),
    ("«Дисциплина — мост между целями и достижениями.»", "Джим Рон"),
    ("«Не бойся идти медленно, бойся стоять на месте.»", "Китайская пословица"),
    ("«Успех — это сумма маленьких усилий, повторяемых день за днём.»", "Роберт Кольер"),
    ("«Ты сильнее, чем думаешь.»", "SelfDev"),
]

class QuotesPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, alignment=ft.MainAxisAlignment.CENTER)
        self.quote_text = ft.Text(size=22, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER)
        self.author = ft.Text(size=14, color=ft.Colors.GREY, text_align=ft.TextAlign.CENTER)
        self.controls = [
            self.quote_text, self.author,
            ft.ElevatedButton("Новая цитата ✨", on_click=self.next),
        ]
        self.next(None)

    def next(self, e):
        q, a = random.choice(QUOTES)
        self.quote_text.value = q
        self.author.value = f"— {a}"
        if getattr(self, "_page", None):
            self.update()