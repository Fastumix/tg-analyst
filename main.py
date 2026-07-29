"""Точка входу: Telegram-бот + FastAPI (Swagger) паралельно."""

import asyncio
import logging

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

import alerts
import config
import handlers
import scanner
from api import app as fastapi_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


API_HOST = "0.0.0.0"
API_PORT = 8000


async def _autoscan_loop(bot: Bot) -> None:
    """Фоновий цикл: надсилає скани підписаним чатам за розкладом."""
    last_sent: dict[int, float] = {}
    while True:
        await asyncio.sleep(60)  # перевірка кожну хвилину
        loop_time = asyncio.get_event_loop().time()
        for chat_id, interval_h in list(handlers.get_autoscan_subs().items()):
            last = last_sent.get(chat_id, 0)
            if loop_time - last >= interval_h * 3600:
                try:
                    result = await scanner.scan_markets()
                    await bot.send_message(chat_id, result, parse_mode=ParseMode.HTML)
                    last_sent[chat_id] = loop_time
                    logger.info("Autoscan sent to chat %s", chat_id)
                except Exception as exc:
                    logger.error("Autoscan error for chat %s: %s", chat_id, exc)


async def _alert_loop(bot: Bot) -> None:
    """Фоновий цикл: перевіряє цінові алерти кожні 5 хвилин."""
    while True:
        await asyncio.sleep(300)
        try:
            await alerts.check_and_notify(bot)
        except Exception as exc:
            logger.error("Alert check error: %s", exc)


async def _run_bot() -> None:
    bot = Bot(
        token=config.TELEGRAM_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    await bot.set_my_commands([
        BotCommand(command="start",     description="Головне меню"),
        BotCommand(command="menu",      description="Меню активів (нафта, газ, метали, крипто)"),
        BotCommand(command="scan",      description="Скан всіх ринків прямо зараз"),
        BotCommand(command="autoscan",  description="Автоскан за розкладом — /autoscan 12"),
        BotCommand(command="analyze",   description="Аналіз активу — /analyze bitcoin"),
        BotCommand(command="alert",     description="Ціновий алерт — /alert gold > 3500"),
        BotCommand(command="alerts",    description="Мої активні алерти"),
        BotCommand(command="reset",     description="Очистити історію розмови"),
        BotCommand(command="help",      description="Довідка"),
    ])
    dp = Dispatcher()
    dp.include_router(handlers.router)
    asyncio.create_task(_autoscan_loop(bot))
    asyncio.create_task(_alert_loop(bot))

    if config.WEBHOOK_URL:
        webhook_url = f"{config.WEBHOOK_URL.rstrip('/')}/tg-webhook"
        await bot.set_webhook(webhook_url)
        logger.info("Webhook registered: %s", webhook_url)
        # Зберігаємо бота та диспетчер в стані FastAPI для webhook-ендпоінту
        fastapi_app.state.bot = bot
        fastapi_app.state.dp  = dp
        # В режимі webhook FastAPI сам обробляє оновлення — polling не запускаємо
        return

    # Polling-режим (локальна розробка)
    try:
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        await bot.session.close()


async def _run_api() -> None:
    server_cfg = uvicorn.Config(
        fastapi_app,
        host=API_HOST,
        port=API_PORT,
        log_level="info",
    )
    server = uvicorn.Server(server_cfg)
    await server.serve()


async def main() -> None:
    logger.info("Бот запущено. Модель: %s", config.GEMINI_MODEL)
    logger.info("Swagger UI: http://localhost:%d/docs", API_PORT)
    await asyncio.gather(_run_bot(), _run_api())


if __name__ == "__main__":
    asyncio.run(main())
