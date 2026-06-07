"""HTTP-клиент для обращения к MCP-серверу forex-pairs-mcp."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class MCPClient:
    """Асинхронный клиент MCP-сервера по HTTP."""

    def __init__(self, base_url: str, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def list_tools(self) -> list[dict[str, Any]]:
        """Получить список доступных MCP-инструментов (GET /tools)."""
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            response = await client.get(f"{self.base_url}/tools")
            response.raise_for_status()
            data = response.json()
            return data.get("tools", [])

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Вызвать MCP-инструмент через универсальный эндпоинт POST /call/{tool_name}."""
        endpoint = f"{self.base_url}/call/{tool_name}"
        logger.info("MCP запрос: %s, аргументы: %s", tool_name, arguments)
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            try:
                response = await client.post(endpoint, json={"arguments": arguments})
                response.raise_for_status()
                data = response.json()
                logger.info("MCP ответ %s: count=%s", tool_name, data.get("count", "—"))
                return data
            except httpx.HTTPStatusError as exc:
                detail = exc.response.text
                logger.error("Ошибка MCP-инструмента %s: %s", tool_name, detail)
                raise RuntimeError(f"Ошибка MCP ({exc.response.status_code}): {detail}") from exc
            except httpx.RequestError as exc:
                logger.error("Ошибка подключения к MCP: %s", exc)
                raise RuntimeError(
                    f"Не удалось подключиться к MCP-серверу {self.base_url}. Он запущен?"
                ) from exc

    async def health_check(self) -> dict[str, Any]:
        """Проверить доступность MCP-сервера (GET /health)."""
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            response = await client.get(f"{self.base_url}/health")
            response.raise_for_status()
            return response.json()
