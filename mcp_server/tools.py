"""Реализация MCP-инструментов сервера forex-pairs-mcp."""

from __future__ import annotations

import ast
import logging
import operator
from typing import Any

from db import (
    add_pair,
    find_pair_by_id,
    find_pairs,
    list_pairs,
    list_pairs_by_popularity,
    list_top_pairs,
    normalize_symbol,
)
from popularity import TIER_LABELS_RU, normalize_tier, tier_label_ru
from rates import fetch_exchange_rate

logger = logging.getLogger(__name__)

# Разрешённые математические операции для безопасного калькулятора (без eval)
_SAFE_OPS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _compute_node(node: ast.AST) -> float:
    """Рекурсивно вычислить значение узла AST-дерева выражения."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError(f"Неподдерживаемая константа: {node.value!r}")
    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPS:
            raise ValueError(f"Неподдерживаемый оператор: {op_type.__name__}")
        left = _compute_node(node.left)
        right = _compute_node(node.right)
        # Ограничение степени — защита от слишком тяжёлых вычислений
        if op_type is ast.Pow and abs(right) > 100:
            raise ValueError("Слишком большая степень")
        return float(_SAFE_OPS[op_type](left, right))
    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPS:
            raise ValueError(f"Неподдерживаемый унарный оператор: {op_type.__name__}")
        return float(_SAFE_OPS[op_type](_compute_node(node.operand)))
    if isinstance(node, ast.Expression):
        return _compute_node(node.body)
    raise ValueError(f"Неподдерживаемый узел выражения: {type(node).__name__}")


def safe_calculate(expression: str) -> dict[str, Any]:
    """Безопасно вычислить математическое выражение через AST (без builtin eval)."""
    expr = expression.strip()
    if not expr:
        raise ValueError("Выражение не может быть пустым")

    # Белый список допустимых символов
    allowed_chars = set("0123456789+-*/.()% ")
    if not all(c in allowed_chars for c in expr):
        raise ValueError("Выражение содержит недопустимые символы")

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Синтаксическая ошибка в выражении: {exc}") from exc

    # Проверяем, что в дереве нет запрещённых конструкций (вызовов функций и т.п.)
    for node in ast.walk(tree):
        if not isinstance(
            node,
            (
                ast.Expression,
                ast.BinOp,
                ast.UnaryOp,
                ast.Constant,
                ast.Add,
                ast.Sub,
                ast.Mult,
                ast.Div,
                ast.FloorDiv,
                ast.Mod,
                ast.Pow,
                ast.USub,
                ast.UAdd,
            ),
        ):
            raise ValueError(f"Неподдерживаемая конструкция: {type(node).__name__}")

    result = _compute_node(tree)
    return {"expression": expr, "result": result}


def list_currency_pairs(
    category: str | None = None,
    limit: int | None = None,
    sort: str | None = None,
) -> dict[str, Any]:
    """MCP-инструмент: список валютных пар с фильтром, лимитом и сортировкой по востребованности."""
    if sort == "popularity":
        top_limit = limit or 10
        if top_limit < 1 or top_limit > 100:
            raise ValueError("limit must be between 1 and 100")
        pairs = list_top_pairs(limit=top_limit)
        return {"count": len(pairs), "limit": top_limit, "sort": "popularity", "pairs": pairs}

    if limit is not None and (limit < 1 or limit > 100):
        raise ValueError("limit must be between 1 and 100")

    pairs = list_pairs(category=category, limit=limit)
    result: dict[str, Any] = {"count": len(pairs), "pairs": pairs}
    if limit is not None:
        result["limit"] = limit
    return result


def find_currency_pair(symbol: str) -> dict[str, Any]:
    """MCP-инструмент: поиск пар по символу, коду валюты или числовому id в строке запроса."""
    if not symbol or not symbol.strip():
        raise ValueError("Параметр symbol обязателен")
    pairs = find_pairs(symbol)
    return {"query": symbol, "count": len(pairs), "pairs": pairs}


def find_currency_pair_by_id(pair_id: int) -> dict[str, Any]:
    """MCP-инструмент: поиск одной пары по числовому id в базе."""
    if pair_id < 1:
        raise ValueError("ID должен быть положительным целым числом")
    pair = find_pair_by_id(pair_id)
    pairs = [pair] if pair else []
    return {"id": pair_id, "count": len(pairs), "pairs": pairs}


def add_currency_pair(
    symbol: str,
    base_currency: str,
    quote_currency: str,
    category: str,
    description: str,
) -> dict[str, Any]:
    """MCP-инструмент: добавить новую валютную пару в базу."""
    pair = add_pair(symbol, base_currency, quote_currency, category, description)
    return {"success": True, "pair": pair}


def calculate(expression: str) -> dict[str, Any]:
    """MCP-инструмент: безопасный калькулятор."""
    result = safe_calculate(expression)
    return {"success": True, **result}


# Соответствие русских названий категорий английским кодам (F_prompt.md)
_CATEGORY_ALIASES: dict[str, str] = {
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


def normalize_category(category: str) -> str:
    """Привести категорию к major/minor/exotic (поддержка русских названий)."""
    key = category.lower().strip()
    if key not in _CATEGORY_ALIASES:
        raise ValueError(
            f"Неизвестная категория: {category}. Допустимо: major, minor, exotic "
            "(или мажорные, минорные, экзотические)"
        )
    return _CATEGORY_ALIASES[key]


def find_pairs_by_category(category: str) -> dict[str, Any]:
    """MCP-инструмент (алиас из F_prompt.md): поиск пар по категории."""
    normalized = normalize_category(category)
    return list_currency_pairs(category=normalized)


def get_exchange_rate(symbol: str) -> dict[str, Any]:
    """MCP-инструмент: актуальный справочный курс валютной пары."""
    if not symbol or not symbol.strip():
        raise ValueError("Параметр symbol обязателен")
    return fetch_exchange_rate(symbol)


def get_pairs_by_popularity(
    limit: int | None = None,
    tier: str | None = None,
) -> dict[str, Any]:
    """MCP-инструмент: классификация и список пар по уровню востребованности."""
    normalized_tier = normalize_tier(tier) if tier else None
    pairs = list_pairs_by_popularity(limit=limit, tier=normalized_tier)
    result: dict[str, Any] = {
        "count": len(pairs),
        "sort": "popularity",
        "pairs": pairs,
        "tiers_reference": {
            code: label for code, label in TIER_LABELS_RU.items()
        },
    }
    if limit is not None:
        result["limit"] = limit
    if normalized_tier:
        result["tier"] = normalized_tier
        result["tier_label"] = tier_label_ru(normalized_tier)
    return result


# Описания инструментов в формате MCP JSON Schema (для эндпоинта GET /tools)
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "list_currency_pairs",
        "description": "Возвращает список валютных пар. Опционально фильтр: major, minor, exotic.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Фильтр по категории: major, minor или exotic",
                    "enum": ["major", "minor", "exotic"],
                },
                "limit": {
                    "type": "integer",
                    "description": "Максимум пар в ответе (1–100)",
                    "minimum": 1,
                    "maximum": 100,
                },
                "sort": {
                    "type": "string",
                    "description": "Сортировка: popularity — по востребованности",
                    "enum": ["popularity"],
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_exchange_rate",
        "description": (
            "Актуальный справочный курс валютной пары (например EUR/USD). "
            "Данные из открытого API, обновляются периодически."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Символ пары: EUR/USD, EURUSD, GBP/JPY",
                }
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "get_pairs_by_popularity",
        "description": (
            "Классификация валютных пар по востребованности (очень высокая / высокая / "
            "средняя / низкая). Можно запросить топ-N или фильтр по уровню."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Топ-N самых востребованных пар (1–100)",
                    "minimum": 1,
                    "maximum": 100,
                },
                "tier": {
                    "type": "string",
                    "description": (
                        "Уровень: very_high, high, medium, low "
                        "(или: очень высокая, высокая, средняя, низкая)"
                    ),
                },
            },
            "required": [],
        },
    },
    {
        "name": "find_pairs_by_category",
        "description": "Найти валютные пары по категории: major, minor, exotic (мажорные, минорные, экзотические).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Категория: major | minor | exotic",
                    "enum": ["major", "minor", "exotic"],
                }
            },
            "required": ["category"],
        },
    },
    {
        "name": "find_currency_pair",
        "description": "Поиск пар по символу, базовой или котируемой валюте. Поддерживает EUR/USD и EURUSD.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Символ пары (EUR/USD), код валюты (JPY) или id как строка («5»)",
                }
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "find_currency_pair_by_id",
        "description": "Найти одну валютную пару по числовому id в базе данных.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {
                    "type": "integer",
                    "description": "Числовой id пары в таблице currency_pairs",
                    "minimum": 1,
                }
            },
            "required": ["id"],
        },
    },
    {
        "name": "add_currency_pair",
        "description": "Добавить новую валютную пару в базу данных.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Символ пары, напр. USD/TRY"},
                "base_currency": {"type": "string", "description": "Базовая валюта"},
                "quote_currency": {"type": "string", "description": "Котируемая валюта"},
                "category": {
                    "type": "string",
                    "enum": ["major", "minor", "exotic"],
                    "description": "Категория пары",
                },
                "description": {"type": "string", "description": "Краткое описание"},
            },
            "required": ["symbol", "base_currency", "quote_currency", "category", "description"],
        },
    },
    {
        "name": "calculate",
        "description": "Безопасный калькулятор (+, -, *, /, %, **, скобки).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Математическое выражение, напр. 25 * (7 + 3)",
                }
            },
            "required": ["expression"],
        },
    },
]


def dispatch_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Маршрутизатор: вызвать нужный инструмент по имени."""
    logger.info("Вызов инструмента: %s, аргументы: %s", name, arguments)

    if name == "list_currency_pairs":
        category = arguments.get("category")
        if category:
            category = normalize_category(category)
        limit = arguments.get("limit")
        if limit is not None:
            limit = int(limit)
        sort = arguments.get("sort")
        return list_currency_pairs(category=category, limit=limit, sort=sort)
    if name == "find_pairs_by_category":
        return find_pairs_by_category(category=arguments["category"])
    if name == "get_exchange_rate":
        return get_exchange_rate(symbol=arguments["symbol"])
    if name == "get_pairs_by_popularity":
        limit = arguments.get("limit")
        if limit is not None:
            limit = int(limit)
        tier = arguments.get("tier")
        return get_pairs_by_popularity(limit=limit, tier=tier)
    if name == "find_currency_pair":
        return find_currency_pair(symbol=arguments["symbol"])
    if name == "find_currency_pair_by_id":
        return find_currency_pair_by_id(pair_id=int(arguments["id"]))
    if name == "add_currency_pair":
        return add_currency_pair(
            symbol=arguments["symbol"],
            base_currency=arguments["base_currency"],
            quote_currency=arguments["quote_currency"],
            category=arguments["category"],
            description=arguments["description"],
        )
    if name == "calculate":
        return calculate(expression=arguments["expression"])

    raise ValueError(f"Неизвестный инструмент: {name}")
