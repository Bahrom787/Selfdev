"""Polite HTTP for the library: one request per second per site, a 24-hour cache
of JSON/text answers on disk, friendly Russian error messages.

Works with ``urllib`` on the desktop and with ``pyodide.http.open_url`` in the
browser build (``sys.platform == "emscripten"``), where threads are not used.
"""

import hashlib
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import storage

USER_AGENT = "SelfDev-Library/1.0"
TIMEOUT = 20
MIN_INTERVAL = 1.0  # seconds between two requests to the same site
CACHE_TTL = 24 * 3600
COOLDOWN_429 = 60  # after "too many requests" the site is left alone for a minute
IS_BROWSER = sys.platform == "emscripten"

_lock = threading.Lock()
_host_locks = {}
_last_request = {}
_blocked_until = {}


class FetchError(Exception):
    """A network problem, with a message that can be shown to the person."""


class RateLimited(FetchError):
    """The source asked to slow down."""


def forget_limit(url):
    """Try a source again before its minute of rest is over (the caller has waited itself)."""
    _blocked_until.pop(_host(url), None)


def data_dir():
    return os.path.abspath(os.path.dirname(storage.FILE) or ".")


def cache_dir():
    return os.path.join(data_dir(), "library_cache")


def _host(url):
    return urllib.parse.urlsplit(url).netloc.lower()


def _host_lock(host):
    with _lock:
        if host not in _host_locks:
            _host_locks[host] = threading.Lock()
        return _host_locks[host]


def _throttle(host):
    """Wait so that the same site gets at most one request per MIN_INTERVAL."""
    blocked = _blocked_until.get(host, 0)
    if blocked > time.monotonic():
        raise RateLimited("Источник временно ограничил запросы. Попробуйте через минуту.")
    wait = _last_request.get(host, 0) + MIN_INTERVAL - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_request[host] = time.monotonic()


def _cache_path(url):
    return os.path.join(cache_dir(), hashlib.sha1(url.encode("utf-8")).hexdigest() + ".json")


def cache_get(url, ttl=CACHE_TTL):
    path = _cache_path(url)
    try:
        with open(path, "r", encoding="utf-8") as f:
            entry = json.load(f)
        if time.time() - entry["t"] <= ttl:
            return entry["body"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def cache_put(url, body):
    try:
        os.makedirs(cache_dir(), exist_ok=True)
        tmp = _cache_path(url) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"t": time.time(), "url": url, "body": body}, f, ensure_ascii=False)
        os.replace(tmp, _cache_path(url))
    except OSError:
        pass  # a cache that cannot be written only costs a repeated request


def cache_size():
    total = 0
    folder = cache_dir()
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def clear_cache():
    folder = cache_dir()
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                os.remove(os.path.join(root, name))
            except OSError:
                pass


def _friendly(error, host=""):
    if isinstance(error, urllib.error.HTTPError):
        if error.code == 429:
            _blocked_until[host] = time.monotonic() + COOLDOWN_429
            return RateLimited("Источник временно ограничил запросы. Попробуйте через минуту.")
        if error.code in (401, 403):
            return FetchError("Источник не дал доступ к этой книге")
        if error.code == 404:
            return FetchError("Источник не нашёл эту страницу")
        if error.code >= 500:
            return FetchError("Сайт источника сейчас не работает")
        return FetchError(f"Источник ответил ошибкой {error.code}")
    if isinstance(error, (socket.timeout, TimeoutError)):
        return FetchError("Источник не ответил вовремя")
    if isinstance(error, urllib.error.URLError):
        if isinstance(error.reason, (socket.timeout, TimeoutError)):
            return FetchError("Источник не ответил вовремя")
        return FetchError("Нет соединения с источником. Проверьте интернет.")
    return FetchError(f"Не удалось получить данные: {error}")


def _browser_get_text(url):
    from pyodide.http import open_url  # type: ignore  # only in the browser build

    try:
        return open_url(url).read()
    except Exception as error:  # the browser hides the details (CORS, offline)
        raise FetchError("Источник недоступен из браузера (сеть или ограничения CORS)") from error


def get_bytes(url, max_bytes=100 * 1024 * 1024, timeout=TIMEOUT, on_progress=None):
    """Download raw bytes (book files). Never cached here; the caller stores the file."""
    if not url.startswith(("https://", "http://")):
        raise FetchError("Неверная ссылка на файл")
    if IS_BROWSER:
        text = _browser_get_text(url)
        data = text.encode("utf-8") if isinstance(text, str) else text
        if len(data) > max_bytes:
            raise FetchError("Файл книги слишком большой")
        return data
    host = _host(url)
    with _host_lock(host):
        _throttle(host)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            length = response.headers.get("Content-Length")
            if length and length.isdigit() and int(length) > max_bytes:
                raise FetchError(f"Файл книги больше {max_bytes // (1024 * 1024)} МБ")
            chunks, size = [], 0
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise FetchError(f"Файл книги больше {max_bytes // (1024 * 1024)} МБ")
                chunks.append(chunk)
                if on_progress:
                    on_progress(size, int(length) if length and length.isdigit() else None)
            return b"".join(chunks)
    except FetchError:
        raise
    except Exception as error:
        raise _friendly(error, host) from error


def get_text(url, ttl=CACHE_TTL, timeout=TIMEOUT, max_bytes=8 * 1024 * 1024):
    """GET a text answer (JSON, XML), served from the 24-hour cache when possible."""
    if ttl:
        cached = cache_get(url, ttl)
        if cached is not None:
            return cached
    if IS_BROWSER:
        body = _browser_get_text(url)
    else:
        host = _host(url)
        with _host_lock(host):
            _throttle(host)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                       "Accept": "application/json, application/atom+xml, */*"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise FetchError("Источник прислал слишком большой ответ")
                charset = response.headers.get_content_charset() or "utf-8"
                body = raw.decode(charset, errors="replace")
        except FetchError:
            raise
        except Exception as error:
            raise _friendly(error, host) from error
    if ttl:
        cache_put(url, body)
    return body


def get_json(url, ttl=CACHE_TTL, timeout=TIMEOUT):
    body = get_text(url, ttl=ttl, timeout=timeout)
    try:
        return json.loads(body)
    except ValueError:
        # Do not keep a broken answer for a day.
        try:
            os.remove(_cache_path(url))
        except OSError:
            pass
        raise FetchError("Источник вернул неожиданный ответ") from None
