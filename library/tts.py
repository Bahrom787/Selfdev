"""Reading aloud with the voice of the operating system.

macOS: ``say``; Windows: System.Speech through PowerShell; Linux: ``espeak``,
``espeak-ng`` or ``spd-say``. The text is passed on standard input or as a
separate argument, never through a shell.
"""

import shutil
import subprocess
import sys

_process = None


def engine():
    """Name of the available speech engine, or None."""
    if sys.platform == "darwin" and shutil.which("say"):
        return "say"
    if sys.platform.startswith("win") and (shutil.which("powershell") or shutil.which("pwsh")):
        return "powershell"
    for name in ("espeak-ng", "espeak", "spd-say"):
        if shutil.which(name):
            return name
    return None


def available():
    return engine() is not None


def _voice_arg(name, lang):
    if name in ("espeak", "espeak-ng") and lang:
        return ["-v", lang]
    if name == "spd-say" and lang:
        return ["-l", lang]
    return []


def speak(text, lang=""):
    """Start reading ``text`` aloud. Returns False when the system has no voice."""
    global _process
    stop()
    name = engine()
    text = (text or "").strip()[:20000]
    if not name or not text:
        return False
    flags = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform.startswith("win") else {}
    if name == "say":
        args, stdin = ["say", "-f", "-"], text
    elif name == "powershell":
        exe = shutil.which("powershell") or shutil.which("pwsh")
        script = ("[Console]::InputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; "
                  "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  "$s.Speak([Console]::In.ReadToEnd())")
        args, stdin = [exe, "-NoProfile", "-NonInteractive", "-Command", script], text
    elif name == "spd-say":
        args, stdin = ["spd-say", "-w", *_voice_arg(name, lang), "--", text[:4000]], None
    else:
        args, stdin = [name, *_voice_arg(name, lang), "--stdin"], text
    try:
        _process = subprocess.Popen(args, stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        if stdin:
            _process.stdin.write(stdin.encode("utf-8"))
            _process.stdin.close()
    except OSError:
        _process = None
        return False
    return True


def speaking():
    return _process is not None and _process.poll() is None


def stop():
    global _process
    if _process is not None and _process.poll() is None:
        try:
            _process.terminate()
        except OSError:
            pass
    _process = None
