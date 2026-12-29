# Библиотека SelfDev: устройство

Раздел «Книги» работает как электронная библиотека в обеих версиях:
настольной (Python + Flet, `library/` и `pages/library.py`) и веб-версии
(PWA, `web/library-core.js`, `web/library.js`). Обе версии пишут одинаковые
записи в раздел `library` общих данных, поэтому резервная копия переносится
между ними. Старый список книг `books` не трогается и показывается на полке
«Без файла».

## 1. Данные (`data["library"]`)

Раздела может не быть (старые копии): тогда берутся значения по умолчанию.

```jsonc
"library": {
  "version": 1,
  "goal_minutes": 20,                 // ежедневная цель, 1..600
  "items": {                          // личная библиотека: id -> книга
    "gutenberg:1342": {
      "id": "gutenberg:1342",
      "title": "Pride and Prejudice",
      "authors": ["Jane Austen"],
      "lang": "en",                    // ISO 639-1, "" если неизвестно
      "source": "gutenberg",           // gutenberg | openlibrary | google | wikisource | standardebooks | local
      "source_url": "https://www.gutenberg.org/ebooks/1342",
      "cover": "https://…jpg",         // "" если нет
      "description": "…",              // только текст, без HTML
      "subjects": ["…"],
      "categories": ["classics", "fiction"],   // id из раздела 3
      "year": 1813,                    // или null
      "isbn": [],
      "access": "full",                // full | partial | borrow | none
      "formats": {"epub": "https://…", "txt": "https://…"},  // epub | pdf | fb2 | txt | html
      "read_url": "https://…",         // где читать или брать на сайте источника
      "mature": false,                 // контент 18+
      "shelf": "reading",              // want | reading | read | ""
      "favorite": false,
      "collections": ["c-1"],
      "added_at": "2026-12-13T10:00:00",
      "last_opened": "2026-12-13T10:05:00",   // или ""
      "finished_at": "",
      "progress": 0.42,                // 0..1
      "position": {"chapter": 3, "block": 17},  // PDF: {"page": 12}
      "seconds": 1234,                 // всего времени в читалке
      "downloaded": {"format": "epub", "size": 523411, "at": "…"},  // или null
      "local": false,                  // загружена с устройства пользователем
      "bookmarks": [{"id": "b-…", "chapter": 3, "block": 17, "label": "…", "created": "…"}],
      "highlights": [{"id": "h-…", "chapter": 3, "block": 17, "start": 0, "end_block": 17, "end": 42,
                       "text": "…", "color": "yellow", "note": "", "created": "…"}],
      "notes": [{"id": "n-…", "chapter": 3, "block": 17, "text": "…", "created": "…"}]
    }
  },
  "collections": [{"id": "c-1", "name": "Стоики"}],
  "days": {"2026-12-13": 1260},       // секунды чтения по дням
  "sessions": [{"book": "gutenberg:1342", "start": "2026-12-13T10:00:00", "seconds": 300}],  // новые первыми, не больше 500
  "book_of_day": {"date": "2026-12-13", "book": { /* запись каталога */ }},
  "prefs": {
    "categories": ["self_dev", "stoicism"],
    "languages": ["ru", "en"],
    "age": "adult",                    // adult | teen | kids
    "sources": ["gutenberg", "openlibrary", "google", "wikisource", "standardebooks"],
    "reminder": {"enabled": false, "time": "21:00"},
    "habit_link": true,
    "reader": {"theme": "light", "font": "serif", "size": 18, "line": 1.6, "width": 680, "mode": "paged"}
  }
}
```

Проверка при загрузке и восстановлении копии: `library` — словарь; `items` —
словарь словарей, у каждой книги строки `id` и `title`; `days` — словарь
неотрицательных чисел; `sessions` — список словарей; `goal_minutes` — число
от 1 до 600. Остальные поля дополняются значениями по умолчанию.

Файлы книг в копию не входят: в браузере они лежат в IndexedDB, на компьютере
в папке `library_files` рядом с `data.json`. Пометка `downloaded` после
восстановления на другом устройстве сбрасывается, если файла нет.

## 2. Источники и единый каталог

Все источники бесплатны и работают без ключей. Запись каталога — те же поля,
что у книги выше, без личных полей, плюс `popularity` (число) и
`sources` (`[{"source", "id", "url", "access"}]`).

| Источник | Запрос | id | Доступ |
| --- | --- | --- | --- |
| Project Gutenberg (Gutendex) | `https://gutendex.com/books/?search=&languages=en,ru&topic=&page=` | `gutenberg:<id>` | `full`; форматы из `formats` (`application/epub+zip`, `text/plain…`, `text/html…`), обложка `image/jpeg` |
| Open Library | `https://openlibrary.org/search.json?q=&page=&limit=20&fields=…` | `openlibrary:<OL…W>` | `ebook_access`: `public` → `full` (файлы `archive.org/download/<ia>/<ia>.epub|.pdf|_djvu.txt`), `borrowable` → `borrow`, иначе `none` |
| Google Books | `https://www.googleapis.com/books/v1/volumes?q=&startIndex=&maxResults=20` | `google:<volumeId>` | `viewability`: `ALL_PAGES` → `full`, `PARTIAL` → `partial`, иначе `none`; `maturityRating: MATURE` → `mature` |
| Викитека / Wikisource | `https://<lang>.wikisource.org/w/api.php?action=query&list=search&…&origin=*` | `wikisource:<lang>:<title>` | `full`, текст через `action=parse` (HTML очищается) |
| Standard Ebooks | лента `https://standardebooks.org/feeds/atom/new-releases` | `standardebooks:<path>` | `full`, EPUB по ссылке из ленты |

Объединение: результаты нормализуются, затем дубликаты склеиваются, если
совпал ISBN или совпали ключ названия (нижний регистр, без знаков и
подзаголовка), фамилия первого автора и язык. У склеенной записи лучший
доступ (`full > partial > borrow > none`), объединённые форматы и список
источников.

Пагинация: «Показать ещё» и автоподгрузка при прокрутке запрашивают
следующую страницу у тех источников, где она есть. Кэш ответов 24 часа.
Ограничения: не чаще одного запроса в секунду к одному сайту, при 429 —
пауза и понятное сообщение. Ошибка одного источника не ломает поиск.

## 3. Категории

`self_dev` Саморазвитие, `psychology` Психология, `philosophy` Философия,
`stoicism` Стоицизм, `productivity` Продуктивность, `business` Бизнес и
предпринимательство, `finance` Финансовая грамотность, `programming`
Программирование, `ai` Искусственный интеллект, `science` Наука и технологии,
`math` Математика, `history` История, `biography` Биографии, `fiction`
Художественная литература, `classics` Классическая литература, `scifi`
Фантастика, `detective` Детективы, `languages` Изучение иностранных языков,
`education` Образование.

Каждая категория задаёт запрос к источникам и ключевые слова, по которым
книге присваиваются категории из её тем (`subjects`).

## 4. Форматы и читалка

Файл превращается в документ `{title, authors, lang, chapters: [{title,
blocks}], toc}`; блок — абзац, заголовок, цитата, стих, код или картинка.
Позиция в книге — номер главы и блока, поэтому она не зависит от шрифта.

- EPUB: `META-INF/container.xml` → OPF → spine; оглавление из `nav.xhtml` или `toc.ncx`.
- FB2 и FB2.ZIP: `section`, `title`, `p`, `poem/v`, `cite`, `epigraph`, обложка из `binary`.
- TXT: UTF-8 или Windows-1251, главы по строкам «Глава», «Chapter», «Часть», служебный текст Gutenberg убирается.
- HTML: только безопасные теги (`p`, `h1–h6`, `blockquote`, `em`, `strong`, `ul/ol/li`, `pre`, `br`, картинки из самой книги).
- PDF: в браузере PDF.js, на компьютере текст страниц через `pypdf`.

Безопасность: скрипты, стили, обработчики событий и внешние ссылки
выбрасываются; XML с `DOCTYPE`/`ENTITY` не разбирается; в архиве проверяются
число файлов (до 5000), размер каждого (до 64 МБ) и общий размер после
распаковки (до 300 МБ). Загружаемый файл — до 100 МБ, тип проверяется по
содержимому.

## 5. Время чтения и цель

Время идёт, только когда читалка открыта и видна, окно в фокусе и человек
что-то делал за последние 2 минуты (листал, прокручивал, выделял, слушал
озвучку). Сессии короче 10 секунд не сохраняются.

Серия дней с выполненной целью прощает один пропуск в неделю: пропуск
засчитывается, если предыдущий прощённый пропуск был 7 и больше дней назад;
два пропуска подряд серию прерывают. Общее время, число книг и история не
обнуляются никогда. Сегодняшний день, если цель ещё не выполнена, серию не
прерывает.

Связь с привычками: при выполнении цели отмечается привычка, в названии
которой есть «чтен» или «read»; если такой нет и `habit_link` включён,
создаётся привычка «📚 Чтение». Новые достижения: «Первая страница»,
«Неделя чтения» (7 дней с целью), «Первая книга» (книга из библиотеки
прочитана), «10 часов чтения».

## 6. Рекомендации

Без платного ИИ: профиль интересов = выбранные категории (вес 3),
категории и авторы избранного (2), прочитанного и читаемого (1 и время
чтения). Кандидаты — популярные книги по этим категориям на выбранных
языках. Оценка: совпадение категорий и авторов, язык, доступность для
чтения, популярность. Уже добавленные книги и книги с `mature` не
рекомендуются; в режиме `kids` остаются только детские темы, в `teen`
убираются `mature` и ужасы. «Книга дня» выбирается один раз в сутки и
сохраняется в `book_of_day`.
