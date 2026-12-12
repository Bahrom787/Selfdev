"""Keep SelfDev's data in the browser when the app runs as a static web site.

In the browser (Pyodide) Python files live only in memory and vanish on reload.
This module copies the data files to the browser's local storage after every
save and puts them back before the app starts. Desktop and mobile builds keep
using plain files and never touch this module's storage.
"""

import os
import sys

import storage

IS_BROWSER = sys.platform == "emscripten"
PREFIX = "selfdev:"


def _files():
    return {
        "data": storage.FILE,
        "backup": storage.backup_file(),
    }


async def restore_files(prefs):
    """Write the saved copies back to disk before storage.load() runs.

    ``prefs`` is ``page.shared_preferences`` (the browser's local storage).
    """
    restored = []
    for key, path in _files().items():
        try:
            text = await prefs.get(PREFIX + key)
        except Exception:  # storage unavailable, e.g. private mode
            text = None
        if isinstance(text, str) and text:
            folder = os.path.dirname(path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            restored.append(key)
    return restored


async def persist(prefs):
    """Copy the current data files into browser storage."""
    for key, path in _files().items():
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                await prefs.set(PREFIX + key, f.read())
    problem = storage.LAST_PROBLEM or {}
    corrupt = problem.get("corrupt_copy")
    if corrupt and os.path.exists(corrupt):
        with open(corrupt, "r", encoding="utf-8", errors="replace") as f:
            await prefs.set(PREFIX + "corrupt", f.read())


def attach(page, prefs):
    """Persist to browser storage after every save."""

    def saved():
        page.run_task(persist, prefs)

    storage.AFTER_SAVE.append(saved)
