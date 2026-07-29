"""Yahoo Finance client для традиційних товарних ринків (нафта, газ, метали, с/г)."""

import asyncio
import logging
from datetime import datetime
from typing import Optional

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

# ── Словник пошуку ────────────────────────────────────────────────────────────

COMMODITY_TICKERS: dict[str, str] = {
    # Нафта
    "oil": "CL=F", "crude": "CL=F", "crude oil": "CL=F", "wti": "CL=F",
    "нафта": "CL=F", "нафту": "CL=F", "нафти": "CL=F",
    "brent": "BZ=F", "brent crude": "BZ=F", "брент": "BZ=F",
    # Газ
    "natural gas": "NG=F", "gas": "NG=F",
    "газ": "NG=F", "природний газ": "NG=F",
    # Метали
    "gold": "GC=F", "золото": "GC=F", "xau": "GC=F",
    "silver": "SI=F", "срібло": "SI=F", "xag": "SI=F",
    "copper": "HG=F", "мідь": "HG=F",
    "platinum": "PL=F", "платина": "PL=F",
    "palladium": "PA=F", "паладій": "PA=F",
    # С/г культури
    "wheat": "ZW=F", "пшениця": "ZW=F", "пшеницю": "ZW=F",
    "corn": "ZC=F", "кукурудза": "ZC=F",
    "soybeans": "ZS=F", "soy": "ZS=F", "соя": "ZS=F",
    "sugar": "SB=F", "цукор": "SB=F",
    "coffee": "KC=F", "кава": "KC=F",
    "cotton": "CT=F", "бавовна": "CT=F",
    # Нафтопродукти
    "gasoline": "RB=F", "бензин": "RB=F",
    "heating oil": "HO=F", "мазут": "HO=F",
}

TICKER_INFO: dict[str, dict] = {
    "CL=F": {"name_uk": "Нафта WTI",        "name_en": "WTI Crude Oil",    "unit": "USD/барель"},
    "BZ=F": {"name_uk": "Нафта Brent",       "name_en": "Brent Crude Oil",  "unit": "USD/барель"},
    "NG=F": {"name_uk": "Природний газ",     "name_en": "Natural Gas",      "unit": "USD/MMBtu"},
    "GC=F": {"name_uk": "Золото",            "name_en": "Gold",             "unit": "USD/тр.унц."},
    "SI=F": {"name_uk": "Срібло",            "name_en": "Silver",           "unit": "USD/тр.унц."},
    "HG=F": {"name_uk": "Мідь",              "name_en": "Copper",           "unit": "USD/фунт"},
    "PL=F": {"name_uk": "Платина",           "name_en": "Platinum",         "unit": "USD/тр.унц."},
    "PA=F": {"name_uk": "Паладій",           "name_en": "Palladium",        "unit": "USD/тр.унц."},
    "ZW=F": {"name_uk": "Пшениця",           "name_en": "Wheat",            "unit": "USD/бушель"},
    "ZC=F": {"name_uk": "Кукурудза",         "name_en": "Corn",             "unit": "USD/бушель"},
    "ZS=F": {"name_uk": "Соя",               "name_en": "Soybeans",         "unit": "USD/бушель"},
    "SB=F": {"name_uk": "Цукор (сир.)",      "name_en": "Sugar No.11",      "unit": "USD/фунт"},
    "KC=F": {"name_uk": "Кава (арабіка)",    "name_en": "Coffee Arabica",   "unit": "USD/фунт"},
    "CT=F": {"name_uk": "Бавовна",           "name_en": "Cotton",           "unit": "USD/фунт"},
    "RB=F": {"name_uk": "Бензин RBOB",       "name_en": "RBOB Gasoline",    "unit": "USD/галон"},
    "HO=F": {"name_uk": "Мазут",             "name_en": "Heating Oil",      "unit": "USD/галон"},
}


def find_ticker(query: str) -> Optional[str]:
    """Визначає тикер Yahoo Finance за ключовим словом або прямим тикером."""
    q = query.strip()
    # Прямий тикер (напр. "CL=F", "GC=F")
    if q.upper() in TICKER_INFO:
        return q.upper()
    q_lower = q.lower()
    # Точний збіг
    if q_lower in COMMODITY_TICKERS:
        return COMMODITY_TICKERS[q_lower]
    # Частковий збіг (запит містить ключове слово або навпаки)
    for keyword, ticker in COMMODITY_TICKERS.items():
        if keyword in q_lower or q_lower in keyword:
            return ticker
    return None


# ── Технічні індикатори ───────────────────────────────────────────────────────

def _calc_rsi(close: pd.Series, n: int = 14) -> Optional[float]:
    if len(close) < n + 1:
        return None
    diff = close.diff()
    gain = diff.clip(lower=0).rolling(n).mean()
    loss = (-diff.clip(upper=0)).rolling(n).mean()
    rs = gain / loss
    rsi_val = (100 - 100 / (1 + rs)).iloc[-1]
    return round(float(rsi_val), 1) if not pd.isna(rsi_val) else None


def _rsi_label(rsi: float) -> str:
    if rsi > 70:   return "перекуплений ⚠️"
    if rsi > 55:   return "сильний"
    if rsi > 45:   return "нейтральний"
    if rsi > 30:   return "слабкий"
    return "перепроданий ⚠️"


def _calc_macd(close: pd.Series) -> Optional[tuple[float, float, float]]:
    if len(close) < 35:
        return None
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    hist = macd - signal
    v = [macd.iloc[-1], signal.iloc[-1], hist.iloc[-1]]
    if any(pd.isna(x) for x in v):
        return None
    return round(float(v[0]), 4), round(float(v[1]), 4), round(float(v[2]), 4)


def _calc_bb_pos(close: pd.Series, n: int = 20) -> Optional[float]:
    """Позиція ціни всередині смуг Боллінджера (0%=нижня, 100%=верхня)."""
    if len(close) < n:
        return None
    ma = close.rolling(n).mean()
    std = close.rolling(n).std()
    upper = (ma + 2 * std).iloc[-1]
    lower = (ma - 2 * std).iloc[-1]
    curr = close.iloc[-1]
    if upper == lower:
        return None
    return round((curr - lower) / (upper - lower) * 100, 1)


def _fetch_sync(ticker_str: str) -> Optional[dict]:
    """Синхронний запит до Yahoo Finance (запускається у thread)."""
    try:
        t = yf.Ticker(ticker_str)
        hist = t.history(period="1y")

        if hist is None or hist.empty or len(hist) < 2:
            return None

        close = hist["Close"]
        high  = hist["High"]
        low   = hist["Low"]

        current  = float(close.iloc[-1])
        prev_day = float(close.iloc[-2])

        idx_7d  = max(0, len(close) - 6)
        idx_30d = max(0, len(close) - 23)

        def chg(old: float) -> Optional[float]:
            return (current - old) / old * 100 if old else None

        # ── Технічні індикатори ──────────────────────────────────────────
        rsi      = _calc_rsi(close)
        macd_res = _calc_macd(close)
        bb_pos   = _calc_bb_pos(close)

        # ── Новини ──────────────────────────────────────────────────────
        news_headlines: list[str] = []
        try:
            raw_news = t.news or []
            for n in raw_news[:3]:
                title = n.get("title", "")
                pub   = n.get("publisher", "")
                ts    = n.get("providerPublishTime")
                date_s = datetime.fromtimestamp(ts).strftime("%d.%m") if ts else ""
                if title:
                    news_headlines.append(f"{title} ({pub}, {date_s})" if pub else title)
        except Exception:
            pass

        info = TICKER_INFO.get(ticker_str, {})

        return {
            "ticker":    ticker_str,
            "name_uk":   info.get("name_uk", ticker_str),
            "name_en":   info.get("name_en", ticker_str),
            "unit":      info.get("unit", "USD"),
            "current_price": current,
            "change_24h":    chg(prev_day),
            "change_7d":     chg(float(close.iloc[idx_7d])),
            "change_30d":    chg(float(close.iloc[idx_30d])),
            "change_1y":     chg(float(close.iloc[0])),
            "high_52w": float(high.max()),
            "low_52w":  float(low.min()),
            # індикатори
            "rsi":      rsi,
            "macd":     macd_res,
            "bb_pos":   bb_pos,
            "news":     news_headlines,
        }
    except Exception as exc:
        logger.error("yfinance error (%s): %s", ticker_str, exc)
        return None


async def search_and_fetch(query: str) -> Optional[dict]:
    """Шукає товарний ф'ючерс та повертає ринкові дані (async)."""
    ticker_str = find_ticker(query)
    if not ticker_str:
        return None
    return await asyncio.to_thread(_fetch_sync, ticker_str)


def format_commodity_data(data: dict) -> str:
    """Форматує дані Yahoo Finance у текст для передачі в AI."""
    def _p(val: Optional[float]) -> str:
        if val is None:
            return "N/A"
        return f"{val:.4f} {data['unit']}"

    def _pct(val: Optional[float]) -> str:
        if val is None:
            return "N/A"
        sign = "+" if val >= 0 else ""
        return f"{sign}{val:.2f}%"

    lines = [
        f"=== РИНКОВІ ДАНІ: {data['name_uk']} ({data['name_en']}) ===",
        f"Тикер (Yahoo Finance): {data['ticker']}",
        f"Тип активу: Товарний ф'ючерс (сировина)",
        f"Одиниця: {data['unit']}",
        f"Поточна ціна: {_p(data['current_price'])}",
        f"Зміна за 24h (торг. день): {_pct(data['change_24h'])}",
        f"Зміна за 7d: {_pct(data['change_7d'])}",
        f"Зміна за 30d: {_pct(data['change_30d'])}",
        f"Зміна за 1 рік: {_pct(data['change_1y'])}",
        f"Максимум за 52 тижні: {_p(data['high_52w'])}",
        f"Мінімум за 52 тижні: {_p(data['low_52w'])}",
    ]

    # Технічні індикатори
    rsi = data.get("rsi")
    if rsi is not None:
        lines.append(f"RSI(14): {rsi} — {_rsi_label(rsi)}")

    macd_res = data.get("macd")
    if macd_res:
        m, s, h = macd_res
        direction = "бичачий ↑" if h > 0 else "ведмежий ↓"
        lines.append(f"MACD: {m:+.4f} / Signal: {s:+.4f} / Hist: {h:+.4f} ({direction})")

    bb = data.get("bb_pos")
    if bb is not None:
        bb_desc = "біля верхньої межі" if bb > 75 else ("біля нижньої межі" if bb < 25 else "в середині")
        lines.append(f"Bollinger Bands позиція: {bb:.0f}% ({bb_desc})")

    # Новини
    news = data.get("news", [])
    if news:
        lines.append("Останні новини:")
        for headline in news:
            lines.append(f"  • {headline}")

    lines.append("=" * 40)
    return "\n".join(lines)
