"""Быстрый разбор простых запросов без Ollama (резервный путь)."""

from __future__ import annotations

import re

from llm_client import LLMResponse

# «покажи пару id 7», «найди id: 12», «валютная пара id 5»
_ID_QUERY = re.compile(
    r"(?:id|ид)\s*[:#]?\s*(\d+)",
    re.IGNORECASE,
)

# «курс EUR/USD», «цена eurusd», «сколько стоит GBP/JPY»
_PAIR_SYMBOL = re.compile(
    r"([A-Za-z]{3}/[A-Za-z]{3}|[A-Za-z]{6})",
    re.IGNORECASE,
)

_RATE_WORDS = ("курс", "цена", "стоим", "котиров", "rate", "price")

# «посчитай 2+2», «сколько будет 25 * 3»
_CALC_QUERY = re.compile(
    r"(?:посчитай|вычисли|сколько\s+будет|calculate)\s+(.+)",
    re.IGNORECASE,
)

# «покажи major пары», «мажорные пары»
_CATEGORY_QUERY = re.compile(
    r"(?:major|minor|exotic|мажорн\w*|минорн\w*|экзотич\w*)",
    re.IGNORECASE,
)

# «top 10», «топ 5 валютных пар»
_TOP_QUERY = re.compile(
    r"(?:top|топ)\s*(\d+)?",
    re.IGNORECASE,
)

_POPULARITY_WORDS = (
    "востребован",
    "популярн",
    "ликвидн",
    "торгуем",
    "востребованн",
    "классификац",
)

_TIER_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("very_high", ("очень высок", "максимальн")),
    ("high", ("высок",)),
    ("medium", ("средн",)),
    ("low", ("низк",)),
)

_CATEGORY_MAP = {
    "major": "major",
    "minor": "minor",
    "exotic": "exotic",
    "мажорные": "major",
    "мажор": "major",
    "минорные": "minor",
    "минор": "minor",
    "экзотические": "exotic",
    "экзотик": "exotic",
}


def try_quick_decision(user_text: str) -> LLMResponse | None:
    """
    Распознать очевидные запросы по шаблону.
    Возвращает LLMResponse или None, если нужен полный разбор через Ollama.
    """
    text = user_text.strip()
    lower = text.lower()

    # Поиск по id
    id_match = _ID_QUERY.search(text)
    if id_match and any(k in lower for k in ("пар", "валют", "найди", "покаж", "find", "show")):
        return LLMResponse(
            need_tool=True,
            tool_name="find_currency_pair_by_id",
            arguments={"id": int(id_match.group(1))},
        )

    # Актуальный курс пары
    if any(w in lower for w in _RATE_WORDS) or (
        "сколько стоит" in lower and _PAIR_SYMBOL.search(text)
    ):
        pair_match = _PAIR_SYMBOL.search(text)
        if pair_match:
            return LLMResponse(
                need_tool=True,
                tool_name="get_exchange_rate",
                arguments={"symbol": pair_match.group(1)},
            )

    # Калькулятор
    calc_match = _CALC_QUERY.search(text)
    if calc_match:
        return LLMResponse(
            need_tool=True,
            tool_name="calculate",
            arguments={"expression": calc_match.group(1).strip()},
        )

    # Топ N / уровень востребованности
    if any(k in lower for k in ("пар", "валют", "форекс", "forex", "покаж", "список", "классиф")):
        top_match = _TOP_QUERY.search(lower)
        tier_code = None
        for code, words in _TIER_PATTERNS:
            if any(w in lower for w in words) and any(w in lower for w in _POPULARITY_WORDS):
                tier_code = code
                break

        if top_match or tier_code or any(k in lower for k in _POPULARITY_WORDS):
            args: dict[str, int | str] = {}
            if top_match and top_match.group(1):
                args["limit"] = max(1, min(int(top_match.group(1)), 100))
            elif (top_match or any(k in lower for k in _POPULARITY_WORDS)) and not tier_code:
                args["limit"] = 10
            if tier_code:
                args["tier"] = tier_code
            return LLMResponse(
                need_tool=True,
                tool_name="get_pairs_by_popularity",
                arguments=args,
            )

    # Категория пар
    if any(k in lower for k in ("пар", "валют", "покаж", "список", "все")):
        cat_match = _CATEGORY_QUERY.search(lower)
        if cat_match:
            word = cat_match.group(0).lower()
            category = _CATEGORY_MAP.get(word, word)
            if category in ("major", "minor", "exotic"):
                return LLMResponse(
                    need_tool=True,
                    tool_name="find_pairs_by_category",
                    arguments={"category": category},
                )
        if any(k in lower for k in ("все пары", "все валютные", "список пар", "все валют")):
            return LLMResponse(need_tool=True, tool_name="list_currency_pairs", arguments={})

    return None
