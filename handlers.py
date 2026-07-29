"""Обробники повідомлень Telegram (aiogram 3)."""

import logging
from collections import defaultdict

from aiogram import Router
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.filters.command import CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import claude_client
import coingecko
import scanner
import yahoo_finance
from utils import md_to_html, split_message

logger = logging.getLogger(__name__)
router = Router()

# chat_id → інтервал у годинах (0 = вимкнено)
_autoscan_subs: dict[int, int] = {}


def get_autoscan_subs() -> dict[int, int]:
    return _autoscan_subs


# Зберігаємо історію розмов у пам'яті: user_id → список повідомлень
_histories: dict[int, list[dict]] = defaultdict(list)
_MAX_HISTORY = 20  # максимум 20 повідомлень (10 обмінів) на користувача

_WELCOME_TEXT = """\
👋 <b>Привіт! Я — ШІ-аналітик сировинних ринків.</b>

Я допомагаю зрозуміти, що відбувається на ринках <b>криптовалют, металів та сировини</b> — \
простими словами, без зайвого жаргону.

<b>Що я вмію:</b>
• <b>/analyze &lt;актив&gt;</b> — аналіз з актуальними даними CoinGecko
• <b>Будь-яке питання</b> — загальна освітня відповідь про ринки
• <b>/reset</b> — очистити історію розмови
• <b>/help</b> — детальніша довідка

<b>Приклади:</b>
<code>/analyze bitcoin</code>
<code>/analyze ethereum</code>
<code>/analyze PAXG</code> (золото у крипто)
<code>/analyze solana</code>

⚠️ <i>Я надаю лише загально-освітню інформацію, а не персональні інвестиційні рекомендації.</i>
"""

_HELP_TEXT = """\
<b>📖 Довідка</b>

<b>/analyze &lt;назва або тикер&gt;</b>
Отримати аналіз конкретного активу. Бот спробує знайти його на CoinGecko та \
завантажить актуальні ринкові дані (ціна, зміна за 24h/7d/30d/1y, ATH, обсяги тощо), \
після чого Claude сформує структурований аналіз.

<b>Вільне питання</b>
Просто напишіть своє питання — наприклад:
  "Чому золото росте під час кризи?"
  "Що таке волатильність?"
  "Які існують стратегії інвестування в сировину?"
Бот відповість на основі загальних знань без прив'язки до конкретних поточних даних.

<b>/reset</b>
Очистити вашу особисту історію розмови (корисно, якщо хочете розпочати нову тему).

<b>/start</b>
Показати вітальне повідомлення.

─────────────────────────────
⚠️ <i>Вся інформація носить виключно освітній характер. \
Це не є інвестиційною порадою. Завжди консультуйтеся з ліцензованими фахівцями \
перед прийняттям фінансових рішень.</i>
"""


def _get_history(user_id: int) -> list[dict]:
    return _histories[user_id]


def _append_history(user_id: int, role: str, content: str) -> None:
    _histories[user_id].append({"role": role, "content": content})
    if len(_histories[user_id]) > _MAX_HISTORY:
        _histories[user_id] = _histories[user_id][2:]


def build_main_menu() -> InlineKeyboardMarkup:
    """Inline-клавіатура з усіма підтримуваними активами."""
    def b(text: str, asset: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(text=text, callback_data=f"analyze:{asset}")

    return InlineKeyboardMarkup(inline_keyboard=[
        [b("🛢 Нафта WTI",      "oil"),      b("🛢 Нафта Brent",  "brent")],
        [b("⚡ Природний газ",  "gas")],
        [b("🥇 Золото",         "gold"),      b("🥈 Срібло",        "silver")],
        [b("🟠 Мідь",           "copper"),    b("⚪ Платина",        "platinum")],
        [b("🌾 Пшениця",        "wheat"),     b("🌽 Кукурудза",     "corn")],
        [b("🫘 Соя",            "soybeans"),  b("☕ Кава",           "coffee"),  b("🍬 Цукор", "sugar")],
        [b("₿ Bitcoin",         "bitcoin"),   b("Ξ Ethereum",       "ethereum")],
        [b("🏅 PAXG (золото)",  "PAXG"),      b("◎ Solana",         "solana")],
    ])


async def _send_html(message: Message, text: str) -> None:
    """Надсилає HTML-повідомлення, розбиваючи на частини за потреби."""
    for part in split_message(text, max_length=4096):
        await message.answer(part, parse_mode=ParseMode.HTML)


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        _WELCOME_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=build_main_menu(),
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(_HELP_TEXT, parse_mode=ParseMode.HTML)


@router.message(Command("menu"))
async def cmd_menu(message: Message) -> None:
    await message.answer(
        "📊 <b>Оберіть актив для аналізу:</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=build_main_menu(),
    )


@router.message(Command("reset"))
async def cmd_reset(message: Message) -> None:
    user_id = message.from_user.id  # type: ignore[union-attr]
    _histories[user_id].clear()
    await message.answer("✅ Історію розмови очищено.", parse_mode=ParseMode.HTML)


async def _perform_analysis(query: str, user_id: int) -> tuple[str, str]:
    """Завантажує дані і генерує аналіз. Повертає (found_note, analysis_html)."""
    market_data_text = ""
    found_note = ""

    yf_ticker = yahoo_finance.find_ticker(query)
    if yf_ticker:
        yf_data = await yahoo_finance.search_and_fetch(query)
        if yf_data:
            market_data_text = yahoo_finance.format_commodity_data(yf_data)
            found_note = (
                f"📡 <b>Дані завантажено:</b> {yf_data['name_uk']} "
                f"({yf_data['ticker']}) via Yahoo Finance\n\n"
            )
        else:
            found_note = f"⚠️ Не вдалося отримати дані для <b>{query}</b>. Аналіз на основі загальних знань.\n\n"
    else:
        coin_info = await coingecko.search_coin(query)
        if coin_info:
            raw_data = await coingecko.get_market_data(coin_info["id"])
            if raw_data:
                market_data_text = coingecko.format_market_data(raw_data)
                found_note = (
                    f"📡 <b>Дані завантажено:</b> {coin_info['name']} "
                    f"({coin_info['symbol'].upper()}) via CoinGecko\n\n"
                )
            else:
                found_note = (
                    f"⚠️ Актив <b>{coin_info['name']}</b> знайдено, "
                    "але ринкові дані недоступні.\n\n"
                )
        else:
            found_note = f"⚠️ Актив <b>{query}</b> не знайдено. Аналіз на основі загальних знань.\n\n"

    history = _get_history(user_id)
    user_prompt = f"Проаналізуй актив: {query}"
    analysis_raw = await claude_client.get_analysis(
        user_message=user_prompt,
        market_data_text=market_data_text,
        history=history,
    )
    analysis_html = md_to_html(analysis_raw)
    _append_history(user_id, "user", user_prompt)
    _append_history(user_id, "assistant", analysis_raw)
    return found_note, analysis_html


@router.message(Command("analyze"))
async def cmd_analyze(message: Message, command: CommandObject) -> None:
    query = (command.args or "").strip()
    if not query:
        await message.answer(
            "⚠️ Вкажіть назву або тикер активу.\n"
            "Наприклад: <code>/analyze bitcoin</code> або скористайтеся /menu",
            parse_mode=ParseMode.HTML,
        )
        return

    user_id = message.from_user.id  # type: ignore[union-attr]
    processing_msg = await message.answer("⏳ Шукаю дані та формую аналіз...")
    try:
        found_note, analysis_html = await _perform_analysis(query, user_id)
    except Exception as exc:
        logger.error("Analysis error in /analyze: %s", exc)
        await processing_msg.delete()
        await message.answer(
            "❌ Виникла помилка при зверненні до AI. Спробуйте пізніше.",
            parse_mode=ParseMode.HTML,
        )
        return
    await processing_msg.delete()
    await _send_html(message, found_note + analysis_html)


@router.callback_query(lambda c: c.data and c.data.startswith("analyze:"))
async def callback_analyze(callback: CallbackQuery) -> None:
    query = callback.data.split(":", 1)[1]  # type: ignore[union-attr]
    await callback.answer()  # прибрати індикатор завантаження на кнопці

    user_id = callback.from_user.id  # type: ignore[union-attr]
    processing_msg = await callback.message.answer("⏳ Шукаю дані та формую аналіз...")  # type: ignore[union-attr]
    try:
        found_note, analysis_html = await _perform_analysis(query, user_id)
    except Exception as exc:
        logger.error("Analysis error in callback: %s", exc)
        await processing_msg.delete()
        await callback.message.answer(  # type: ignore[union-attr]
            "❌ Виникла помилка при зверненні до AI. Спробуйте пізніше.",
            parse_mode=ParseMode.HTML,
        )
        return
    await processing_msg.delete()
    await _send_html(callback.message, found_note + analysis_html)  # type: ignore[union-attr]


@router.message(Command("scan"))
async def cmd_scan(message: Message) -> None:
    """Повний скан усіх ринків — один запит, всі активи."""
    asset_count = len(scanner._COMMODITIES) + len(scanner._CRYPTO)
    processing_msg = await message.answer(
        f"🔄 Сканую {asset_count} активів паралельно...\n"
        "⏳ Це займе ~30 секунд.",
    )
    try:
        result = await scanner.scan_markets()
        result_html = md_to_html(result)
    except Exception as exc:
        logger.error("Scan error: %s", exc)
        await processing_msg.delete()
        await message.answer("❌ Помилка під час сканування. Спробуйте пізніше.", parse_mode=ParseMode.HTML)
        return
    await processing_msg.delete()
    await _send_html(message, result_html)


@router.message(Command("autoscan"))
async def cmd_autoscan(message: Message, command: CommandObject) -> None:
    """Підписка на автоматичне сканування за розкладом."""
    chat_id = message.chat.id
    arg = (command.args or "").strip().lower()

    if arg == "off":
        _autoscan_subs.pop(chat_id, None)
        await message.answer("🔕 Автосканування вимкнено.", parse_mode=ParseMode.HTML)
        return

    # Парсимо інтервал у годинах
    try:
        hours = int(arg) if arg else 12
        if not (1 <= hours <= 168):
            raise ValueError
    except ValueError:
        await message.answer(
            "⚠️ Вкажіть інтервал від 1 до 168 годин.\n"
            "Приклади: <code>/autoscan 6</code>, <code>/autoscan 24</code>, <code>/autoscan off</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    _autoscan_subs[chat_id] = hours
    await message.answer(
        f"✅ <b>Автосканування увімкнено.</b>\n"
        f"Скан надходитиме кожні <b>{hours} год</b>.\n\n"
        f"Перший скан — зараз 🔄",
        parse_mode=ParseMode.HTML,
    )

    # Негайно запускаємо перший скан
    asset_count = len(scanner._COMMODITIES) + len(scanner._CRYPTO)
    processing_msg = await message.answer(f"🔄 Сканую {asset_count} активів...")
    try:
        result = await scanner.scan_markets()
        result_html = md_to_html(result)
    except Exception as exc:
        logger.error("Autoscan first-run error: %s", exc)
        await processing_msg.delete()
        return
    await processing_msg.delete()
    await _send_html(message, result_html)


@router.message()
async def text_handler(message: Message) -> None:
    """Обробляє довільні текстові повідомлення — загальні питання про ринки."""
    if not message.text:
        return

    user_id = message.from_user.id  # type: ignore[union-attr]
    user_text = message.text.strip()

    processing_msg = await message.answer("⏳ Аналізую...")

    try:
        history = _get_history(user_id)
        analysis_raw = await claude_client.get_analysis(
            user_message=user_text,
            history=history,
        )
        analysis_html = md_to_html(analysis_raw)
        _append_history(user_id, "user", user_text)
        _append_history(user_id, "assistant", analysis_raw)
    except Exception as exc:
        logger.error("Claude error in text handler: %s", exc)
        await processing_msg.delete()
        await message.answer(
            "❌ Виникла помилка при зверненні до AI. Спробуйте пізніше.",
            parse_mode=ParseMode.HTML,
        )
        return

    await processing_msg.delete()
    await _send_html(message, analysis_html)
