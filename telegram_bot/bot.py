"""
Telegram-бот: справочник валютных пар Forex.

Архитектура обработки сообщения (промпт из F_prompt.md):
  1. Текст пользователя → Ollama (JSON {"tool":...} или обычный текст)
  2. Если нужен инструмент → HTTP-запрос к MCP-серверу
  3. Результат инструмента → Ollama (формирование финального ответа)
  4. Ответ пользователю в Telegram
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

# Подключить общий модуль логирования из корня проекта
sys.path.insert(0, str(Path(__file__).parent.parent))
from logging_setup import setup_logging  # noqa: E402

from aiogram import Bot, Dispatcher, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError
from aiogram.filters import Command
from aiogram.types import Message

from config import Settings, get_settings
from llm_client import LLMResponse, OllamaClient
from mcp_client import MCPClient
from quick_route import try_quick_decision

logger = setup_logging("forex-bot")

# Дисклеймер в конце каждого ответа (учебный справочник, не инвестиционный совет)
DISCLAIMER = (
    "\n\n<i>ℹ️ Справочный учебный ассистент. Не является инвестиционной рекомендацией.</i>"
)


async def process_message(
    user_text: str,
    llm: OllamaClient,
    mcp: MCPClient,
) -> str:
    """
    Основная логика обработки сообщения пользователя.
    Двухшаговая агентная схема: decide_action → call_tool → format_final_answer.
    """
    logger.info("Сообщение пользователя: %s", user_text[:200])

    # Быстрый разбор очевидных запросов (id, калькулятор, категории)
    used_quick_route = False
    decision: LLMResponse | None = try_quick_decision(user_text)
    if decision:
        used_quick_route = True
        logger.info("Быстрый маршрут: tool=%s", decision.tool_name)

    # Шаг 1: спросить у LLM, если быстрый маршрут не сработал
    if decision is None:
        try:
            decision = await llm.decide_action(user_text)
            logger.info(
                "Решение LLM: need_tool=%s, tool=%s",
                decision.need_tool,
                decision.tool_name,
            )
        except RuntimeError as exc:
            logger.error("Ошибка решения LLM: %s", exc)
            # Резерв: повторить быстрый разбор; иначе — понятная ошибка
            decision = try_quick_decision(user_text)
            if decision is None:
                return (
                    "Не удалось подключиться к Ollama.\n\n"
                    "Проверьте:\n"
                    "• Ollama запущена (`ollama serve`)\n"
                    "• Модель загружена (`ollama pull qwen3:14b`)\n"
                    "• В .env: OLLAMA_BASE_URL=http://localhost:11434\n\n"
                    f"Ошибка: {exc}"
                )
            used_quick_route = True
            logger.info("Резервный быстрый маршрут после ошибки Ollama: %s", decision.tool_name)

    # Инструмент не нужен — отвечаем сразу (приветствие, общий вопрос)
    if not decision.need_tool:
        return decision.final_answer or (
            "Я могу показать валютные пары, найти пару, добавить новую и помочь с расчётами. "
            "Например: «покажи major пары» или «найди EUR/USD»."
        )

    if not decision.tool_name:
        return "Понял, что нужен инструмент, но не смог определить какой. Уточните запрос?"

    # Шаг 2: вызвать MCP-инструмент по HTTP
    try:
        tool_result = await mcp.call_tool(decision.tool_name, decision.arguments)
    except RuntimeError as exc:
        logger.error("Ошибка вызова MCP: %s", exc)
        return f"Ошибка при вызове инструмента: {exc}"

    # Шаг 3: оформить результат (быстрый маршрут — без Ollama)
    if used_quick_route:
        return _fallback_format(decision.tool_name, tool_result)

    try:
        answer = await llm.format_final_answer(user_text, decision.tool_name, tool_result)
        return answer
    except RuntimeError as exc:
        logger.error("Ошибка форматирования ответа: %s", exc)
        return _fallback_format(decision.tool_name, tool_result)


def _pair_line(index: int, pair: dict) -> str:
    """Строка списка с рангом и уровнем востребованности."""
    rank = pair.get("popularity_rank")
    tier_label = pair.get("popularity_tier_label")
    extra = ""
    if rank is not None and tier_label:
        extra = f", востребованность: #{rank} ({tier_label})"
    return f"{index}. {pair['symbol']} ({pair['category']}{extra}) — {pair['description']}"


def _fallback_format(tool_name: str, result: dict) -> str:
    """Запасное форматирование результата, если Ollama недоступна на шаге 3."""
    if tool_name == "calculate":
        return f"Результат: {result.get('expression')} = {result.get('result')}"
    if tool_name == "get_exchange_rate":
        rate = result.get("rate")
        updated = result.get("updated_at") or "неизвестно"
        return (
            f"💱 {result.get('symbol')}: {rate}\n"
            f"Обратный курс {result.get('quote_currency')}/{result.get('base_currency')}: "
            f"{result.get('inverse_rate')}\n"
            f"Источник: {result.get('source')}\n"
            f"Обновлено: {updated}"
        )
    if tool_name in (
        "list_currency_pairs",
        "find_currency_pair",
        "find_currency_pair_by_id",
        "find_pairs_by_category",
        "get_pairs_by_popularity",
    ):
        pairs = result.get("pairs", [])
        if not pairs:
            return "Ничего не найдено."
        show = pairs[:20]
        lines = [_pair_line(i, p) for i, p in enumerate(show, 1)]
        extra = f"\n... и ещё {len(pairs) - 20}" if len(pairs) > 20 else ""
        if result.get("sort") == "popularity":
            if result.get("tier_label"):
                header = f"Пары с уровнем востребованности «{result['tier_label']}»:\n"
            else:
                n = result.get("limit", len(pairs))
                header = f"Топ {n} валютных пар по востребованности (справочный рейтинг):\n"
            return header + "\n".join(lines) + extra
        return f"Найдено {len(pairs)} пар:\n" + "\n".join(lines) + extra
    if tool_name == "add_currency_pair":
        pair = result.get("pair", {})
        return f"✅ Добавлена пара {pair.get('symbol')} ({pair.get('category')})"
    return str(result)


def create_bot(settings: Settings) -> Bot:
    """
    Создать экземпляр Telegram-бота.
    Если задан TELEGRAM_PROXY — использовать SOCKS/HTTP прокси (нужен при блокировке api.telegram.org).
    """
    if settings.telegram_proxy:
        logger.info("Используется прокси Telegram: %s", settings.telegram_proxy)
        session = AiohttpSession(proxy=settings.telegram_proxy)
        return Bot(token=settings.telegram_api_token, session=session)
    return Bot(token=settings.telegram_api_token)


async def main() -> None:
    """Точка входа: инициализация бота, регистрация обработчиков, запуск polling."""
    settings = get_settings()
    bot = create_bot(settings)
    dp = Dispatcher()

    # Клиенты для Ollama и MCP-сервера
    llm = OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=settings.ollama_timeout,
    )
    mcp = MCPClient(
        base_url=settings.mcp_server_url,
        timeout=settings.http_timeout,
    )

    @dp.message(Command("start"))
    async def cmd_start(message: Message) -> None:
        """Команда /start — приветствие и примеры запросов."""
        await message.answer(
            "👋 Привет! Я справочный ассистент по валютным парам Forex.\n\n"
            "Могу:\n"
            "• показать все пары или только major/minor/exotic\n"
            "• найти пару по символу или валюте\n"
            "• добавить новую пару\n"
            "• посчитать выражение\n\n"
            "Примеры:\n"
            "«покажи major пары»\n"
            "«найди EUR/USD»\n"
            "«найди пары с JPY»\n"
            "«курс EUR/USD»\n"
            "«посчитай 25 * (7 + 3)»"
            + DISCLAIMER,
            parse_mode=ParseMode.HTML,
        )

    @dp.message(Command("health"))
    async def cmd_health(message: Message) -> None:
        """Команда /health — проверка MCP-сервера и Ollama."""
        lines: list[str] = []
        try:
            health = await mcp.health_check()
            lines.append(f"✅ MCP сервер: OK (пар: {health.get('pairs_count', '?')})")
        except Exception as exc:
            lines.append(f"❌ MCP сервер: {exc}")

        if await llm.health_check():
            lines.append(f"✅ Ollama: OK ({settings.ollama_model})")
        else:
            lines.append(f"❌ Ollama: недоступна ({settings.ollama_base_url})")

        await message.answer("\n".join(lines))

    @dp.message(F.text)
    async def handle_text(message: Message) -> None:
        """Обработчик всех текстовых сообщений."""
        if not message.text:
            return
        await message.bot.send_chat_action(message.chat.id, "typing")

        # Для запросов через Ollama — промежуточное сообщение, если ответ долгий
        status_msg = None
        notify_task: asyncio.Task[None] | None = None
        if try_quick_decision(message.text) is None:

            async def _notify_slow() -> None:
                nonlocal status_msg
                await asyncio.sleep(8)
                status_msg = await message.answer("⏳ Обрабатываю запрос, модель думает…")

            notify_task = asyncio.create_task(_notify_slow())

        try:
            reply = await process_message(message.text, llm, mcp)
            if notify_task and not notify_task.done():
                notify_task.cancel()
            if status_msg:
                try:
                    await status_msg.delete()
                except Exception:
                    pass
            await message.answer(reply + DISCLAIMER, parse_mode=ParseMode.HTML)
        except Exception as exc:
            if notify_task and not notify_task.done():
                notify_task.cancel()
            logger.exception("Непредвиденная ошибка")
            await message.answer(
                "Произошла ошибка. Попробуйте переформулировать запрос."
                f"\n\n<i>{exc}</i>",
                parse_mode=ParseMode.HTML,
            )

    import os

    logger.info(
        "Запуск бота (pid=%d). Модель: %s, MCP: %s, quick_route=on",
        os.getpid(),
        settings.ollama_model,
        settings.mcp_server_url,
    )
    try:
        await dp.start_polling(bot)
    except TelegramNetworkError as exc:
        logger.error("Нет доступа к Telegram API: %s", exc)
        print(
            "\n[ОШИБКА] Нет доступа к api.telegram.org.\n"
            "Возможные решения:\n"
            "  1. Включите VPN\n"
            "  2. Укажите прокси в .env: TELEGRAM_PROXY=socks5://127.0.0.1:10808\n"
            "  3. Проверьте файрвол / антивирус\n"
        )
        raise SystemExit(1) from exc


if __name__ == "__main__":
    asyncio.run(main())
