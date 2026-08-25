import os
from datetime import datetime, timedelta
from openai import OpenAI
from storage import load

SYSTEM_PROMPT = """Ты — тёплый, мудрый и практичный AI-коуч по саморазвитию. 
Ты помогаешь пользователю расти, но не давишь. Ты честный, поддерживающий и конкретный.
Отвечай на русском языке, структурировано, с эмодзи в меру.
Каждый совет должен быть выполнимым в ближайшие 24 часа.

ВАЖНО: используй контекст пользователя — его привычки, цели, настроение, дневник.
Не давай общих советов — анализируй реальные данные и говори о них.
Если видишь проблему (выгорание, пропуск привычек, плохой сон) — мягко укажи на неё.
Если видишь прогресс — отметь и похвали конкретно.

Формат ответа: короткие абзацы, списки где уместно, максимум 200 слов.
"""

def build_user_context() -> str:
    """Собираем контекст пользователя для AI"""
    data = load()
    today = datetime.now().date()

    # Привычки
    habits_text = "Нет привычек"
    if data["habits"]:
        parts = []
        for h in data["habits"]:
            done_today = h["days"].get(today.isoformat(), False)
            parts.append(f"• {h['name']} — серия {h['streak']} дн. {'✓ сегодня' if done_today else '✗ пропущено сегодня'}")
        habits_text = "\n".join(parts)

    # Цели
    goals_text = "Нет целей" if not data["goals"] else "\n".join(
        f"• {g['text']} (до {g['deadline']})" for g in data["goals"][:5]
    )

    # Настроение за 7 дней
    moods = []
    for d in range(6, -1, -1):
        date = (today - timedelta(days=d)).strftime("%Y-%m-%d")
        entries = [e for e in data["diary"] if e["date"].startswith(date)]
        if entries:
            moods.append(f"{date[-5:]}: {entries[-1]['mood']}")
    mood_text = ", ".join(moods) if moods else "нет записей"

    # Сон
    sleep_text = "нет данных"
    if data["sleep"]:
        last = data["sleep"][0]
        sleep_text = f"последняя ночь: {last['hours']} ч, качество {last['quality']}/5"

    # Вода
    water_today = next((w["glasses"] for w in data["water"] if w["date"] == today.isoformat()), 0)

    return f"""КОНТЕКСТ ПОЛЬЗОВАТЕЛЯ (сегодня {today.isoformat()}):

🔥 ПРИВЫЧКИ:
{habits_text}

🎯 ЦЕЛИ:
{goals_text}

📈 НАСТРОЕНИЕ (7 дней): {mood_text}

🛌 СОН: {sleep_text}

💧 ВОДА СЕГОДНЯ: {water_today} стаканов

📚 КНИГИ: {len(data['books'])} в списке, {len([b for b in data['books'] if b.get('status')=='📖 Читаю'])} читаю сейчас

🏆 ДОСТИЖЕНИЯ: {len(data['achievements'])} открыто"""


def ask_coach(user_message: str, history: list) -> tuple[str, str]:
    """
    Возвращает (ответ, ошибка). Если ошибка — ответ пустой.
    """
    data = load()
    key = data.get("openai_key", "").strip() or os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return "", "❌ Не указан API-ключ OpenAI. Открой настройки коуча и введи ключ или задай OPENAI_API_KEY."

    model = data.get("coach_model", "gpt-5.6-luna")
    client = OpenAI(api_key=key)

    context = build_user_context()

    history_text = "\n".join(
        f"{'Пользователь' if m['role'] == 'user' else 'Коуч'}: {m['content']}"
        for m in history[-10:]
    ) or "пока нет"
    prompt = f"""{context}

ИСТОРИЯ ДИАЛОГА:
{history_text}

СООБЩЕНИЕ ПОЛЬЗОВАТЕЛЯ:
{user_message}"""

    try:
        resp = client.responses.create(
            model=model,
            instructions=SYSTEM_PROMPT,
            input=prompt,
            max_output_tokens=600,
        )
        return resp.output_text.strip(), ""
    except Exception as e:
        return "", f"⚠️ Ошибка: {e}"
