"""Единая настройка логирования для MCP-сервера и Telegram-бота."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Формат записей в лог
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Корень проекта
PROJECT_ROOT = Path(__file__).parent

# Загрузить .env для LOG_LEVEL / LOG_DIR (если python-dotenv установлен)
try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

_configured = False


def setup_logging(service_name: str) -> logging.Logger:
    """
    Настроить логирование для сервиса.

    - Консоль (stdout)
    - Файл logs/<service_name>.log с ротацией (5 МБ × 5 файлов)

    Переменные окружения:
        LOG_LEVEL  — DEBUG | INFO | WARNING | ERROR (по умолчанию INFO)
        LOG_DIR    — каталог логов (по умолчанию logs)
        LOG_TO_FILE — true/false, писать ли в файл (по умолчанию true)
    """
    global _configured

    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    log_dir = Path(os.getenv("LOG_DIR", str(PROJECT_ROOT / "logs")))
    log_to_file = os.getenv("LOG_TO_FILE", "true").lower() in ("1", "true", "yes")

    if not _configured:
        root = logging.getLogger()
        root.setLevel(level)
        formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

        # Вывод в консоль
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(formatter)
        root.addHandler(console)

        # Вывод в файл с ротацией
        if log_to_file:
            log_dir.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_dir / f"{service_name}.log",
                maxBytes=5 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)

        # Снизить шум от HTTP-библиотек
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        logging.getLogger("aiogram").setLevel(logging.INFO)
        logging.getLogger("uvicorn.access").setLevel(logging.INFO)

        _configured = True

    logger = logging.getLogger(service_name)
    logger.info(
        "Логирование запущено: сервис=%s, уровень=%s, файл=%s, каталог=%s",
        service_name,
        level_name,
        log_to_file,
        log_dir,
    )
    return logger
