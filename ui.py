def update_if_mounted(control):
    try:
        control.update()
    except RuntimeError:
        pass


def open_overlay(page, control):
    if control not in page.overlay:
        page.overlay.append(control)
    control.open = True
    page.update()
