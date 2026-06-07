"""Проверка валидности токена Telegram-бота через API getMe."""

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent / "telegram_bot"))
from config import Settings

# Загрузить настройки из .env
s = Settings.from_env()

# Запрос к Telegram API: информация о боте
r = httpx.get(f"https://api.telegram.org/bot{s.telegram_api_token}/getMe", timeout=15)
data = r.json()
if data.get("ok"):
    u = data["result"]
    print(f"Токен OK: @{u['username']} ({u['first_name']})")
else:
    print(f"Токен недействителен: {data}")
    sys.exit(1)
