"""FastAPI-додаток з Swagger UI для тестування аналітики без Telegram."""

import re
from typing import Optional

from aiogram.types import Update
from fastapi import FastAPI, HTTPException, Path, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

import claude_client
import coingecko
import yahoo_finance

app = FastAPI(
    title="TG Analyst API",
    description=(
        "HTTP-інтерфейс для тестування ШІ-аналітика сировинних ринків.\n\n"
        "Підтримує:\n"
        "- **POST /analyze** — аналіз активу з даними CoinGecko\n"
        "- **GET /analyze/{query}** — те саме через URL (зручно для швидкого тесту)\n"
        "- **POST /chat** — загальне питання про ринки\n"
        "- **GET /health** — статус сервісу"
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


# ── Pydantic-моделі ──────────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    query: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Назва або тикер активу",
        examples=["bitcoin", "ethereum", "PAXG", "solana"],
    )


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Питання про сировинні ринки",
        examples=["Чому золото зростає під час кризи?", "Що таке волатильність?"],
    )


class AssetInfo(BaseModel):
    id: str = Field(description="CoinGecko ID")
    name: str = Field(description="Повна назва активу")
    symbol: str = Field(description="Тикер (символ)")


class AnalyzeResponse(BaseModel):
    asset_found: bool = Field(description="Чи знайдено актив на CoinGecko")
    asset: Optional[AssetInfo] = Field(None, description="Інформація про актив")
    market_data_raw: Optional[str] = Field(None, description="Сирі ринкові дані, передані в Claude")
    analysis: str = Field(description="Аналіз від Claude (plain text)")


class ChatResponse(BaseModel):
    response: str = Field(description="Відповідь Claude (plain text)")


class HealthResponse(BaseModel):
    status: str
    version: str


# ── Утиліта ──────────────────────────────────────────────────────────────────

def _strip_html(text: str) -> str:
    """Видаляє HTML-теги з відповіді Claude (вони потрібні лише Telegram)."""
    return re.sub(r"<[^>]+>", "", text).strip()


# ── Роути ────────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/health", response_model=HealthResponse, summary="Статус сервісу", tags=["System"])
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version=app.version)


@app.post(
    "/analyze",
    response_model=AnalyzeResponse,
    summary="Аналіз активу (POST)",
    tags=["Analysis"],
)
async def analyze_post(request: AnalyzeRequest) -> AnalyzeResponse:
    """
    Завантажує ринкові дані з **CoinGecko** та генерує структурований аналіз через **Claude**.

    - Якщо актив знайдено → включає поточну ціну, зміну за 24h/7d/30d/1y, ATH, обсяги.
    - Якщо не знайдено → аналіз на основі загальних знань Claude.
    """
    return await _run_analysis(request.query)


@app.get(
    "/analyze/{query}",
    response_model=AnalyzeResponse,
    summary="Аналіз активу (GET)",
    tags=["Analysis"],
)
async def analyze_get(
    query: str = Path(
        ...,
        min_length=1,
        max_length=100,
        description="Назва або тикер активу",
        examples=["bitcoin"],
    ),
) -> AnalyzeResponse:
    """
    Те саме, що **POST /analyze**, але через URL — зручно для швидкого тесту прямо з браузера.

    Приклад: `/analyze/bitcoin`
    """
    return await _run_analysis(query)


@app.post(
    "/chat",
    response_model=ChatResponse,
    summary="Загальне питання про ринки",
    tags=["Analysis"],
)
async def chat(request: ChatRequest) -> ChatResponse:
    """
    Ставте будь-яке питання про сировинні ринки, інвестиційні стратегії або фінансові терміни.

    Відповідь генерується без live-даних, на основі знань Claude.
    """
    try:
        raw = await claude_client.get_analysis(user_message=request.message)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"AI service unavailable: {exc}") from exc

    return ChatResponse(response=_strip_html(raw))


# ── Внутрішня логіка ─────────────────────────────────────────────────────────

async def _run_analysis(query: str) -> AnalyzeResponse:
    market_data_text = ""
    asset_info: Optional[AssetInfo] = None
    data_source = ""

    # Yahoo Finance має пріоритет для відомих сировинних активів —
    # це запобігає тому, що CoinGecko повертає мем-токени замість реальної сировини
    yf_ticker = yahoo_finance.find_ticker(query)

    if yf_ticker:
        yf_data = await yahoo_finance.search_and_fetch(query)
        if yf_data:
            market_data_text = yahoo_finance.format_commodity_data(yf_data)
            asset_info = AssetInfo(
                id=yf_data["ticker"],
                name=yf_data["name_uk"],
                symbol=yf_data["ticker"],
            )
            data_source = "Yahoo Finance"
    else:
        coin_info = await coingecko.search_coin(query)
        if coin_info:
            raw_data = await coingecko.get_market_data(coin_info["id"])
            if raw_data:
                market_data_text = coingecko.format_market_data(raw_data)
            asset_info = AssetInfo(
                id=coin_info["id"],
                name=coin_info["name"],
                symbol=coin_info["symbol"].upper(),
            )
            data_source = "CoinGecko"

    try:
        analysis_raw = await claude_client.get_analysis(
            user_message=f"Проаналізуй актив: {query}",
            market_data_text=market_data_text,
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"AI service unavailable: {exc}") from exc

    return AnalyzeResponse(
        asset_found=asset_info is not None,
        asset=asset_info,
        market_data_raw=market_data_text or None,
        analysis=_strip_html(analysis_raw),
    )


# ── Telegram Webhook ──────────────────────────────────────────────────────────

@app.post(
    "/tg-webhook",
    include_in_schema=False,
)
async def tg_webhook(request: Request) -> dict:
    """
    Endpoint для Telegram webhook-режиму.
    Вмикається автоматично при заданні WEBHOOK_URL у .env.
    Потребує щоб bot і dp були збережені в app.state (виконується в main.py).
    """
    bot = getattr(request.app.state, "bot", None)
    dp  = getattr(request.app.state, "dp",  None)
    if bot is None or dp is None:
        raise HTTPException(status_code=503, detail="Bot not initialized in webhook mode")

    data   = await request.json()
    update = Update.model_validate(data)
    await dp.feed_update(bot, update)
    return {"ok": True}
