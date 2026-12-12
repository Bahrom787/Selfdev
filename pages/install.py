import flet as ft

WEB_URL = "https://bahrom787.github.io/Selfdev/"


class InstallPage(ft.Column):
    def __init__(self):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO, spacing=12)
        self.controls = [
            ft.Text("Установка SelfDev", size=28, weight=ft.FontWeight.W_700),
            ft.Text("Проще всего открыть веб-версию и добавить её на главный экран, как приложение."),
            self._web(),
            self._platform("Android", ft.Icons.ANDROID, "flet build apk", "Для Google Play: flet build aab"),
            self._platform("iPhone / iPad", ft.Icons.PHONE_IPHONE, "flet build ipa",
                           "Для сборки нужны macOS и Xcode, для установки на устройство — подпись."),
            self._platform("Windows", ft.Icons.COMPUTER, "flet build windows"),
        ]

    @staticmethod
    def _web():
        return ft.Container(
            content=ft.Column([
                ft.Row([ft.Icon(ft.Icons.PUBLIC), ft.Text("Веб-версия", weight=ft.FontWeight.BOLD)]),
                ft.Text(WEB_URL, selectable=True, color=ft.Colors.PRIMARY),
                ft.Text("Android: откройте ссылку в Chrome, меню ⋮ → «Установить приложение»."),
                ft.Text("iPhone: откройте ссылку в Safari, «Поделиться» → «На экран „Домой“»."),
                ft.Text("Компьютер: в Chrome или Edge значок установки справа в адресной строке."),
                ft.Text("Записи хранятся в этом браузере. Перед сменой устройства сделайте резервную копию в «Настройках»."),
            ]),
            padding=16,
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.TEAL),
        )

    @staticmethod
    def _platform(title, icon, command, detail=None):
        controls = [
            ft.Row([ft.Icon(icon), ft.Text(title, weight=ft.FontWeight.BOLD)]),
            ft.Text(command, selectable=True),
        ]
        if detail:
            controls.append(ft.Text(detail))
        return ft.Container(
            content=ft.Column(controls),
            padding=16,
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.TEAL),
        )
