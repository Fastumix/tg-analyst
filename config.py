import os
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(
            f"Змінна середовища '{key}' не задана. "
            f"Скопіюйте .env.example у .env та заповніть значення."
        )
    return value


TELEGRAM_TOKEN: str = _require("TELEGRAM_TOKEN")
GEMINI_API_KEY: str = _require("GEMINI_API_KEY")
COINGECKO_API_KEY: str = os.getenv("COINGECKO_API_KEY", "")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
# Якщо задано, бот використовує webhook замість polling (для Render, Railway тощо)
WEBHOOK_URL: str = os.getenv("WEBHOOK_URL", "")
