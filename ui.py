def update_if_mounted(control):
    try:
        control.update()
    except RuntimeError:
        pass
