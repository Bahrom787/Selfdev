import flet as ft
import flet.canvas as cv
from storage import load, save
from ui import update_if_mounted

ZONES = [
    ("Здоровье", "health", ft.Colors.RED),
    ("Карьера", "career", ft.Colors.BLUE),
    ("Любовь", "love", ft.Colors.PINK),
    ("Семья", "family", ft.Colors.PURPLE),
    ("Друзья", "friends", ft.Colors.ORANGE),
    ("Финансы", "money", ft.Colors.GREEN),
    ("Рост", "growth", ft.Colors.TEAL),
    ("Отдых", "fun", ft.Colors.AMBER),
]

class BalancePage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.sliders = {}
        
        # Создаём контейнер для колеса заранее
        self.wheel_container = ft.Container(
            height=300, 
            alignment=ft.Alignment(0, 0)
        )
        
        sliders_col = ft.Column(spacing=12)
        for name, key, color in ZONES:
            s = ft.Slider(min=0, max=10, divisions=10, label="{value}")
            self.sliders[key] = s
            sliders_col.controls.append(ft.Row([
                ft.Text(name, width=100, weight=ft.FontWeight.W_500),
                ft.Container(content=s, expand=True, bgcolor=ft.Colors.with_opacity(0.1, color), border_radius=12),
            ]))

        self.controls = [
            ft.Text("Колесо баланса ", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Оцени каждую сферу жизни от 0 до 10", size=14, color=ft.Colors.ON_SURFACE_VARIANT),
            sliders_col,
            ft.FilledButton("Сохранить и построить колесо", on_click=self.save, height=48),
            self.wheel_container,  # Используем уже созданный контейнер
        ]
        self.load()

    def load(self):
        data = load()
        for key, s in self.sliders.items():
            s.value = data["balance"].get(key, 5)
        self.draw_wheel()
        update_if_mounted(self)

    def save(self, e):
        data = load()
        for key, s in self.sliders.items():
            data["balance"][key] = int(s.value)
        save(data)
        self.draw_wheel()

    def draw_wheel(self):
        import math
        data = load()
        size = 260
        center = size / 2
        max_r = center - 10

        shapes = []
        # Круги-ориентиры
        for r in [0.25, 0.5, 0.75, 1.0]:
            shapes.append(cv.Circle(
                center, center, max_r*r,
                paint=ft.Paint(
                    style=ft.PaintingStyle.STROKE,
                    stroke_width=1,
                    color=ft.Colors.with_opacity(0.2, ft.Colors.GREY),
                ),
            ))

        n = len(ZONES)
        for i, (name, key, color) in enumerate(ZONES):
            val = data["balance"].get(key, 5) / 10
            a1 = 2 * math.pi * i / n - math.pi/2
            a2 = 2 * math.pi * (i+1) / n - math.pi/2
            # Линия-разделитель
            shapes.append(cv.Line(
                center, center,
                center + max_r*math.cos(a1), center + max_r*math.sin(a1),
                paint=ft.Paint(stroke_width=1, color=ft.Colors.with_opacity(0.3, ft.Colors.GREY)),
            ))
            # Точка-значение
            r = max_r * val
            shapes.append(cv.Circle(
                center + r*math.cos((a1+a2)/2),
                center + r*math.sin((a1+a2)/2),
                6,
                paint=ft.Paint(color=color),
            ))

        self.wheel_container.content = cv.Canvas(shapes, width=size, height=size)
        update_if_mounted(self)
