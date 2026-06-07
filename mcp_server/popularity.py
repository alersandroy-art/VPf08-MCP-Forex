"""Справочная классификация валютных пар по востребованности (ликвидности на рынке Forex)."""

from __future__ import annotations

# Уровни востребованности (учебный справочник, не live-данные биржи)
TIER_VERY_HIGH = "very_high"
TIER_HIGH = "high"
TIER_MEDIUM = "medium"
TIER_LOW = "low"

TIER_LABELS_RU: dict[str, str] = {
    TIER_VERY_HIGH: "очень высокая",
    TIER_HIGH: "высокая",
    TIER_MEDIUM: "средняя",
    TIER_LOW: "низкая",
}

# Порядок ликвидности: majors → ликвидные minors → региональные exotic → остальные
_MAJOR_ORDER = [
    "EUR/USD",
    "USD/JPY",
    "GBP/USD",
    "AUD/USD",
    "USD/CAD",
    "USD/CHF",
    "NZD/USD",
]

_MINOR_ORDER = [
    "EUR/JPY",
    "GBP/JPY",
    "EUR/GBP",
    "AUD/JPY",
    "EUR/CHF",
    "GBP/CHF",
    "EUR/AUD",
    "EUR/CAD",
    "GBP/AUD",
    "AUD/CHF",
    "CAD/JPY",
    "CHF/JPY",
    "EUR/NZD",
    "GBP/CAD",
    "GBP/NZD",
    "AUD/CAD",
    "AUD/NZD",
    "NZD/JPY",
    "NZD/CHF",
    "NZD/CAD",
    "CAD/CHF",
]

_EXOTIC_ORDER = [
    "USD/CNH",
    "USD/CNY",
    "USD/MXN",
    "USD/SGD",
    "USD/HKD",
    "USD/SEK",
    "USD/NOK",
    "USD/PLN",
    "USD/TRY",
    "USD/ZAR",
    "USD/INR",
    "USD/KRW",
    "USD/THB",
    "USD/DKK",
    "USD/ILS",
    "EUR/TRY",
    "EUR/PLN",
    "EUR/SEK",
    "EUR/NOK",
    "EUR/SGD",
    "EUR/HKD",
    "EUR/INR",
    "USD/BRL",
    "USD/RUB",
    "USD/CZK",
    "USD/HUF",
    "USD/RON",
    "USD/SAR",
    "USD/AED",
    "USD/TWD",
    "USD/PHP",
    "USD/IDR",
    "USD/MYR",
    "USD/CLP",
    "USD/COP",
    "USD/PEN",
    "USD/ARS",
    "USD/EGP",
    "USD/QAR",
    "USD/KWD",
    "USD/BHD",
    "USD/OMR",
    "USD/JOD",
    "USD/NGN",
    "USD/KES",
    "USD/GHS",
    "USD/VND",
    "USD/PKR",
    "USD/BDT",
    "USD/LKR",
    "EUR/ZAR",
    "EUR/MXN",
    "EUR/RUB",
    "EUR/HUF",
    "EUR/CZK",
    "EUR/RON",
    "GBP/TRY",
    "GBP/ZAR",
    "GBP/INR",
    "GBP/SGD",
    "GBP/PLN",
    "AUD/SGD",
    "AUD/THB",
    "AUD/HKD",
    "NZD/SGD",
    "NZD/THB",
    "CAD/SGD",
    "CHF/PLN",
    "CHF/SEK",
    "USD/UAH",
    "EUR/UAH",
    "USD/ISK",
]

POPULARITY_ORDER: list[str] = _MAJOR_ORDER + _MINOR_ORDER + _EXOTIC_ORDER


def _normalize_symbol(symbol: str) -> str:
    """Привести символ к виду EUR/USD (локальная копия без импорта db)."""
    s = symbol.upper().strip().replace("-", "/").replace(" ", "")
    if "/" in s:
        parts = s.split("/")
        if len(parts) == 2 and parts[0] and parts[1]:
            return f"{parts[0]}/{parts[1]}"
        return s
    if len(s) == 6:
        return f"{s[:3]}/{s[3:]}"
    return s

_RANK_BY_SYMBOL: dict[str, int] = {
    symbol: index + 1 for index, symbol in enumerate(POPULARITY_ORDER)
}

# Русские и английские алиасы уровня востребованности
TIER_ALIASES: dict[str, str] = {
    TIER_VERY_HIGH: TIER_VERY_HIGH,
    TIER_HIGH: TIER_HIGH,
    TIER_MEDIUM: TIER_MEDIUM,
    TIER_LOW: TIER_LOW,
    "очень высокая": TIER_VERY_HIGH,
    "очень высокой": TIER_VERY_HIGH,
    "максимальная": TIER_VERY_HIGH,
    "высокая": TIER_HIGH,
    "высокой": TIER_HIGH,
    "средняя": TIER_MEDIUM,
    "средней": TIER_MEDIUM,
    "низкая": TIER_LOW,
    "низкой": TIER_LOW,
}


def tier_for_rank(rank: int) -> str:
    """Определить уровень востребованности по числовому рангу (1 = самая востребованная)."""
    if rank <= 7:
        return TIER_VERY_HIGH
    if rank <= 25:
        return TIER_HIGH
    if rank <= 60:
        return TIER_MEDIUM
    return TIER_LOW


def tier_label_ru(tier: str) -> str:
    """Русское название уровня востребованности."""
    return TIER_LABELS_RU.get(tier, tier)


def normalize_tier(tier: str) -> str:
    """Привести уровень востребованности к стандартному коду."""
    key = tier.lower().strip().replace("ё", "е")
    if key not in TIER_ALIASES:
        allowed = ", ".join(sorted(set(TIER_ALIASES.values())))
        raise ValueError(
            f"Неизвестный уровень востребованности: {tier}. "
            f"Допустимо: {allowed} (или: очень высокая, высокая, средняя, низкая)"
        )
    return TIER_ALIASES[key]


def compute_popularity(symbol: str, category: str) -> tuple[int, str]:
    """Вычислить ранг и уровень востребованности для символа."""
    normalized = _normalize_symbol(symbol)
    if normalized in _RANK_BY_SYMBOL:
        rank = _RANK_BY_SYMBOL[normalized]
    else:
        # Пользовательские пары: грубая оценка по категории
        fallback = {"major": 80, "minor": 90, "exotic": 98}.get(category.lower(), 99)
        rank = fallback
    return rank, tier_for_rank(rank)


def popularity_meta(rank: int, tier: str) -> dict[str, str | int]:
    """Метаданные востребованности для JSON-ответа."""
    return {
        "popularity_rank": rank,
        "popularity_tier": tier,
        "popularity_tier_label": tier_label_ru(tier),
    }
