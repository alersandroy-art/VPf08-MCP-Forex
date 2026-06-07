"""Клиент Ollama: выбор инструмента через F_prompt.md и формирование финального ответа."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger(__name__)

# Путь к промпту бота (корень проекта)
_F_PROMPT_PATH = Path(__file__).parent.parent / "F_prompt.md"

# Промпт для второго шага: оформить результат инструмента в читаемый ответ
FINAL_ANSWER_PROMPT = """Ты — справочный ассистент по валютным парам Forex.
Сформируй красивый структурированный ответ пользователю на русском языке.
Используй данные из результата инструмента. Не давай инвестиционных рекомендаций.
Отвечай обычным текстом (не JSON). Будь кратким и понятным.

Запрос пользователя: {user_message}
Инструмент: {tool_name}
Результат инструмента:
{tool_result}
"""


def load_system_prompt() -> str:
    """Загрузить системный промпт из F_prompt.md."""
    if not _F_PROMPT_PATH.exists():
        raise FileNotFoundError(
            f"Файл промпта не найден: {_F_PROMPT_PATH}. "
            "Создайте F_prompt.md в корне проекта."
        )
    return _F_PROMPT_PATH.read_text(encoding="utf-8").strip()


class LLMResponse(BaseModel):
    """Внутреннее представление решения модели (нужен ли MCP-инструмент)."""

    need_tool: bool
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    final_answer: str = ""


class OllamaClient:
    """Асинхронный клиент локального Ollama API (/api/chat)."""

    def __init__(self, base_url: str, model: str, timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._system_prompt: str | None = None

    @property
    def system_prompt(self) -> str:
        """Кэшированный промпт из F_prompt.md."""
        if self._system_prompt is None:
            self._system_prompt = load_system_prompt()
        return self._system_prompt

    async def _chat(
        self,
        messages: list[dict[str, str]],
        format_json: bool = False,
        max_tokens: int | None = None,
    ) -> str:
        """Отправить запрос в Ollama и вернуть текст ответа модели."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if format_json:
            payload["format"] = "json"
        if max_tokens is not None:
            payload["options"] = {"num_predict": max_tokens}

        # trust_env=False — не использовать SOCKS/HTTP прокси VPN для локального Ollama
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            try:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
                return data.get("message", {}).get("content", "")
            except httpx.HTTPStatusError as exc:
                raise RuntimeError(
                    f"Ошибка Ollama API ({exc.response.status_code}): {exc.response.text}"
                ) from exc
            except httpx.RequestError as exc:
                raise RuntimeError(
                    f"Не удалось подключиться к Ollama ({self.base_url}). "
                    "Убедитесь, что Ollama запущена и модель загружена."
                ) from exc

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        """Извлечь JSON из ответа модели (убрать markdown-обёртку, найти {…} в тексте)."""
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                return json.loads(match.group())
            raise

    @staticmethod
    def _parse_decision(raw: str) -> LLMResponse:
        """
        Разобрать ответ модели по правилам F_prompt.md:
        - JSON {"tool": "...", "arguments": {...}} → вызов инструмента
        - Обычный текст → финальный ответ без инструмента
        - Поддержка legacy-формата need_tool/tool_name для обратной совместимости
        """
        text = raw.strip()
        if not text:
            return LLMResponse(
                need_tool=False,
                final_answer="Не понял запрос. Уточните, пожалуйста, что вы хотите сделать?",
            )

        # Попытка распарсить как JSON
        try:
            parsed = OllamaClient._extract_json(text)
        except json.JSONDecodeError:
            # F_prompt: «Если инструмент не нужен — обычный текст»
            return LLMResponse(need_tool=False, final_answer=text)

        # Формат F_prompt.md: {"tool": "...", "arguments": {...}}
        if "tool" in parsed and parsed["tool"]:
            return LLMResponse(
                need_tool=True,
                tool_name=str(parsed["tool"]),
                arguments=parsed.get("arguments") or {},
            )

        # Legacy-формат (need_tool / tool_name) — для тестов и старых ответов
        if "need_tool" in parsed:
            return LLMResponse.model_validate(parsed)

        # JSON без поля tool — трактуем как текстовый ответ
        return LLMResponse(need_tool=False, final_answer=text)

    async def decide_action(self, user_message: str, retry: int = 1) -> LLMResponse:
        """
        Шаг 1: определить, нужен ли MCP-инструмент (промпт из F_prompt.md).
        При битом JSON с полем tool — повторить запрос к модели.
        """
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_message},
        ]

        last_error: Exception | None = None
        for attempt in range(retry + 1):
            try:
                # Без format=json: модель может вернуть текст ИЛИ JSON (как в F_prompt.md)
                raw = await self._chat(messages, format_json=False, max_tokens=400)
                logger.debug("Ответ Ollama (decide): %s", raw[:500])
                decision = self._parse_decision(raw)

                if decision.need_tool and not decision.tool_name:
                    raise ValueError("JSON содержит пустое имя инструмента")

                return decision
            except (ValueError, ValidationError) as exc:
                last_error = exc
                logger.warning("Попытка %d: не удалось разобрать ответ LLM: %s", attempt + 1, exc)
                if attempt < retry:
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Ответ некорректный. Если нужен инструмент — верни ТОЛЬКО JSON "
                                'в формате {"tool": "имя", "arguments": {...}} без markdown. '
                                "Если инструмент не нужен — ответь обычным текстом."
                            ),
                        }
                    )

        raise RuntimeError(f"Не удалось разобрать ответ LLM после повторов: {last_error}")

    async def format_final_answer(
        self,
        user_message: str,
        tool_name: str,
        tool_result: dict[str, Any],
    ) -> str:
        """Шаг 2: сформировать человекочитаемый ответ на основе результата MCP-инструмента."""
        prompt = FINAL_ANSWER_PROMPT.format(
            user_message=user_message,
            tool_name=tool_name,
            tool_result=json.dumps(tool_result, ensure_ascii=False, indent=2),
        )
        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": "Сформируй ответ."},
        ]
        return await self._chat(messages, format_json=False)

    async def health_check(self) -> bool:
        """Проверить доступность Ollama API."""
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            try:
                response = await client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                return True
            except httpx.RequestError:
                return False
