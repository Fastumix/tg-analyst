"""Допоміжні утиліти."""

import html
import re


def md_to_html(text: str) -> str:
    """
    Конвертує базовий Markdown у Telegram HTML.
    Використовується для обробки відповідей Claude, якщо він повернув Markdown замість HTML.
    """
    # Спочатку екрануємо HTML-спецсимволи (якщо ще не екрановані)
    # Обережно: не ескейпуємо, якщо Claude вже повернув валідний HTML
    if re.search(r"<(b|i|code|pre|s|u)[\s>]", text):
        # Схоже, вже HTML — повертаємо як є
        return text

    text = html.escape(text)
    # **жирний** → <b>жирний</b>
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text, flags=re.DOTALL)
    # *курсив* або _курсив_ → <i>...</i>
    text = re.sub(r"\*(?!\*)(.+?)(?<!\*)\*", r"<i>\1</i>", text)
    text = re.sub(r"_(?!_)(.+?)(?<!_)_", r"<i>\1</i>", text)
    # ### Заголовок → <b>Заголовок</b>
    text = re.sub(r"^#{1,3} (.+)$", r"<b>\1</b>", text, flags=re.MULTILINE)
    # `код` → <code>код</code>
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    return text


def split_message(text: str, max_length: int = 4096) -> list[str]:
    """Розбиває довгий текст на частини, що вміщуються в Telegram-повідомлення."""
    if len(text) <= max_length:
        return [text]

    parts: list[str] = []
    while text:
        if len(text) <= max_length:
            parts.append(text)
            break
        # Шукаємо розрив по рядку
        split_at = text.rfind("\n", 0, max_length)
        if split_at == -1:
            split_at = max_length
        parts.append(text[:split_at].rstrip())
        text = text[split_at:].lstrip()
    return parts
