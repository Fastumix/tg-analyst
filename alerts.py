"""Система цінових алертів."""

import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class Alert:
    chat_id: int
    asset_key: str          # пошуковий ключ (напр. "gold", "bitcoin")
    name: str               # відображувана назва
    ticker: str             # тикер для показу (GC=F, BTC-USD тощо)
    operator: str           # ">" або "<"
    threshold: float


_alerts: list[Alert] = []


def add_alert(chat_id: int, asset_key: str, name: str,
              ticker: str, operator: str, threshold: float) -> None:
    # Видаляємо дублікат для тієї ж умови
    _alerts[:] = [
        a for a in _alerts
        if not (a.chat_id == chat_id
                and a.asset_key.lower() == asset_key.lower()
                and a.operator == operator)
    ]
    _alerts.append(Alert(chat_id, asset_key, name, ticker, operator, threshold))


def remove_all(chat_id: int) -> int:
    before = len(_alerts)
    _alerts[:] = [a for a in _alerts if a.chat_id != chat_id]
    return before - len(_alerts)


def list_alerts(chat_id: int) -> list[Alert]:
    return [a for a in _alerts if a.chat_id == chat_id]


def parse_alert_args(args: str) -> Optional[tuple[str, str, float]]:
    """
    Парсить аргументи команди /alert.
    Приклади: 'gold > 3500', 'bitcoin < 50000'
    Повертає (asset, operator, threshold) або None якщо невалідно.
    """
    parts = args.strip().split()
    # Підтримуємо: "gold > 3500" або "gold>3500"
    if len(parts) == 3:
        asset, op, val = parts
    elif len(parts) == 1:
        # спробуємо розбити по > або <
        for sep in (">", "<"):
            if sep in parts[0]:
                sp = parts[0].split(sep, 1)
                if len(sp) == 2:
                    asset, val = sp
                    op = sep
                    break
        else:
            return None
    else:
        return None

    if op not in (">", "<"):
        return None
    try:
        threshold = float(val.replace(",", "."))
    except ValueError:
        return None
    return asset.strip(), op, threshold


async def check_and_notify(bot) -> None:
    """Перевіряє всі активні алерти і надсилає сповіщення при спрацюванні."""
    import coingecko
    import yahoo_finance

    to_remove: list[Alert] = []

    for alert in list(_alerts):
        try:
            price: Optional[float] = None

            yf_ticker = yahoo_finance.find_ticker(alert.asset_key)
            if yf_ticker:
                data = await yahoo_finance.search_and_fetch(alert.asset_key)
                if data:
                    price = data["current_price"]
            else:
                coin = await coingecko.search_coin(alert.asset_key)
                if coin:
                    raw = await coingecko.get_market_data(coin["id"])
                    if raw:
                        price = raw.get("market_data", {}).get("current_price", {}).get("usd")

            if price is None:
                continue

            hit = (alert.operator == ">" and price > alert.threshold) or \
                  (alert.operator == "<" and price < alert.threshold)

            if hit:
                emoji = "🟢" if alert.operator == ">" else "🔴"
                msg = (
                    f"{emoji} <b>Алерт спрацював!</b>\n\n"
                    f"<b>{alert.name}</b> ({alert.ticker})\n"
                    f"Поточна ціна: <b>${price:,.4f}</b>\n"
                    f"Ваша умова: <code>{alert.operator} ${alert.threshold:,.2f}</code>"
                )
                await bot.send_message(alert.chat_id, msg, parse_mode="HTML")
                to_remove.append(alert)

        except Exception as exc:
            logger.warning("Alert check error (%s): %s", alert.asset_key, exc)

    for a in to_remove:
        try:
            _alerts.remove(a)
        except ValueError:
            pass
