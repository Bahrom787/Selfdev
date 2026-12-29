"""Small UI pieces shared by the library and the reader (covers, book cards, pills)
and the helper that runs network and file work off the UI thread."""

import asyncio
import hashlib
import os
import subprocess
import sys

import flet as ft

import ui
from library import catalog, files

IS_BROWSER = sys.platform == "emscripten"


def page_of(control):
    """The Flet page that shows ``control``, or None (not mounted, or a test)."""
    try:
        page = control.page
    except (RuntimeError, AttributeError):
        return None
    return page if isinstance(page, ft.Page) else None


def run_bg(control, work, done, *args):
    """Run ``work(*args)`` in a worker thread, then ``done(result, error)`` on the UI loop.

    Without a page (tests) everything runs at once, in order.
    """
    page = page_of(control)
    if page is None:
        try:
            result, error = work(*args), None
        except Exception as e:  # passed to done() to show the message
            result, error = None, e
        done(result, error)
        return

    async def runner():
        try:
            if IS_BROWSER:
                result, error = work(*args), None
            else:
                result, error = await asyncio.to_thread(work, *args), None
        except Exception as e:
            result, error = None, e
        try:
            done(result, error)
        except Exception as e:  # never let a UI callback kill the loop
            print("library: UI update failed:", e)

    page.run_task(runner)


def show_dialog(control, dialog):
    page = page_of(control)
    if page is not None:
        page.show_dialog(dialog)
    return dialog


def close_dialog(control):
    page = page_of(control)
    if page is not None:
        try:
            page.pop_dialog()
        except Exception:
            pass


def toast(control, text, ok=True):
    page = page_of(control)
    if page is not None:
        ui.toast(page, text, ok)


def launch(control, url):
    page = page_of(control)
    if page is None or not url:
        return

    async def go():
        await ft.UrlLauncher().launch_url(url)

    page.run_task(go)


def open_with_system(path):
    """Open a file in the system viewer (PDF). Returns False when that is not possible."""
    if not path or not os.path.exists(path) or IS_BROWSER:
        return False
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ pieces

def pill(text, selected=False, on_click=None, icon=None, data=None):
    color = ui.PRIMARY if selected else ui.MUTED
    row = [ft.Text(text, size=13, weight=ft.FontWeight.W_600, color=color, no_wrap=True)]
    if icon:
        row.insert(0, ft.Icon(icon, size=16, color=color))
    return ft.Container(
        ft.Row(row, spacing=6, tight=True),
        padding=ft.Padding(12, 7, 12, 7),
        border_radius=20,
        bgcolor=ft.Colors.with_opacity(0.14, ui.PRIMARY) if selected else None,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.5, ui.PRIMARY) if selected else ui.OUTLINE),
        on_click=on_click, ink=True, data=data,
    )


ACCESS_COLORS = {"full": ui.PRIMARY, "partial": ui.ACCENT, "borrow": ft.Colors.TERTIARY, "none": ui.MUTED}


def rights_badge(rec):
    """What may be done with the book; for books saved before rights were recorded, how it can be read."""
    if rec.get("local"):
        return ui.chip("Мой файл", ui.MUTED)
    rights = catalog.rights_of(rec)
    if rights:
        return ui.chip("Открытая лицензия" if rights["group"] == "open" else rights["label"],
                       ft.Colors.TERTIARY if rights["group"] == "open" else ui.PRIMARY)
    return access_badge(rec.get("access", "none"))


def access_badge(access):
    return ui.chip(catalog.access_label(access), ACCESS_COLORS.get(access, ui.MUTED))


def _placeholder(rec, compact=False):
    digest = int(hashlib.md5(rec.get("id", "").encode("utf-8")).hexdigest(), 16)
    colors = [(ft.Colors.PRIMARY_CONTAINER, ft.Colors.ON_PRIMARY_CONTAINER),
              (ft.Colors.SECONDARY_CONTAINER, ft.Colors.ON_SECONDARY_CONTAINER),
              (ft.Colors.SURFACE_CONTAINER_HIGH, ft.Colors.ON_SURFACE)]
    bg, fg = colors[digest % len(colors)]
    author = (rec.get("authors") or [""])[0]
    items = [ft.Icon(ft.Icons.MENU_BOOK_ROUNDED, color=fg, size=18 if compact else 26)]
    if not compact:
        items += [ft.Text(rec.get("title", ""), size=12, weight=ft.FontWeight.W_700, color=fg, max_lines=4,
                          overflow=ft.TextOverflow.ELLIPSIS, text_align=ft.TextAlign.CENTER),
                  ft.Text(author, size=10, color=fg, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS,
                          text_align=ft.TextAlign.CENTER)]
    return ft.Container(
        ft.Column(items, spacing=6, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                  alignment=ft.MainAxisAlignment.CENTER),
        bgcolor=bg, padding=8, alignment=ft.Alignment.CENTER, expand=True,
    )


def cover(rec, width=None, height=None, expand=False, compact=False):
    """Book cover: the picture loads only when the card is built (lists and grids build lazily)."""
    placeholder = _placeholder(rec, compact)
    content = placeholder
    src = rec.get("cover")
    if not src and str(rec.get("id", "")).startswith("local:"):
        src = files.read_cover(rec["id"])  # picture from the uploaded file itself
    if src:
        content = ft.Image(src=src, fit=ft.BoxFit.COVER, error_content=_placeholder(rec, compact),
                           fade_in_animation=ft.Animation(220, ft.AnimationCurve.EASE_OUT) if ui.motion() else None,
                           width=width, height=height, semantics_label=rec.get("title"))
    return ft.Container(content, width=width, height=height, expand=expand, border_radius=10,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH)


def authors_text(rec):
    return ", ".join(rec.get("authors") or []) or "Автор неизвестен"


def book_card(rec, on_open, width=None, progress=None):
    """Vertical card for grids and shelves: cover, title, author, access."""
    meta = [ft.Text(rec.get("title", ""), size=13, weight=ft.FontWeight.W_700, max_lines=2,
                    overflow=ft.TextOverflow.ELLIPSIS),
            ui.muted(authors_text(rec), 11, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)]
    if progress is not None:
        meta.append(ft.ProgressBar(value=max(0.0, min(1.0, progress)), color=ui.PRIMARY, bar_height=4,
                                   border_radius=2, bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY)))
    else:
        dot = ACCESS_COLORS.get(rec.get("access"), ui.MUTED)
        lang = (rec.get("lang") or "").upper()
        meta.append(ft.Row([
            ft.Container(width=8, height=8, border_radius=4, bgcolor=dot),
            ui.muted((catalog.rights_of(rec) or {}).get("label") or catalog.access_label(rec.get("access")), 10, expand=True, max_lines=1,
                     overflow=ft.TextOverflow.ELLIPSIS),
            ui.muted(lang, 10),
        ], spacing=5, vertical_alignment=ft.CrossAxisAlignment.CENTER))
    if rec.get("mature"):
        meta.insert(0, ui.chip("18+", ft.Colors.ERROR))
    return ui.card(
        ft.Column([cover(rec, expand=True)] + meta, spacing=6),
        padding=8, interactive=True, on_click=lambda e: on_open(rec), width=width,
        tooltip=rec.get("title"),
    )


def skeleton_card(width=None):
    block = lambda h, w=None: ft.Container(height=h, width=w, border_radius=6,  # noqa: E731
                                           bgcolor=ft.Colors.with_opacity(0.10, ft.Colors.ON_SURFACE))
    body = ft.Column([
        ft.Container(expand=True, border_radius=10, bgcolor=ft.Colors.with_opacity(0.10, ft.Colors.ON_SURFACE)),
        block(12), block(10, 70), block(8, 90),
    ], spacing=8)
    shimmer = ft.Shimmer(content=body, base_color=ft.Colors.with_opacity(0.10, ft.Colors.ON_SURFACE),
                         highlight_color=ft.Colors.with_opacity(0.22, ft.Colors.ON_SURFACE)) if ui.motion() else body
    return ui.card(shimmer, padding=8, width=width)


def shelf_strip(records, on_open, loading=False, progress=None, height=262):
    """Horizontal, lazily built row of book cards (or skeletons while loading)."""
    if loading:
        controls = [skeleton_card(138) for _ in range(6)]
    else:
        controls = [book_card(r, on_open, width=138, progress=(progress(r) if progress else None)) for r in records]
    return ft.ListView(controls, horizontal=True, height=height, spacing=12, build_controls_on_demand=True)


def book_row(rec, on_open, trailing=None, subtitle=None, progress=None):
    """Compact list row with a small cover (shelves on phones)."""
    lines = [ft.Text(rec.get("title", ""), size=15, weight=ft.FontWeight.W_700, max_lines=2,
                     overflow=ft.TextOverflow.ELLIPSIS),
             ui.muted(subtitle or authors_text(rec), 12, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)]
    if progress is not None:
        lines.append(ft.Row([
            ft.ProgressBar(value=max(0.0, min(1.0, progress)), color=ui.PRIMARY, bar_height=5, border_radius=3,
                           bgcolor=ft.Colors.with_opacity(0.12, ui.PRIMARY), expand=True),
            ui.muted(f"{round(progress * 100)}%", 11),
        ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))
    row = [ft.Container(cover(rec, 52, 76, compact=True), on_click=lambda e: on_open(rec)),
           ft.Container(ft.Column(lines, spacing=4), expand=True, on_click=lambda e: on_open(rec))]
    if trailing is not None:
        row.append(trailing)
    return ui.card(ft.Row(row, spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=10)
