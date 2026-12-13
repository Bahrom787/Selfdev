"""Book files on this device: ``library_files/`` next to ``data.json``.

Explicitly downloaded and uploaded books live in ``library_files`` (shown on the
"Скачанные" shelf). Books opened for reading without a download are kept in
``library_cache/books`` and can be cleared at any time.
"""

import hashlib
import os
import re

from library import net
from library.formats import MAX_UPLOAD

EXTENSIONS = ("epub", "fb2", "txt", "html", "pdf")


def files_dir():
    return os.path.join(net.data_dir(), "library_files")


def book_cache_dir():
    return os.path.join(net.cache_dir(), "books")


def _name(book_id, fmt):
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", book_id)[:80].strip("._") or "book"
    digest = hashlib.sha1(book_id.encode("utf-8")).hexdigest()[:12]
    ext = fmt if fmt in EXTENSIONS else "bin"
    return f"{slug}-{digest}.{ext}"


def path_for(book_id, fmt, cache=False):
    return os.path.join(book_cache_dir() if cache else files_dir(), _name(book_id, fmt))


def find(book_id, cache=None):
    """(path, format) of the stored file, or None. cache=None looks in both places."""
    places = [False, True] if cache is None else [cache]
    for in_cache in places:
        for fmt in EXTENSIONS:
            path = path_for(book_id, fmt, in_cache)
            if os.path.exists(path):
                return path, fmt
    return None


def exists(book_id):
    return find(book_id, cache=False) is not None


def save(book_id, fmt, data, cache=False):
    if len(data) > MAX_UPLOAD:
        raise ValueError("Файл больше 100 МБ")
    folder = book_cache_dir() if cache else files_dir()
    os.makedirs(folder, exist_ok=True)
    path = path_for(book_id, fmt, cache)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return path


def read(book_id):
    found = find(book_id)
    if not found:
        return None
    path, fmt = found
    with open(path, "rb") as f:
        return f.read(), fmt, path


def cover_path(book_id):
    """Cover picture taken from an uploaded file (EPUB/FB2), kept next to the book."""
    return os.path.join(files_dir(), _name(book_id, "cover"))


def save_cover(book_id, data):
    from library.formats import MAX_IMAGE, image_kind

    if not image_kind(data) or len(data) > MAX_IMAGE:
        return None
    os.makedirs(files_dir(), exist_ok=True)
    path = cover_path(book_id)
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)
    return path


def read_cover(book_id):
    try:
        with open(cover_path(book_id), "rb") as f:
            return f.read()
    except OSError:
        return None


def delete(book_id, cache=None):
    removed = 0
    if cache is not True and os.path.exists(cover_path(book_id)):
        os.remove(cover_path(book_id))
    places = [False, True] if cache is None else [cache]
    for in_cache in places:
        for fmt in EXTENSIONS:
            path = path_for(book_id, fmt, in_cache)
            if os.path.exists(path):
                os.remove(path)
                removed += 1
    return removed


def size_of(book_id):
    found = find(book_id, cache=False)
    try:
        return os.path.getsize(found[0]) if found else 0
    except OSError:
        return 0


def _folder_size(folder):
    total = 0
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                total += os.path.getsize(path)
    return total


def total_size():
    return _folder_size(files_dir())


def cache_books_size():
    return _folder_size(book_cache_dir())


def list_files():
    folder = files_dir()
    if not os.path.isdir(folder):
        return []
    return [{"name": n, "size": os.path.getsize(os.path.join(folder, n))}
            for n in sorted(os.listdir(folder)) if os.path.isfile(os.path.join(folder, n))]


def clear_book_cache():
    folder = book_cache_dir()
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


def download(url, max_bytes=MAX_UPLOAD, on_progress=None):
    """Download a book file (size-capped stream)."""
    return net.get_bytes(url, max_bytes=max_bytes, on_progress=on_progress)


def human_size(size):
    size = float(size or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if size < 1024 or unit == "ГБ":
            return f"{size:.0f} {unit}" if unit == "Б" else f"{size:.1f} {unit}".replace(".", ",")
        size /= 1024
    return f"{size:.1f} ГБ"
