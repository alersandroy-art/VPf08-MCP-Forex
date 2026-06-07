"""Конфигурация Telegram-бота: загрузка настроек из .env."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

# Файл .env лежит в корне проекта (на уровень выше telegram_bot/)
_ENV_PATH = Path(__file__).parent.parent / ".env"
load_dotenv(_ENV_PATH)


class Settings(BaseModel):
    """Настройки приложения с валидацией через Pydantic."""

    telegram_api_token: str = Field(alias="TELEGRAM_API_TOKEN")
    telegram_proxy: str | None = Field(default=None, alias="TELEGRAM_PROXY")
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")
    ollama_model: str = Field(default="qwen3:14b", alias="OLLAMA_MODEL")
    mcp_server_url: str = Field(default="http://localhost:8000", alias="MCP_SERVER_URL")
    http_timeout: float = Field(default=60.0, alias="HTTP_TIMEOUT")
    ollama_timeout: float = Field(default=180.0, alias="OLLAMA_TIMEOUT")

    @field_validator("ollama_base_url", "mcp_server_url")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        """Убрать завершающий слэш из URL."""
        return v.rstrip("/")

    @classmethod
    def from_env(cls) -> "Settings":
        """Собрать настройки из переменных окружения."""
        proxy = os.getenv("TELEGRAM_PROXY", "").strip() or None
        return cls(
            TELEGRAM_API_TOKEN=os.getenv("TELEGRAM_API_TOKEN", ""),
            TELEGRAM_PROXY=proxy,
            OLLAMA_BASE_URL=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            OLLAMA_MODEL=os.getenv("OLLAMA_MODEL", "qwen3:14b"),
            MCP_SERVER_URL=os.getenv("MCP_SERVER_URL", "http://localhost:8000"),
            HTTP_TIMEOUT=float(os.getenv("HTTP_TIMEOUT", "60")),
            OLLAMA_TIMEOUT=float(os.getenv("OLLAMA_TIMEOUT", "180")),
        )


def get_settings() -> Settings:
    """Получить настройки; выбросить ошибку, если токен Telegram не задан."""
    settings = Settings.from_env()
    if not settings.telegram_api_token:
        raise ValueError(
            "TELEGRAM_API_TOKEN не задан. Скопируйте .env.example в .env и укажите токен."
        )
    return settings
