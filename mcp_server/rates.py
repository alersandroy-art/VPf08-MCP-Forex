"""Получение актуальных справочных курсов валют через внешний API."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from db import normalize_symbol

logger = logging.getLogger(__name__)

DEFAULT_RATES_API_URL = "https://open.er-api.com/v6/latest"
RATES_DISCLAIMER = (
    "Справочный курс из открытого API (обновляется периодически). "
    "Не является котировкой брокера и не для торговых решений."
)


def _parse_pair(symbol: str) -> tuple[str, str]:
    """Разобрать символ пары на base и quote."""
    normalized = normalize_symbol(symbol)
    if "/" not in normalized:
        raise ValueError(
            f"Некорректный символ пары: {symbol}. Пример: EUR/USD или EURUSD"
        )
    base, quote = normalized.split("/", 1)
    if len(base) != 3 or len(quote) != 3:
        raise ValueError(f"Некорректный символ пары: {symbol}")
    return base, quote


def fetch_exchange_rate(symbol: str) -> dict[str, Any]:
    """
    Получить актуальный справочный курс валютной пары.
    Использует open.er-api.com (без API-ключа).
    """
    base, quote = _parse_pair(symbol)
    pair_symbol = f"{base}/{quote}"

    if base == quote:
        return {
            "symbol": pair_symbol,
            "base_currency": base,
            "quote_currency": quote,
            "rate": 1.0,
            "inverse_rate": 1.0,
            "source": "local",
            "updated_at": None,
            "disclaimer": RATES_DISCLAIMER,
        }

    api_base = os.getenv("RATES_API_URL", DEFAULT_RATES_API_URL).rstrip("/")
    url = f"{api_base}/{base}"

    with httpx.Client(timeout=15.0, trust_env=False) as client:
        try:
            response = client.get(url)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise ValueError(
                f"Ошибка API курсов ({exc.response.status_code}): {exc.response.text[:200]}"
            ) from exc
        except httpx.RequestError as exc:
            raise ValueError(
                f"Не удалось получить курс: нет доступа к {api_base}. Проверьте интернет/VPN."
            ) from exc

    if data.get("result") != "success":
        raise ValueError("API курсов вернул ошибку")

    rates: dict[str, float] = data.get("rates", {})
    if quote not in rates:
        raise ValueError(
            f"Курс для {pair_symbol} недоступен: валюта {quote} не поддерживается API"
        )

    rate = float(rates[quote])
    logger.info("Курс %s = %.6f (обновлено: %s)", pair_symbol, rate, data.get("time_last_update_utc"))

    return {
        "symbol": pair_symbol,
        "base_currency": base,
        "quote_currency": quote,
        "rate": rate,
        "inverse_rate": round(1.0 / rate, 6) if rate else None,
        "source": data.get("provider", "open.er-api.com"),
        "updated_at": data.get("time_last_update_utc"),
        "disclaimer": RATES_DISCLAIMER,
    }
