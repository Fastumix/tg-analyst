"""CoinGecko API client (async)."""

import logging
from typing import Optional

import aiohttp

from config import COINGECKO_API_KEY

logger = logging.getLogger(__name__)

_BASE_URL = "https://api.coingecko.com/api/v3"
_TIMEOUT = aiohttp.ClientTimeout(total=15)


def _headers() -> dict:
    if COINGECKO_API_KEY:
        return {"x-cg-demo-api-key": COINGECKO_API_KEY}
    return {}


async def search_coin(query: str) -> Optional[dict]:
    """Шукає монету за назвою/тикером. Повертає {id, name, symbol} або None."""
    url = f"{_BASE_URL}/search"
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT, headers=_headers()) as session:
            async with session.get(url, params={"query": query}) as resp:
                if resp.status != 200:
                    logger.warning("CoinGecko search HTTP %s", resp.status)
                    return None
                data = await resp.json()
                coins = data.get("coins", [])
                if not coins:
                    return None
                first = coins[0]
                return {"id": first["id"], "name": first["name"], "symbol": first["symbol"]}
    except aiohttp.ClientError as exc:
        logger.error("CoinGecko search error: %s", exc)
        return None


async def get_market_data(coin_id: str) -> Optional[dict]:
    """Отримує детальні ринкові дані для монети за її CoinGecko ID."""
    url = f"{_BASE_URL}/coins/{coin_id}"
    params = {
        "localization": "false",
        "tickers": "false",
        "market_data": "true",
        "community_data": "false",
        "developer_data": "false",
        "sparkline": "false",
    }
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT, headers=_headers()) as session:
            async with session.get(url, params=params) as resp:
                if resp.status != 200:
                    logger.warning("CoinGecko market data HTTP %s for %s", resp.status, coin_id)
                    return None
                return await resp.json()
    except aiohttp.ClientError as exc:
        logger.error("CoinGecko market data error: %s", exc)
        return None


def format_market_data(data: dict) -> str:
    """Форматує ринкові дані у читабельний текст для передачі в Claude."""
    name = data.get("name", "Невідомо")
    symbol = data.get("symbol", "").upper()
    categories = data.get("categories") or []
    asset_type = ", ".join(
        cat for cat in categories[:3] if isinstance(cat, str) and cat
    ) or "Криптоактив"
    md = data.get("market_data", {})

    def _price(val: Optional[float]) -> str:
        if val is None:
            return "N/A"
        if val >= 10_000:
            return f"${val:,.2f}"
        if val >= 1:
            return f"${val:.4f}"
        return f"${val:.8f}"

    def _pct(val: Optional[float]) -> str:
        if val is None:
            return "N/A"
        sign = "+" if val >= 0 else ""
        return f"{sign}{val:.2f}%"

    def _large(val: Optional[float]) -> str:
        if val is None:
            return "N/A"
        if val >= 1e12:
            return f"${val / 1e12:.2f}T"
        if val >= 1e9:
            return f"${val / 1e9:.2f}B"
        if val >= 1e6:
            return f"${val / 1e6:.2f}M"
        return f"${val:,.0f}"

    price_usd = md.get("current_price", {}).get("usd")
    change_24h = md.get("price_change_percentage_24h")
    change_7d = md.get("price_change_percentage_7d")
    change_30d = md.get("price_change_percentage_30d")
    change_1y = md.get("price_change_percentage_1y")
    high_24h = md.get("high_24h", {}).get("usd")
    low_24h = md.get("low_24h", {}).get("usd")
    market_cap = md.get("market_cap", {}).get("usd")
    volume_24h = md.get("total_volume", {}).get("usd")
    ath = md.get("ath", {}).get("usd")
    ath_change = md.get("ath_change_percentage", {}).get("usd")
    atl = md.get("atl", {}).get("usd")

    lines = [
        f"=== РИНКОВІ ДАНІ: {name} ({symbol}) ===",
        f"Тип активу: {asset_type}",
        f"Поточна ціна (USD): {_price(price_usd)}",
        f"Зміна за 24h: {_pct(change_24h)}",
        f"Зміна за 7d: {_pct(change_7d)}",
        f"Зміна за 30d: {_pct(change_30d)}",
        f"Зміна за 1 рік: {_pct(change_1y)}",
        f"Максимум за 24h: {_price(high_24h)}",
        f"Мінімум за 24h: {_price(low_24h)}",
        f"Ринкова капіталізація: {_large(market_cap)}",
        f"Обсяг торгів (24h): {_large(volume_24h)}",
        f"Рекордний максимум (ATH): {_price(ath)} ({_pct(ath_change)} від ATH)",
        f"Рекордний мінімум (ATL): {_price(atl)}",
        "=" * 40,
    ]
    return "\n".join(lines)
