"""Генерація цінових графіків з RSI (matplotlib, темна тема)."""

import asyncio
import io
import logging
from typing import Optional

import matplotlib
matplotlib.use("Agg")  # non-interactive backend для сервера
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)


def _rsi(series: pd.Series, n: int = 14) -> pd.Series:
    diff = series.diff()
    gain = diff.clip(lower=0).rolling(n).mean()
    loss = (-diff.clip(upper=0)).rolling(n).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def _create_sync(ticker_str: str, name: str, period: str = "3mo") -> Optional[bytes]:
    try:
        hist = yf.Ticker(ticker_str).history(period=period)
        if hist is None or hist.empty or len(hist) < 22:
            return None

        close = hist["Close"]
        dates = hist.index
        ma20  = close.rolling(20).mean()
        rsi   = _rsi(close)

        BG       = "#0d1117"
        PANEL_BG = "#161b22"
        GRID     = "#21262d"
        PRICE    = "#58a6ff"
        MA_COL   = "#f0883e"
        RSI_COL  = "#bc8cff"
        GREEN    = "#3fb950"
        RED      = "#f85149"
        TEXT     = "#8b949e"

        fig, (ax1, ax2) = plt.subplots(
            2, 1, figsize=(10, 5.5),
            gridspec_kw={"height_ratios": [3, 1]},
            facecolor=BG,
        )

        # ── Ціна ──────────────────────────────────────────────────────────
        ax1.set_facecolor(PANEL_BG)
        ax1.plot(dates, close, color=PRICE, linewidth=1.4, label="Ціна")
        ax1.plot(dates, ma20, color=MA_COL, linewidth=1, linestyle="--",
                 label="MA20", alpha=0.85)
        ax1.fill_between(dates, close.min(), close, alpha=0.07, color=PRICE)
        ax1.set_title(f"{name}  ·  {period}", color="white", fontsize=11,
                      fontweight="bold", pad=8, loc="left")
        ax1.tick_params(colors=TEXT, labelsize=8)
        for sp in ax1.spines.values():
            sp.set_color(GRID)
        ax1.grid(True, color=GRID, linewidth=0.6)
        ax1.legend(facecolor=PANEL_BG, edgecolor=GRID, labelcolor="white",
                   fontsize=8, loc="upper left")
        ax1.xaxis.set_visible(False)
        ax1.yaxis.label.set_color(TEXT)

        # ── RSI ───────────────────────────────────────────────────────────
        ax2.set_facecolor(PANEL_BG)
        ax2.plot(dates, rsi, color=RSI_COL, linewidth=1.1)
        ax2.axhline(70, color=RED,   linestyle="--", linewidth=0.8, alpha=0.7)
        ax2.axhline(30, color=GREEN, linestyle="--", linewidth=0.8, alpha=0.7)
        ax2.axhline(50, color=GRID,  linestyle=":",  linewidth=0.6)
        ax2.fill_between(dates, rsi, 70, where=(rsi >= 70), color=RED,   alpha=0.15)
        ax2.fill_between(dates, rsi, 30, where=(rsi <= 30), color=GREEN, alpha=0.15)
        ax2.set_ylim(0, 100)
        ax2.set_ylabel("RSI 14", color=TEXT, fontsize=7)
        ax2.tick_params(colors=TEXT, labelsize=7)
        for sp in ax2.spines.values():
            sp.set_color(GRID)
        ax2.grid(True, color=GRID, linewidth=0.5)
        ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
        ax2.xaxis.set_major_locator(mdates.WeekdayLocator(interval=2))
        plt.setp(ax2.xaxis.get_majorticklabels(), rotation=30, ha="right",
                 color=TEXT, fontsize=7)

        plt.tight_layout(pad=0.8)
        buf = io.BytesIO()
        plt.savefig(buf, format="png", dpi=110, bbox_inches="tight",
                    facecolor=BG)
        plt.close(fig)
        buf.seek(0)
        return buf.read()
    except Exception as exc:
        logger.error("Chart error (%s): %s", ticker_str, exc)
        return None


async def create_chart(ticker_str: str, name: str, period: str = "3mo") -> Optional[bytes]:
    """Async-обгортка для генерації PNG-графіку."""
    return await asyncio.to_thread(_create_sync, ticker_str, name, period)
