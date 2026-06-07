#!/usr/bin/env python3
"""Живая проверка: MCP-сервер, Ollama и конфигурация бота (без пересоздания БД)."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).parent.parent
MCP = "http://127.0.0.1:8000"

passed: list[str] = []
failed: list[str] = []


def ok(msg: str) -> None:
    passed.append(msg)
    print(f"[OK] {msg}")


def fail(msg: str) -> None:
    failed.append(msg)
    print(f"[FAIL] {msg}")


def check_mcp() -> None:
    """Проверить работающий MCP-сервер через HTTP."""
    print("=== MCP-сервер (живой) ===")
    try:
        with httpx.Client(timeout=10) as client:
            health = client.get(f"{MCP}/health").json()
            ok(f"Health: {health}")

            tools = client.get(f"{MCP}/tools").json()["tools"]
            names = ", ".join(t["name"] for t in tools)
            ok(f"Tools ({len(tools)}): {names}")

            calc = client.post(
                f"{MCP}/tools/calculate", json={"expression": "25*(7+3)"}
            ).json()
            if calc.get("result") == 250.0:
                ok("Calculate: 25*(7+3) = 250")
            else:
                fail(f"Calculate wrong: {calc}")

            eur = client.post(
                f"{MCP}/tools/find_currency_pair", json={"symbol": "EUR/USD"}
            ).json()
            if eur["count"] >= 1:
                ok(f"Find EUR/USD: {eur['count']} pair(s)")
            else:
                fail("EUR/USD not found")

            jpy = client.post(
                f"{MCP}/tools/find_currency_pair", json={"symbol": "JPY"}
            ).json()
            if jpy["count"] >= 1:
                ok(f"Find JPY: {jpy['count']} pairs")
            else:
                fail("JPY not found")

            major = client.post(
                f"{MCP}/tools/list_currency_pairs", json={"category": "major"}
            ).json()
            if major["count"] == 7:
                ok(f"Major pairs: {major['count']}")
            else:
                fail(f"Major count: {major['count']} (expected 7)")

            exotic = client.post(
                f"{MCP}/tools/list_currency_pairs", json={"category": "exotic"}
            ).json()
            if exotic["count"] > 0:
                ok(f"Exotic pairs: {exotic['count']}")
            else:
                fail("No exotic pairs")
    except Exception as exc:
        fail(f"MCP server: {exc}")


def check_ollama() -> None:
    """Проверить доступность Ollama и наличие модели qwen3:14b."""
    print("\n=== Ollama ===")
    try:
        with httpx.Client(timeout=5) as client:
            tags = client.get("http://localhost:11434/api/tags").json()
            models = [m["name"] for m in tags.get("models", [])]
            if models:
                ok(f"Running, models: {', '.join(models[:4])}")
            else:
                fail("No models installed")
            if any("qwen3:14b" in m for m in models):
                ok("qwen3:14b available")
            else:
                fail("qwen3:14b not found — run: ollama pull qwen3:14b")
    except Exception as exc:
        fail(f"Ollama: {exc}")


def check_bot_config() -> None:
    """Проверить конфигурацию бота и парсинг JSON."""
    print("\n=== Конфигурация бота ===")
    sys.path.insert(0, str(ROOT / "telegram_bot"))
    from config import Settings
    from llm_client import OllamaClient, load_system_prompt

    settings = Settings.from_env()
    if settings.telegram_api_token:
        ok(f"TELEGRAM_API_TOKEN set ({len(settings.telegram_api_token)} chars)")
    else:
        fail("TELEGRAM_API_TOKEN missing")

    ok(f"OLLAMA_MODEL={settings.ollama_model}")
    ok(f"MCP_SERVER_URL={settings.mcp_server_url}")

    if load_system_prompt():
        ok("F_prompt.md загружается")

    decision = OllamaClient._parse_decision(
        '{"tool": "list_currency_pairs", "arguments": {}}'
    )
    if decision.need_tool and decision.tool_name == "list_currency_pairs":
        ok("Парсинг F_prompt JSON работает")
    else:
        fail("Парсинг F_prompt JSON не работает")


def main() -> int:
    print("Forex MCP — Live Check\n")
    check_mcp()
    check_ollama()
    check_bot_config()

    print(f"\n=== SUMMARY: {len(passed)} passed, {len(failed)} failed ===")
    if failed:
        for item in failed:
            print(f"  - {item}")
        return 1
    print("ALL CHECKS PASSED — ready to run bot: python telegram_bot/bot.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
