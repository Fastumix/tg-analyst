"""Сканер ринків — аналізує всі активи одночасно за один запит до AI."""

import asyncio
import logging
from datetime import datetime, timezone

import claude_client
import coingecko
import yahoo_finance

logger = logging.getLogger(__name__)

# ── Списки активів для сканування ────────────────────────────────────────────

_COMMODITIES = [
    "oil", "brent", "gas",
    "gold", "silver", "copper", "platinum",
    "wheat", "corn", "sugar", "coffee",
]
_CRYPTO = ["bitcoin", "ethereum", "solana", "PAXG"]

# ── Промпт для режиму сканування ─────────────────────────────────────────────

_SCAN_INSTRUCTION = """\
РЕЖИМ: ПОВНИЙ СКАН РИНКІВ — {date}
Нижче ринкові дані по ВСІХ активах одночасно.

Розподіли кожен актив по сигналах та виділи найкращі можливості.
Обов'язковий формат відповіді:

<b>🔍 Скан ринків — {date}</b>

<b>🟢 КУПИТИ (є підстави для входу):</b>
• [Назва (Тикер)] — [до 8 слів причина]

<b>🔴 ПРОДАТИ / УНИКАТИ:</b>
• [Назва (Тикер)] — [до 8 слів причина]

<b>🟡 ЧЕКАТИ / НЕЙТРАЛЬНО:</b>
• [Назва (Тикер)] — [до 8 слів причина]

<b>🏆 Топ-3 можливості прямо зараз:</b>
1. <b>[Назва]</b> — [2–3 речення з конкретними цифрами]
2. <b>[Назва]</b> — [аналогічно]
3. <b>[Назва]</b> — [аналогічно]

<i>⚠️ Аналіз на основі публічних ринкових даних. Не є персональною інвест-порадою.</i>
"""


# ── Функції отримання даних ───────────────────────────────────────────────────

async def _fetch_commodity(key: str):
    try:
        data = await yahoo_finance.search_and_fetch(key)
        return yahoo_finance.format_commodity_data(data) if data else None
    except Exception as exc:
        logger.warning("Commodity fetch failed (%s): %s", key, exc)
        return None


async def _fetch_crypto(asset: str):
    try:
        coin_info = await coingecko.search_coin(asset)
        if not coin_info:
            return None
        raw = await coingecko.get_market_data(coin_info["id"])
        return coingecko.format_market_data(raw) if raw else None
    except Exception as exc:
        logger.warning("Crypto fetch failed (%s): %s", asset, exc)
        return None


async def fetch_all_market_data() -> tuple[str, int]:
    """Завантажує дані всіх активів паралельно. Повертає (текст даних, кількість активів)."""
    tasks = (
        [_fetch_commodity(k) for k in _COMMODITIES] +
        [_fetch_crypto(a) for a in _CRYPTO]
    )
    results = await asyncio.gather(*tasks)
    texts = [r for r in results if r]
    return "\n\n".join(texts), len(texts)


# ── Основна функція сканування ───────────────────────────────────────────────

async def scan_markets() -> str:
    """Запускає повний скан і повертає HTML-аналіз."""
    market_data, count = await fetch_all_market_data()

    if not market_data:
        return "❌ Не вдалося отримати ринкові дані. Спробуйте пізніше."

    date_str = datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
    instruction = _SCAN_INSTRUCTION.format(date=date_str)

    logger.info("Scanning %d assets...", count)
    analysis = await claude_client.get_analysis(
        user_message=instruction,
        market_data_text=market_data,
    )
    return analysis
