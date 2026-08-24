import flet as ft
import qrcode
import os

INSTALL_DIR = "assets/install"

def make_qr(data: str, filename: str):
    os.makedirs(INSTALL_DIR, exist_ok=True)
    path = os.path.join(INSTALL_DIR, filename)
    img = qrcode.make(data, box_size=10, border=2)
    img.save(path)
    return path

class InstallPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)

        # Ссылки — замени на свои реальные после сборки
        win_url = "https://github.com/yourname/selfdev/releases/latest/download/selfdev.exe"
        ios_url = "https://testflight.apple.com/join/yourcode"  # или https://yourdomain.com/selfdev

        win_qr = make_qr(win_url, "win.png")
        ios_qr = make_qr(ios_url, "ios.png")

        def card(title, icon, qr_path, url, hint):
            return ft.Container(
                content=ft.Column([
                    ft.Row([ft.Icon(icon, size=28), ft.Text(title, size=20, weight=ft.FontWeight.BOLD)]),
                    ft.Image(src=qr_path, width=200, height=200, border_radius=12),
                    ft.Text(url, size=11, color=ft.Colors.GREY, no_wrap=True, max_lines=1),
                    ft.Text(hint, size=13, text_align=ft.TextAlign.CENTER),
                ], spacing=12, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                padding=24, border_radius=20,
                bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.BLACK),
                alignment=ft.Alignment(0, 0),
            )

        self.controls = [
            ft.Text("Установить приложение 📲", size=28, weight=ft.FontWeight.BOLD),
            ft.Text("Отсканируй QR-код нужным устройством", size=14, color=ft.Colors.GREY),
            card("Windows", ft.Icons.COMPUTER, win_qr, win_url,
                 "Скачай .exe и запусти установщик"),
            card("iPhone / iPad", ft.Icons.PHONE_IPHONE, ios_qr, ios_url,
                 "Откроется TestFlight или Safari"),
            ft.Container(
                content=ft.Column([
                    ft.Text("💡 Как собрать самому:", weight=ft.FontWeight.BOLD),
                    ft.Text("Windows:  flet build exe", size=13),
                    ft.Text("iPhone:   flet build ipa", size=13),
                    ft.Text("Web:      flet run --web", size=13),
                ], spacing=4),
                padding=16, border_radius=16,
                bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.TEAL),
            ),
        ]