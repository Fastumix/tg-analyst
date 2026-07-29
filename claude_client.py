"""Google Gemini AI client (async)."""

import logging

import google.generativeai as genai

from config import GEMINI_API_KEY, GEMINI_MODEL
from prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

genai.configure(api_key=GEMINI_API_KEY)

_model = genai.GenerativeModel(
    model_name=GEMINI_MODEL,
    system_instruction=SYSTEM_PROMPT,
    generation_config=genai.GenerationConfig(max_output_tokens=2048),
)


async def get_analysis(
    user_message: str,
    market_data_text: str = "",
    history: list[dict] | None = None,
) -> str:
    """
    Генерує аналіз через Google Gemini.

    Args:
        user_message: Запит користувача.
        market_data_text: Відформатовані ринкові дані (якщо є).
        history: Попередні повідомлення у форматі [{"role": ..., "content": ...}].

    Returns:
        Текст відповіді Gemini.
    """
    content = (
        f"{market_data_text}\n\nЗапит користувача: {user_message}"
        if market_data_text
        else user_message
    )

    # Конвертуємо OpenAI-формат history у Gemini-формат (role: "model" замість "assistant")
    gemini_history = []
    for msg in (history or []):
        role = "model" if msg["role"] == "assistant" else "user"
        gemini_history.append({"role": role, "parts": [msg["content"]]})

    try:
        chat = _model.start_chat(history=gemini_history)
        response = await chat.send_message_async(content)
        return response.text
    except Exception as exc:
        logger.error("Gemini API error: %s", exc)
        raise
