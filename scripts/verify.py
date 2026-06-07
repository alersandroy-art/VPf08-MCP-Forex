#!/usr/bin/env python3
"""Локальная самопроверка проекта forex-pairs-mcp (импорты, БД, API, безопасность)."""

from __future__ import annotations

import ast
import importlib.util
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).parent.parent
MCP_DIR = ROOT / "mcp_server"
BOT_DIR = ROOT / "telegram_bot"
DB_PATH = MCP_DIR / "currency_pairs.db"
SERVER_URL = "http://127.0.0.1:8000"

passed: list[str] = []
failed: list[str] = []
skipped: list[str] = []


def ok(msg: str) -> None:
    passed.append(msg)
    print(f"  [OK] {msg}")


def fail(msg: str) -> None:
    failed.append(msg)
    print(f"  [FAIL] {msg}")


def skip(msg: str) -> None:
    skipped.append(msg)
    print(f"  [SKIP] {msg}")


def check_imports() -> None:
    """Проверка импорта всех модулей проекта."""
    print("\n[1] Проверка импортов")
    sys.path.insert(0, str(MCP_DIR))
    sys.path.insert(0, str(BOT_DIR))
    for name, path in [
        ("mcp_server.db", MCP_DIR / "db.py"),
        ("mcp_server.tools", MCP_DIR / "tools.py"),
        ("telegram_bot.config", BOT_DIR / "config.py"),
        ("telegram_bot.llm_client", BOT_DIR / "llm_client.py"),
        ("telegram_bot.mcp_client", BOT_DIR / "mcp_client.py"),
    ]:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
            ok(f"Import {path.name}")
        except Exception as exc:
            fail(f"Import {path.name}: {exc}")

    bot_path = BOT_DIR / "bot.py"
    try:
        compile(bot_path.read_text(encoding="utf-8"), str(bot_path), "exec")
        ok("bot.py syntax valid")
    except SyntaxError as exc:
        fail(f"bot.py syntax: {exc}")


def check_no_eval() -> None:
    """Проверка, что калькулятор не использует builtin eval()."""
    print("\n[2] Безопасность: отсутствие eval() в calculate")
    tools_src = (MCP_DIR / "tools.py").read_text(encoding="utf-8")
    import re

    if re.search(r"(?<![\w.])eval\s*\(", tools_src):
        fail("tools.py contains builtin eval() call")
    else:
        ok("tools.py does not use builtin eval()")
    if "ast.parse" in tools_src and "ast.walk" in tools_src:
        ok("AST-based safe calculator present")
    else:
        fail("AST calculator not found")


def check_db_seed() -> None:
    """Проверка создания БД и заполнения 100 тестовыми парами."""
    print("\n[3] Заполнение базы данных")
    if DB_PATH.exists():
        DB_PATH.unlink()

    sys.path.insert(0, str(MCP_DIR))
    from db import SEED_PAIRS, init_db, count_pairs  # noqa: E402

    if len(SEED_PAIRS) == 100:
        ok(f"SEED_PAIRS has exactly {len(SEED_PAIRS)} entries")
    else:
        fail(f"SEED_PAIRS has {len(SEED_PAIRS)} entries, expected 100")

    init_db()
    if DB_PATH.exists():
        ok("currency_pairs.db created")
    else:
        fail("currency_pairs.db not created")
        return

    count = count_pairs()
    if count == 100:
        ok(f"Database contains {count} pairs")
    else:
        fail(f"Database contains {count} pairs, expected 100")

    conn = sqlite3.connect(DB_PATH)
    for cat in ("major", "minor", "exotic"):
        n = conn.execute(
            "SELECT COUNT(*) FROM currency_pairs WHERE category = ?", (cat,)
        ).fetchone()[0]
        if n > 0:
            ok(f"Category '{cat}': {n} pairs")
        else:
            fail(f"Category '{cat}': 0 pairs")
    conn.close()


def check_tools_direct() -> None:
    """Прямой вызов функций инструментов без HTTP."""
    print("\n[4] Логика инструментов")
    sys.path.insert(0, str(MCP_DIR))
    from tools import (  # noqa: E402
        calculate,
        find_currency_pair,
        find_pairs_by_category,
        list_currency_pairs,
    )

    result = calculate("25 * (7 + 3)")
    if result.get("result") == 250.0:
        ok("calculate('25 * (7 + 3)') = 250")
    else:
        fail(f"calculate wrong result: {result}")

    majors = list_currency_pairs(category="major")
    if majors["count"] >= 7:
        ok(f"list_currency_pairs(major): {majors['count']} pairs")
    else:
        fail(f"list_currency_pairs(major): only {majors['count']}")

    by_cat = find_pairs_by_category(category="мажорные")
    if by_cat["count"] == 7:
        ok("find_pairs_by_category('мажорные'): 7 pairs")
    else:
        fail(f"find_pairs_by_category: {by_cat['count']}")

    found = find_currency_pair("EUR/USD")
    if found["count"] >= 1 and found["pairs"][0]["symbol"] == "EUR/USD":
        ok("find_currency_pair('EUR/USD') works")
    else:
        fail("find_currency_pair('EUR/USD') failed")

    jpy = find_currency_pair("JPY")
    if jpy["count"] >= 1:
        ok(f"find_currency_pair('JPY'): {jpy['count']} pairs")
    else:
        fail("find_currency_pair('JPY') returned 0")

    eurusd = find_currency_pair("EURUSD")
    if eurusd["count"] >= 1:
        ok("find_currency_pair('EURUSD') normalization works")
    else:
        fail("find_currency_pair('EURUSD') normalization failed")


def check_http_api() -> None:
    """Проверка HTTP API (временно поднимает server.py)."""
    print("\n[5] HTTP API")
    proc = subprocess.Popen(
        [sys.executable, "server.py"],
        cwd=str(MCP_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    time.sleep(2)

    try:
        with httpx.Client(timeout=10) as client:
            r = client.get(f"{SERVER_URL}/health")
            if r.status_code == 200:
                ok(f"GET /health: {r.json()}")
            else:
                fail(f"GET /health: {r.status_code}")
                return

            r = client.get(f"{SERVER_URL}/tools")
            tools = r.json().get("tools", [])
            names = {t["name"] for t in tools}
            expected = {
                "list_currency_pairs",
                "find_pairs_by_category",
                "find_currency_pair",
                "add_currency_pair",
                "calculate",
            }
            if expected.issubset(names):
                ok(f"GET /tools: {len(tools)} tools with JSON Schema")
            else:
                fail(f"GET /tools missing: {expected - names}")

            r = client.post(f"{SERVER_URL}/tools/calculate", json={"expression": "2 + 2"})
            if r.json().get("result") == 4.0:
                ok("POST /tools/calculate")
            else:
                fail("POST /tools/calculate")

            r = client.post(
                f"{SERVER_URL}/tools/find_currency_pair", json={"symbol": "GBP"}
            )
            if r.json().get("count", 0) > 0:
                ok("POST /tools/find_currency_pair (GBP)")
            else:
                fail("POST /tools/find_currency_pair (GBP)")

            r = client.post(
                f"{SERVER_URL}/tools/list_currency_pairs", json={"category": "exotic"}
            )
            if r.json().get("count", 0) > 0:
                ok("POST /tools/list_currency_pairs (exotic)")
            else:
                fail("POST /tools/list_currency_pairs (exotic)")

            r = client.post(
                f"{SERVER_URL}/tools/find_pairs_by_category", json={"category": "major"}
            )
            if r.json().get("count", 0) == 7:
                ok("POST /tools/find_pairs_by_category (major)")
            else:
                fail(f"POST /tools/find_pairs_by_category: {r.json().get('count')}")

            r = client.post(
                f"{SERVER_URL}/call/add_currency_pair",
                json={
                    "arguments": {
                        "symbol": "TEST/XXX",
                        "base_currency": "TEST",
                        "quote_currency": "XXX",
                        "category": "exotic",
                        "description": "Test pair for verification",
                    }
                },
            )
            if r.status_code == 200 and r.json().get("success"):
                ok("POST /call/add_currency_pair")
            else:
                fail(f"POST /call/add_currency_pair: {r.status_code} {r.text}")

    except httpx.ConnectError:
        fail("Cannot connect to MCP server on port 8000")
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def check_llm_json_parsing() -> None:
    """Проверка парсинга ответов LLM по формату F_prompt.md."""
    print("\n[6] Парсинг ответов LLM (F_prompt.md)")
    sys.path.insert(0, str(BOT_DIR))
    from llm_client import OllamaClient, load_system_prompt  # noqa: E402

    prompt = load_system_prompt()
    if "find_pairs_by_category" in prompt:
        ok("F_prompt.md загружается и содержит find_pairs_by_category")
    else:
        fail("F_prompt.md не содержит find_pairs_by_category")

    # Формат F_prompt.md: {"tool": "...", "arguments": {...}}
    d1 = OllamaClient._parse_decision(
        '{"tool": "find_currency_pair", "arguments": {"symbol": "EUR/USD"}}'
    )
    if d1.need_tool and d1.tool_name == "find_currency_pair":
        ok("F_prompt JSON: find_currency_pair")
    else:
        fail("F_prompt JSON parse failed")

    d2 = OllamaClient._parse_decision(
        '{"tool": "find_pairs_by_category", "arguments": {"category": "major"}}'
    )
    if d2.need_tool and d2.tool_name == "find_pairs_by_category":
        ok("F_prompt JSON: find_pairs_by_category")
    else:
        fail("find_pairs_by_category parse failed")

    # Обычный текст без JSON (торговый сигнал → отказ)
    d3 = OllamaClient._parse_decision(
        "Я не даю торговых рекомендаций, но могу показать список пар."
    )
    if not d3.need_tool and d3.final_answer:
        ok("Текстовый ответ без инструмента")
    else:
        fail("Plain text parse failed")

    # Legacy-формат (обратная совместимость)
    d4 = OllamaClient._parse_decision(
        '{"need_tool": false, "tool_name": null, "arguments": {}, "final_answer": "Привет!"}'
    )
    if not d4.need_tool and d4.final_answer == "Привет!":
        ok("Legacy JSON format")
    else:
        fail("Legacy format failed")


def check_ollama() -> None:
    """Проверка доступности Ollama (опционально)."""
    print("\n[7] Подключение к Ollama (опционально)")
    try:
        with httpx.Client(timeout=5) as client:
            r = client.get("http://localhost:11434/api/tags")
            if r.status_code == 200:
                models = [m["name"] for m in r.json().get("models", [])]
                if any("qwen3" in m for m in models):
                    ok(f"Ollama running, models: {models[:3]}")
                else:
                    skip("Ollama running but qwen3:14b not found — run: ollama pull qwen3:14b")
            else:
                skip("Ollama not responding")
    except httpx.ConnectError:
        skip("Ollama not running — user must start it manually")


def main() -> int:
    """Запустить все проверки и вывести итог."""
    print("=" * 60)
    print("Forex Pairs MCP — Самопроверка")
    print("=" * 60)

    check_imports()
    check_no_eval()
    check_db_seed()
    check_tools_direct()
    check_http_api()
    check_llm_json_parsing()
    check_ollama()

    print("\n" + "=" * 60)
    print(f"PASSED: {len(passed)}  FAILED: {len(failed)}  SKIPPED: {len(skipped)}")
    print("=" * 60)

    if failed:
        print("\nFailed checks:")
        for f in failed:
            print(f"  - {f}")
        return 1

    print("\nAll automated checks passed!")
    print("\nManual steps required:")
    print("  1. Set TELEGRAM_API_TOKEN in .env")
    print("  2. ollama pull qwen3:14b")
    print("  3. python mcp_server/server.py")
    print("  4. python telegram_bot/bot.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
