"""HTTP-сервер forex-pairs-mcp с MCP-совместимыми JSON Schema инструментами."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

# Подключить общий модуль логирования из корня проекта
sys.path.insert(0, str(Path(__file__).parent.parent))
from logging_setup import setup_logging  # noqa: E402

from db import count_pairs, init_db
from tools import TOOL_SCHEMAS, dispatch_tool

logger = setup_logging("forex-pairs-mcp")

# Приложение FastAPI — точка входа для HTTP-запросов от Telegram-бота
app = FastAPI(
    title="forex-pairs-mcp",
    description="MCP-совместимый HTTP-сервер справочника валютных пар",
    version="1.0.0",
)


@app.middleware("http")
async def log_http_requests(request: Request, call_next):
    """Логировать входящие HTTP-запросы и время ответа."""
    start = time.perf_counter()
    logger.info("→ %s %s", request.method, request.url.path)
    try:
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "← %s %s → %s (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response
    except Exception:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.exception(
            "✗ %s %s — ошибка (%.1f ms)",
            request.method,
            request.url.path,
            elapsed_ms,
        )
        raise


# --- Pydantic-модели для валидации входящих JSON-тел запросов ---

class ToolCallRequest(BaseModel):
    """Универсальный запрос к инструменту через POST /call/{tool_name}."""
    arguments: dict[str, Any] = Field(default_factory=dict)


class ListPairsRequest(BaseModel):
    """Запрос списка пар; category необязателен."""
    category: str | None = None


class FindPairRequest(BaseModel):
    """Запрос поиска пары по символу или валюте."""
    symbol: str


class FindPairByIdRequest(BaseModel):
    """Запрос поиска пары по числовому id."""
    id: int = Field(ge=1)


class FindByCategoryRequest(BaseModel):
    """Запрос поиска пар по категории (major / minor / exotic)."""
    category: str


class AddPairRequest(BaseModel):
    """Запрос добавления новой валютной пары."""
    symbol: str
    base_currency: str
    quote_currency: str
    category: str
    description: str


class CalculateRequest(BaseModel):
    """Запрос вычисления математического выражения."""
    expression: str


class ExchangeRateRequest(BaseModel):
    """Запрос актуального справочного курса валютной пары."""
    symbol: str


@app.on_event("startup")
async def startup() -> None:
    """При старте сервера: инициализация БД и лог количества пар."""
    init_db()
    logger.info("Сервер запущен. Пар в БД: %d", count_pairs())


@app.get("/health")
async def health() -> dict[str, Any]:
    """Проверка работоспособности сервера."""
    return {"status": "ok", "pairs_count": count_pairs()}


@app.get("/tools")
async def list_tools() -> dict[str, Any]:
    """Список MCP-инструментов с JSON Schema (для документации и клиентов)."""
    return {"tools": TOOL_SCHEMAS}


@app.post("/tools/list_currency_pairs")
async def api_list_currency_pairs(body: ListPairsRequest | None = None) -> dict[str, Any]:
    """Эндпоинт: получить список валютных пар."""
    args = body.model_dump() if body else {}
    try:
        return dispatch_tool("list_currency_pairs", args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/tools/find_pairs_by_category")
async def api_find_pairs_by_category(body: FindByCategoryRequest) -> dict[str, Any]:
    """Эндпоинт: найти пары по категории (алиас из F_prompt.md)."""
    try:
        return dispatch_tool("find_pairs_by_category", body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail="Параметр category обязателен") from exc


@app.post("/tools/find_currency_pair_by_id")
async def api_find_currency_pair_by_id(body: FindPairByIdRequest) -> dict[str, Any]:
    """Эндпоинт: найти пару по id."""
    try:
        return dispatch_tool("find_currency_pair_by_id", body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail="Параметр id обязателен") from exc


@app.post("/tools/find_currency_pair")
async def api_find_currency_pair(body: FindPairRequest) -> dict[str, Any]:
    """Эндпоинт: найти валютную пару."""
    try:
        return dispatch_tool("find_currency_pair", body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail="Параметр symbol обязателен") from exc


@app.post("/tools/add_currency_pair")
async def api_add_currency_pair(body: AddPairRequest) -> dict[str, Any]:
    """Эндпоинт: добавить валютную пару."""
    try:
        return dispatch_tool("add_currency_pair", body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/tools/calculate")
async def api_calculate(body: CalculateRequest) -> dict[str, Any]:
    """Эндпоинт: безопасный калькулятор."""
    try:
        return dispatch_tool("calculate", body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/tools/get_exchange_rate")
async def api_get_exchange_rate(body: ExchangeRateRequest) -> dict[str, Any]:
    """Эндпоинт: актуальный справочный курс валютной пары."""
    try:
        return dispatch_tool("get_exchange_rate", body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/call/{tool_name}")
async def generic_tool_call(tool_name: str, body: ToolCallRequest) -> dict[str, Any]:
    """Универсальный эндпоинт вызова любого MCP-инструмента (используется ботом)."""
    try:
        return dispatch_tool(tool_name, body.arguments)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Отсутствует аргумент: {exc}") from exc


if __name__ == "__main__":
    import os

    # Инициализация БД до запуска uvicorn
    init_db()
    # Хост и порт можно переопределить через переменные окружения MCP_HOST / MCP_PORT
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "8000"))
    uvicorn.run("server:app", host=host, port=port, reload=False)
