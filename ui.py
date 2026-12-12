"""Shared look and small animated pieces for SelfDev.

The effects follow the redesign references and are rebuilt with plain Flet:
Magic UI (Bento Grid, Grid Pattern, Blur Fade, Border Beam, Marquee),
Eldora UI (Word Pull Up, interactive cards), Animata (button and list
feedback) and Uiverse (glass card, theme toggle).
"""

import asyncio
import math

import flet as ft
import flet.canvas as cv

PRIMARY = ft.Colors.PRIMARY
ACCENT = ft.Colors.SECONDARY  # the second and last bright accent
MUTED = ft.Colors.ON_SURFACE_VARIANT  # readable grey in both themes
OUTLINE = ft.Colors.OUTLINE_VARIANT
RADIUS = 16
GAP = 16

LIGHT_SCHEME = ft.ColorScheme(
    primary="#0F766E", on_primary="#FFFFFF",
    primary_container="#CCFBF1", on_primary_container="#053B36",
    secondary="#B45309", on_secondary="#FFFFFF",
    secondary_container="#FEF3C7", on_secondary_container="#451A03",
    surface="#F7FAF9", on_surface="#14201F", on_surface_variant="#3F4B49",
    surface_container_lowest="#FFFFFF", surface_container_low="#FFFFFF",
    surface_container="#EEF3F2", surface_container_high="#E6ECEB",
    outline="#6B7876", outline_variant="#CBD5D3", error="#B42318",
)
DARK_SCHEME = ft.ColorScheme(
    primary="#5EEAD4", on_primary="#042F2B",
    primary_container="#115E59", on_primary_container="#CCFBF1",
    secondary="#FBBF24", on_secondary="#3B2300",
    secondary_container="#78350F", on_secondary_container="#FEF3C7",
    surface="#0D1617", on_surface="#E6EEED", on_surface_variant="#B3C2C0",
    surface_container_lowest="#091112", surface_container_low="#142022",
    surface_container="#18262A", surface_container_high="#1F2F33",
    outline="#8A9997", outline_variant="#2E3F42", error="#FDA29B",
)


def theme(scheme):
    return ft.Theme(color_scheme_seed=ft.Colors.TEAL, color_scheme=scheme, use_material3=True)


# ---------------------------------------------------------------- motion

_MOTION = {"enabled": True}


def motion():
    return _MOTION["enabled"]


def set_motion(enabled):
    _MOTION["enabled"] = bool(enabled)


def anim(ms=260, curve=ft.AnimationCurve.EASE_OUT_CUBIC):
    return ft.Animation(ms, curve) if motion() else None


def update_if_mounted(control):
    try:
        control.update()
    except (RuntimeError, AssertionError, AttributeError):
        pass


def run_later(control, coro_fn):
    """Run an async effect on the page that owns ``control``, if any."""
    try:
        page = control.page
    except (RuntimeError, AttributeError):
        return
    if page is not None:
        page.run_task(coro_fn)


def settle(control, delay=0.04):
    """Animate a control from its start state (scale/opacity/offset) to rest."""
    if not motion():
        control.scale, control.opacity, control.offset = 1, 1, ft.Offset(0, 0)
        return

    async def go():
        await asyncio.sleep(delay)
        control.scale, control.opacity, control.offset = 1, 1, ft.Offset(0, 0)
        update_if_mounted(control)

    run_later(control, go)


def pop(control, scale=1.04):
    """Short "it worked" bump, used when a task or habit is checked."""
    if motion():
        control.scale = scale
        control.animate_scale = ft.Animation(220, ft.AnimationCurve.EASE_OUT_BACK)
        settle(control, 0.12)


def prepare_reveal(controls):
    """Blur Fade: hide cards before the first show, slightly lowered."""
    for c in controls:
        c.opacity = 0
        c.offset = ft.Offset(0, 0.06)
        c.animate_opacity = ft.Animation(420, ft.AnimationCurve.EASE_OUT)
        c.animate_offset = ft.Animation(480, ft.AnimationCurve.EASE_OUT_CUBIC)


async def reveal(controls, step=0.06):
    for c in controls:
        c.opacity = 1
        c.offset = ft.Offset(0, 0)
        update_if_mounted(c)
        await asyncio.sleep(step)


# ------------------------------------------------------------ typography

def muted(text, size=13, **kw):
    return ft.Text(text, size=size, color=MUTED, **kw)


def heading(text, subtitle=None, size=28):
    items = [ft.Text(text, size=size, weight=ft.FontWeight.W_700)]
    if subtitle:
        items.append(muted(subtitle, 14))
    return ft.Column(items, spacing=4)


def section_title(text, trailing=None):
    row = [ft.Text(text, size=17, weight=ft.FontWeight.W_700, expand=True)]
    if trailing is not None:
        row.append(trailing)
    return ft.Row(row, vertical_alignment=ft.CrossAxisAlignment.CENTER)


# --------------------------------------------------------------- buttons

def _button_style(bg=None, fg=None, tint=PRIMARY):
    style = ft.ButtonStyle(
        shape=ft.RoundedRectangleBorder(radius=12),
        padding=ft.Padding.symmetric(horizontal=18, vertical=12),
        animation_duration=160,
        overlay_color={
            ft.ControlState.HOVERED: ft.Colors.with_opacity(0.10, fg or tint),
            ft.ControlState.PRESSED: ft.Colors.with_opacity(0.20, fg or tint),
            ft.ControlState.FOCUSED: ft.Colors.with_opacity(0.14, fg or tint),
        },
        side={ft.ControlState.FOCUSED: ft.BorderSide(2, tint)},
        text_style=ft.TextStyle(size=15, weight=ft.FontWeight.W_600),
    )
    if bg:
        style.bgcolor = {ft.ControlState.DEFAULT: bg, ft.ControlState.DISABLED: ft.Colors.with_opacity(0.12, ft.Colors.ON_SURFACE)}
    if fg:
        style.color = {ft.ControlState.DEFAULT: fg, ft.ControlState.DISABLED: ft.Colors.with_opacity(0.45, ft.Colors.ON_SURFACE)}
    return style


def primary_button(text, on_click=None, icon=None, **kw):
    return ft.FilledButton(text, icon=icon, on_click=on_click, height=kw.pop("height", 46),
                           style=_button_style(PRIMARY, ft.Colors.ON_PRIMARY), **kw)


def accent_button(text, on_click=None, icon=None, **kw):
    return ft.FilledButton(text, icon=icon, on_click=on_click, height=kw.pop("height", 46),
                           style=_button_style(ACCENT, ft.Colors.ON_SECONDARY, ACCENT), **kw)


def secondary_button(text, on_click=None, icon=None, **kw):
    style = _button_style(fg=PRIMARY)
    style.side = {
        ft.ControlState.DEFAULT: ft.BorderSide(1.5, ft.Colors.OUTLINE),
        ft.ControlState.HOVERED: ft.BorderSide(1.5, PRIMARY),
        ft.ControlState.FOCUSED: ft.BorderSide(2, PRIMARY),
        ft.ControlState.DISABLED: ft.BorderSide(1, OUTLINE),
    }
    return ft.OutlinedButton(text, icon=icon, on_click=on_click, height=kw.pop("height", 46), style=style, **kw)


def quiet_button(text, on_click=None, icon=None, danger=False, **kw):
    color = ft.Colors.ERROR if danger else PRIMARY
    return ft.TextButton(text, icon=icon, on_click=on_click, height=kw.pop("height", 40),
                         style=_button_style(fg=color, tint=color), **kw)


def icon_button(icon, tooltip, on_click=None, danger=False):
    return ft.IconButton(
        icon, tooltip=tooltip, on_click=on_click,
        icon_color=ft.Colors.ERROR if danger else MUTED,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
    )


# ---------------------------------------------------------------- fields

def field(label, **kw):
    kw.setdefault("border_radius", 12)
    return ft.TextField(
        label=label,
        border_color=ft.Colors.OUTLINE,
        focused_border_color=PRIMARY,
        focused_border_width=2,
        cursor_color=PRIMARY,
        error_style=ft.TextStyle(color=ft.Colors.ERROR, weight=ft.FontWeight.W_600),
        **kw,
    )


class SavedNote(ft.Row):
    """Inline "Сохранено" line with a check mark, shown after a save."""

    def __init__(self, text="Сохранено"):
        self.label = ft.Text(text, color=PRIMARY, weight=ft.FontWeight.W_600)
        super().__init__(
            [ft.Icon(ft.Icons.CHECK_CIRCLE, color=PRIMARY, size=20), self.label],
            spacing=6, visible=False, tight=True,
        )

    def show(self, text=None):
        if text:
            self.label.value = text
        self.visible = True
        update_if_mounted(self)

    def hide(self):
        self.visible = False


def toast(page, text, ok=True):
    color = PRIMARY if ok else ft.Colors.ERROR
    page.show_dialog(ft.SnackBar(
        ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE if ok else ft.Icons.ERROR_OUTLINE, color=color),
                ft.Text(text, expand=True)], spacing=10),
        behavior=ft.SnackBarBehavior.FLOATING,
        show_close_icon=not ok,
        duration=ft.Duration(seconds=4 if ok else 8),
    ))


# ----------------------------------------------------------------- cards

def card(content, *, col=None, padding=18, tint=None, glass=False, interactive=False,
         on_click=None, **kw):
    """Bento card. ``interactive`` adds the hover lift (desktop) and press ink (touch)."""
    if glass:
        bg = ft.Colors.with_opacity(0.72, ft.Colors.SURFACE_CONTAINER_LOW)
    elif tint:
        bg = ft.Colors.with_opacity(0.10, tint)
    else:
        bg = ft.Colors.SURFACE_CONTAINER_LOW
    c = ft.Container(
        content=content,
        padding=padding,
        border_radius=RADIUS,
        bgcolor=bg,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.55, tint) if tint and glass else OUTLINE),
        blur=ft.Blur(14, 14) if glass else None,
        on_click=on_click,
        ink=on_click is not None,
        col=col if col is not None else 12,
        **kw,
    )
    if interactive:
        c.animate_scale = ft.Animation(180, ft.AnimationCurve.EASE_OUT)
        c.animate = ft.Animation(180, ft.AnimationCurve.EASE_OUT)

        def hover(e):
            on = e.data in (True, "true")
            if motion():
                c.scale = 1.015 if on else 1
            c.shadow = ft.BoxShadow(blur_radius=24, spread_radius=-6, offset=ft.Offset(0, 10),
                                    color=ft.Colors.with_opacity(0.18, ft.Colors.SHADOW)) if on else None
            update_if_mounted(c)

        c.on_hover = hover
    return c


def chip(text, color=PRIMARY):
    return ft.Container(
        ft.Text(text, size=12, weight=ft.FontWeight.W_600, color=color),
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        border_radius=20,
        bgcolor=ft.Colors.with_opacity(0.12, color),
    )


def empty_state(icon, text, action=None):
    items = [ft.Icon(icon, size=36, color=MUTED), muted(text, 14, text_align=ft.TextAlign.CENTER)]
    if action is not None:
        items.append(action)
    return ft.Container(
        ft.Column(items, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
        padding=24, alignment=ft.Alignment.CENTER,
        border_radius=RADIUS,
        border=ft.Border.all(1, OUTLINE),
    )


# -------------------------------------------------------------- effects

class WordPullUp(ft.Row):
    """Eldora UI Word Pull Up: the greeting rises word by word, once."""

    def __init__(self, text, size=34, animate_in=True):
        self.words = [
            ft.Text(word, size=size, weight=ft.FontWeight.W_800,
                    opacity=0 if animate_in else 1,
                    offset=ft.Offset(0, 0.45) if animate_in else ft.Offset(0, 0),
                    animate_opacity=ft.Animation(380, ft.AnimationCurve.EASE_OUT),
                    animate_offset=ft.Animation(460, ft.AnimationCurve.EASE_OUT_BACK))
            for word in text.split()
        ]
        super().__init__(self.words, wrap=True, spacing=10, run_spacing=0)

    async def play(self, step=0.09):
        for word in self.words:
            word.opacity, word.offset = 1, ft.Offset(0, 0)
            update_if_mounted(word)
            await asyncio.sleep(step)


class GridPattern(cv.Canvas):
    """Magic UI Grid Pattern: faint square grid behind the content."""

    def __init__(self, step=36, **kw):
        self.step = step
        super().__init__(shapes=[], on_resize=self._draw, expand=True, **kw)

    def _draw(self, e):
        paint = ft.Paint(color=ft.Colors.with_opacity(0.10, "#7A8A88"), stroke_width=1)
        w, h, s = e.width, e.height, self.step
        self.shapes = (
            [cv.Line(x, 0, x, h, paint=paint) for x in range(0, int(w) + s, s)]
            + [cv.Line(0, y, w, y, paint=paint) for y in range(0, int(h) + s, s)]
        )
        update_if_mounted(self)


class ThemeToggle(ft.Container):
    """Uiverse-style switch: a pill with a sliding sun/moon knob."""

    def __init__(self, dark, on_toggle):
        self.on_toggle = on_toggle
        self.knob_icon = ft.Icon(ft.Icons.LIGHT_MODE, size=16)
        self.knob = ft.Container(
            self.knob_icon, width=26, height=26, top=3, border_radius=13,
            alignment=ft.Alignment.CENTER,
            animate_position=ft.Animation(220, ft.AnimationCurve.EASE_OUT_BACK),
            shadow=ft.BoxShadow(blur_radius=6, color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK)),
        )
        super().__init__(
            ft.Stack([self.knob], width=60, height=32),
            width=60, height=32, border_radius=16, on_click=self._click,
            animate=ft.Animation(220, ft.AnimationCurve.EASE_OUT), ink=False,
        )
        self.set_dark(dark)

    def set_dark(self, dark):
        self.dark = dark
        self.knob.left = 31 if dark else 3
        self.knob.bgcolor = "#1E293B" if dark else "#FFFFFF"
        self.knob_icon.icon = ft.Icons.DARK_MODE if dark else ft.Icons.LIGHT_MODE
        self.knob_icon.color = "#FBBF24" if dark else "#D97706"
        self.bgcolor = "#334155" if dark else "#BFE9E3"
        self.border = ft.Border.all(1, "#475569" if dark else "#8FD3CA")
        self.tooltip = "Включить светлую тему" if dark else "Включить тёмную тему"

    def _click(self, e):
        self.set_dark(not self.dark)
        update_if_mounted(self)
        self.on_toggle(e)


class BorderBeam(ft.Container):
    """Magic UI Border Beam: a light runs around the active timer.

    Running: the beam turns and the frame softly glows. Paused: a still frame.
    """

    def __init__(self, content, size=276, color=PRIMARY, width=3):
        self.size = size
        self.color = color
        self._angle = 0.0
        self._running = False
        self.beam = ft.Container(
            width=size, height=size, shape=ft.BoxShape.CIRCLE, left=0, top=0,
            opacity=0, animate_opacity=ft.Animation(260),
            rotate=ft.Rotate(0, alignment=ft.Alignment.CENTER),
            animate_rotation=ft.Animation(3000, ft.AnimationCurve.LINEAR),
        )
        self.inner = ft.Container(
            content, left=width, top=width, width=size - 2 * width, height=size - 2 * width,
            shape=ft.BoxShape.CIRCLE, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            alignment=ft.Alignment.CENTER,
        )
        super().__init__(
            ft.Stack([self.beam, self.inner], width=size, height=size),
            width=size, height=size, shape=ft.BoxShape.CIRCLE,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            animate=ft.Animation(300, ft.AnimationCurve.EASE_OUT),
        )
        self.set_color(color)

    def set_color(self, color):
        self.color = color
        self.bgcolor = ft.Colors.with_opacity(0.30, color)
        self.beam.gradient = ft.SweepGradient(
            colors=[ft.Colors.with_opacity(0, color), ft.Colors.with_opacity(0, color),
                    color, ft.Colors.with_opacity(0, color)],
            stops=[0, 0.55, 0.85, 1],
        )
        self._paint()

    def _paint(self):
        self.beam.opacity = 1 if self._running else 0
        self.shadow = ft.BoxShadow(blur_radius=34, spread_radius=1,
                                   color=ft.Colors.with_opacity(0.35, self.color)) if self._running else None

    @property
    def running(self):
        return self._running

    def set_running(self, running):
        if running == self._running:
            return
        self._running = running
        self._paint()
        update_if_mounted(self)
        if running and motion():
            run_later(self, self._spin)

    async def _spin(self):
        while self._running and motion():
            self._angle += 2 * math.pi
            self.beam.rotate = ft.Rotate(self._angle, alignment=ft.Alignment.CENTER)
            update_if_mounted(self.beam)
            await asyncio.sleep(3)
