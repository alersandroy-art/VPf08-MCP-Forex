"""Слой работы с SQLite: хранение и поиск валютных пар."""

from __future__ import annotations

import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Путь к файлу базы данных (создаётся автоматически при первом запуске)
DB_PATH = Path(__file__).parent / "currency_pairs.db"

# Тестовые данные: 100 пар в порядке major → minor → exotic
# Формат кортежа: (symbol, base_currency, quote_currency, category, description)
SEED_PAIRS: list[tuple[str, str, str, str, str]] = [
    # Основные (major) пары — 7 штук
    ("EUR/USD", "EUR", "USD", "major", "Евро к доллару США, одна из самых ликвидных валютных пар"),
    ("GBP/USD", "GBP", "USD", "major", "Британский фунт к доллару США, известна как cable"),
    ("USD/JPY", "USD", "JPY", "major", "Доллар США к японской иене, ключевая азиатская пара"),
    ("USD/CHF", "USD", "CHF", "major", "Доллар США к швейцарскому франку, safe-haven пара"),
    ("AUD/USD", "AUD", "USD", "major", "Австралийский доллар к USD, commodity currency"),
    ("USD/CAD", "USD", "CAD", "major", "Доллар США к канадскому доллару, нефтяная корреляция"),
    ("NZD/USD", "NZD", "USD", "major", "Новозеландский доллар к USD, kiwi"),
    # Кросс-пары (minor) — без USD
    ("EUR/GBP", "EUR", "GBP", "minor", "Евро к британскому фунту"),
    ("EUR/JPY", "EUR", "JPY", "minor", "Евро к японской иене"),
    ("EUR/CHF", "EUR", "CHF", "minor", "Евро к швейцарскому франку"),
    ("EUR/AUD", "EUR", "AUD", "minor", "Евро к австралийскому доллару"),
    ("EUR/CAD", "EUR", "CAD", "minor", "Евро к канадскому доллару"),
    ("EUR/NZD", "EUR", "NZD", "minor", "Евро к новозеландскому доллару"),
    ("GBP/JPY", "GBP", "JPY", "minor", "Британский фунт к японской иене"),
    ("GBP/CHF", "GBP", "CHF", "minor", "Британский фунт к швейцарскому франку"),
    ("GBP/AUD", "GBP", "AUD", "minor", "Британский фунт к австралийскому доллару"),
    ("GBP/CAD", "GBP", "CAD", "minor", "Британский фунт к канадскому доллару"),
    ("GBP/NZD", "GBP", "NZD", "minor", "Британский фунт к новозеландскому доллару"),
    ("AUD/JPY", "AUD", "JPY", "minor", "Австралийский доллар к японской иене"),
    ("AUD/CHF", "AUD", "CHF", "minor", "Австралийский доллар к швейцарскому франку"),
    ("AUD/CAD", "AUD", "CAD", "minor", "Австралийский доллар к канадскому доллару"),
    ("AUD/NZD", "AUD", "NZD", "minor", "Австралийский и новозеландский доллары"),
    ("CAD/JPY", "CAD", "JPY", "minor", "Канадский доллар к японской иене"),
    ("CAD/CHF", "CAD", "CHF", "minor", "Канадский доллар к швейцарскому франку"),
    ("CHF/JPY", "CHF", "JPY", "minor", "Швейцарский франк к японской иене"),
    ("NZD/JPY", "NZD", "JPY", "minor", "Новозеландский доллар к японской иене"),
    ("NZD/CHF", "NZD", "CHF", "minor", "Новозеландский доллар к швейцарскому франку"),
    ("NZD/CAD", "NZD", "CAD", "minor", "Новозеландский доллар к канадскому доллару"),
    # Экзотические (exotic) пары — развивающиеся рынки и региональные валюты
    ("USD/TRY", "USD", "TRY", "exotic", "Доллар США к турецкой лире"),
    ("EUR/TRY", "EUR", "TRY", "exotic", "Евро к турецкой лире"),
    ("USD/ZAR", "USD", "ZAR", "exotic", "Доллар США к южноафриканскому ранду"),
    ("USD/MXN", "USD", "MXN", "exotic", "Доллар США к мексиканскому песо"),
    ("USD/BRL", "USD", "BRL", "exotic", "Доллар США к бразильскому реалу"),
    ("USD/INR", "USD", "INR", "exotic", "Доллар США к индийской рупии"),
    ("USD/CNH", "USD", "CNH", "exotic", "Доллар США к офшорному китайскому юаню"),
    ("USD/CNY", "USD", "CNY", "exotic", "Доллар США к китайскому юаню"),
    ("USD/HKD", "USD", "HKD", "exotic", "Доллар США к гонконгскому доллару"),
    ("USD/SGD", "USD", "SGD", "exotic", "Доллар США к сингапурскому доллару"),
    ("USD/THB", "USD", "THB", "exotic", "Доллар США к тайскому бату"),
    ("USD/PLN", "USD", "PLN", "exotic", "Доллар США к польскому злотому"),
    ("USD/SEK", "USD", "SEK", "exotic", "Доллар США к шведской кроне"),
    ("USD/NOK", "USD", "NOK", "exotic", "Доллар США к норвежской кроне"),
    ("USD/DKK", "USD", "DKK", "exotic", "Доллар США к датской кроне"),
    ("USD/RUB", "USD", "RUB", "exotic", "Доллар США к российскому рублю"),
    ("EUR/PLN", "EUR", "PLN", "exotic", "Евро к польскому злотому"),
    ("EUR/SEK", "EUR", "SEK", "exotic", "Евро к шведской кроне"),
    ("EUR/NOK", "EUR", "NOK", "exotic", "Евро к норвежской кроне"),
    ("EUR/HUF", "EUR", "HUF", "exotic", "Евро к венгерскому форинту"),
    ("EUR/CZK", "EUR", "CZK", "exotic", "Евро к чешской кроне"),
    ("EUR/RON", "EUR", "RON", "exotic", "Евро к румынскому лею"),
    ("GBP/TRY", "GBP", "TRY", "exotic", "Британский фунт к турецкой лире"),
    ("GBP/ZAR", "GBP", "ZAR", "exotic", "Британский фунт к южноафриканскому ранду"),
    ("AUD/SGD", "AUD", "SGD", "exotic", "Австралийский доллар к сингапурскому доллару"),
    ("NZD/SGD", "NZD", "SGD", "exotic", "Новозеландский доллар к сингапурскому доллару"),
    ("USD/ILS", "USD", "ILS", "exotic", "Доллар США к израильскому шекелю"),
    ("USD/KRW", "USD", "KRW", "exotic", "Доллар США к южнокорейской воне"),
    ("USD/TWD", "USD", "TWD", "exotic", "Доллар США к тайваньскому доллару"),
    ("USD/PHP", "USD", "PHP", "exotic", "Доллар США к филиппинскому песо"),
    ("USD/IDR", "USD", "IDR", "exotic", "Доллар США к индонезийской рупии"),
    ("USD/MYR", "USD", "MYR", "exotic", "Доллар США к малайзийскому ринггиту"),
    ("USD/CLP", "USD", "CLP", "exotic", "Доллар США к чилийскому песо"),
    ("USD/COP", "USD", "COP", "exotic", "Доллар США к колумбийскому песо"),
    ("USD/PEN", "USD", "PEN", "exotic", "Доллар США к перуанскому солю"),
    ("USD/ARS", "USD", "ARS", "exotic", "Доллар США к аргентинскому песо"),
    ("USD/EGP", "USD", "EGP", "exotic", "Доллар США к египетскому фунту"),
    ("USD/SAR", "USD", "SAR", "exotic", "Доллар США к саудовскому риялу"),
    ("USD/AED", "USD", "AED", "exotic", "Доллар США к дирхаму ОАЭ"),
    ("USD/QAR", "USD", "QAR", "exotic", "Доллар США к катарскому риалу"),
    ("USD/KWD", "USD", "KWD", "exotic", "Доллар США к кувейтскому динару"),
    ("USD/BHD", "USD", "BHD", "exotic", "Доллар США к бахрейнскому динару"),
    ("USD/OMR", "USD", "OMR", "exotic", "Доллар США к оманскому риалу"),
    ("USD/JOD", "USD", "JOD", "exotic", "Доллар США к иорданскому динару"),
    ("USD/NGN", "USD", "NGN", "exotic", "Доллар США к нигерийской найре"),
    ("USD/KES", "USD", "KES", "exotic", "Доллар США к кенийскому шиллингу"),
    ("USD/GHS", "USD", "GHS", "exotic", "Доллар США к ганскому седи"),
    ("USD/VND", "USD", "VND", "exotic", "Доллар США к вьетнамскому донгу"),
    ("USD/PKR", "USD", "PKR", "exotic", "Доллар США к пакистанской рупии"),
    ("USD/BDT", "USD", "BDT", "exotic", "Доллар США к бангладешской таке"),
    ("USD/LKR", "USD", "LKR", "exotic", "Доллар США к шри-ланкийской рупии"),
    ("EUR/ZAR", "EUR", "ZAR", "exotic", "Евро к южноафриканскому ранду"),
    ("EUR/MXN", "EUR", "MXN", "exotic", "Евро к мексиканскому песо"),
    ("EUR/SGD", "EUR", "SGD", "exotic", "Евро к сингапурскому доллару"),
    ("EUR/HKD", "EUR", "HKD", "exotic", "Евро к гонконгскому доллару"),
    ("EUR/INR", "EUR", "INR", "exotic", "Евро к индийской рупии"),
    ("EUR/RUB", "EUR", "RUB", "exotic", "Евро к российскому рублю"),
    ("GBP/INR", "GBP", "INR", "exotic", "Британский фунт к индийской рупии"),
    ("GBP/SGD", "GBP", "SGD", "exotic", "Британский фунт к сингапурскому доллару"),
    ("GBP/PLN", "GBP", "PLN", "exotic", "Британский фунт к польскому злотому"),
    ("AUD/THB", "AUD", "THB", "exotic", "Австралийский доллар к тайскому бату"),
    ("AUD/HKD", "AUD", "HKD", "exotic", "Австралийский доллар к гонконгскому доллару"),
    ("CAD/SGD", "CAD", "SGD", "exotic", "Канадский доллар к сингапурскому доллару"),
    ("CHF/PLN", "CHF", "PLN", "exotic", "Швейцарский франк к польскому злотому"),
    ("CHF/SEK", "CHF", "SEK", "exotic", "Швейцарский франк к шведской кроне"),
    ("NZD/THB", "NZD", "THB", "exotic", "Новозеландский доллар к тайскому бату"),
    ("USD/UAH", "USD", "UAH", "exotic", "Доллар США к украинской гривне"),
    ("EUR/UAH", "EUR", "UAH", "exotic", "Евро к украинской гривне"),
    ("USD/ISK", "USD", "ISK", "exotic", "Доллар США к исландской кроне"),
    ("USD/RON", "USD", "RON", "exotic", "Доллар США к румынскому лею"),
    ("USD/HUF", "USD", "HUF", "exotic", "Доллар США к венгерскому форинту"),
    ("USD/CZK", "USD", "CZK", "exotic", "Доллар США к чешской кроне"),
]


def get_connection() -> sqlite3.Connection:
    """Открыть соединение с SQLite; строки доступны как dict-подобные объекты."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Добавить колонки классификации востребованности в существующую БД."""
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(currency_pairs)").fetchall()
    }
    if "popularity_rank" not in columns:
        conn.execute("ALTER TABLE currency_pairs ADD COLUMN popularity_rank INTEGER")
        logger.info("Добавлена колонка popularity_rank")
    if "popularity_tier" not in columns:
        conn.execute("ALTER TABLE currency_pairs ADD COLUMN popularity_tier TEXT")
        logger.info("Добавлена колонка popularity_tier")


def _sync_popularity(conn: sqlite3.Connection) -> None:
    """Заполнить/обновить ранг и уровень востребованности для всех пар."""
    from popularity import compute_popularity

    rows = conn.execute(
        "SELECT id, symbol, category, popularity_rank, popularity_tier FROM currency_pairs"
    ).fetchall()
    updated = 0
    for row in rows:
        rank, tier = compute_popularity(row["symbol"], row["category"])
        if row["popularity_rank"] != rank or row["popularity_tier"] != tier:
            conn.execute(
                """
                UPDATE currency_pairs
                SET popularity_rank = ?, popularity_tier = ?
                WHERE id = ?
                """,
                (rank, tier, row["id"]),
            )
            updated += 1
    if updated:
        conn.commit()
        logger.info("Классификация востребованности обновлена для %d пар", updated)


def init_db() -> None:
    """Создать таблицу и заполнить тестовыми данными при первом запуске."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS currency_pairs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT UNIQUE NOT NULL,
                base_currency TEXT NOT NULL,
                quote_currency TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                popularity_rank INTEGER,
                popularity_tier TEXT
            )
            """
        )
        conn.commit()
        _migrate_schema(conn)
        conn.commit()

        # Заполняем только если таблица пустая
        count = conn.execute("SELECT COUNT(*) FROM currency_pairs").fetchone()[0]
        if count == 0:
            from popularity import compute_popularity

            logger.info("Seeding database with %d currency pairs", len(SEED_PAIRS))
            for symbol, base, quote, category, description in SEED_PAIRS:
                rank, tier = compute_popularity(symbol, category)
                conn.execute(
                    """
                    INSERT INTO currency_pairs
                        (symbol, base_currency, quote_currency, category, description,
                         popularity_rank, popularity_tier)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (symbol, base, quote, category, description, rank, tier),
                )
            conn.commit()
            logger.info("Database seeded successfully")
        else:
            logger.info("Database already contains %d pairs", count)
            _sync_popularity(conn)


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Преобразовать строку SQLite в словарь для JSON-ответа."""
    from popularity import tier_label_ru

    data: dict[str, Any] = {
        "id": row["id"],
        "symbol": row["symbol"],
        "base_currency": row["base_currency"],
        "quote_currency": row["quote_currency"],
        "category": row["category"],
        "description": row["description"],
    }
    if "popularity_rank" in row.keys() and row["popularity_rank"] is not None:
        tier = row["popularity_tier"]
        data["popularity_rank"] = row["popularity_rank"]
        data["popularity_tier"] = tier
        data["popularity_tier_label"] = tier_label_ru(tier) if tier else None
    return data


def list_pairs(category: str | None = None, limit: int | None = None) -> list[dict[str, Any]]:
    """Вернуть список пар; опционально отфильтровать по категории. Сортировка по symbol."""
    with get_connection() as conn:
        if category:
            query = (
                "SELECT * FROM currency_pairs WHERE LOWER(category) = LOWER(?) "
                "ORDER BY symbol"
            )
            params: tuple[Any, ...] = (category,)
        else:
            query = "SELECT * FROM currency_pairs ORDER BY symbol"
            params = ()
        if limit is not None:
            query += " LIMIT ?"
            params = (*params, limit)
        rows = conn.execute(query, params).fetchall()
        return [row_to_dict(r) for r in rows]


def list_top_pairs(limit: int = 10) -> list[dict[str, Any]]:
    """Топ N пар по справочному рангу востребованности (popularity_rank ASC)."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM currency_pairs
            WHERE popularity_rank IS NOT NULL
            ORDER BY popularity_rank ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [row_to_dict(r) for r in rows]


def list_pairs_by_popularity(
    limit: int | None = None,
    tier: str | None = None,
) -> list[dict[str, Any]]:
    """Список пар по уровню востребованности и/или топ-N."""
    from popularity import normalize_tier

    if limit is not None and (limit < 1 or limit > 100):
        raise ValueError("limit must be between 1 and 100")

    with get_connection() as conn:
        query = "SELECT * FROM currency_pairs WHERE popularity_rank IS NOT NULL"
        params: list[Any] = []
        if tier:
            query += " AND popularity_tier = ?"
            params.append(normalize_tier(tier))
        query += " ORDER BY popularity_rank ASC"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        rows = conn.execute(query, params).fetchall()
        return [row_to_dict(r) for r in rows]


def find_pair_by_id(pair_id: int) -> dict[str, Any] | None:
    """Найти одну пару по числовому id в базе."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM currency_pairs WHERE id = ?",
            (pair_id,),
        ).fetchone()
        return row_to_dict(row) if row else None


def find_pairs(query: str) -> list[dict[str, Any]]:
    """Найти пары по id, символу, базовой или котируемой валюте (EURUSD → EUR/USD)."""
    q = query.strip()
    # Поиск по id: «5», «id 5», «ID: 12»
    id_match = re.fullmatch(r"(?:id\s*[:#]?\s*)?(\d+)", q, flags=re.IGNORECASE)
    if id_match:
        pair = find_pair_by_id(int(id_match.group(1)))
        return [pair] if pair else []

    normalized = normalize_symbol(query)
    upper = query.upper().strip()
    compact = upper.replace("/", "").replace("-", "").replace(" ", "")  # EURUSD без слэша

    with get_connection() as conn:
        # Ищем по полному символу, нормализованному, базовой и котируемой валюте
        rows = conn.execute(
            """
            SELECT * FROM currency_pairs
            WHERE UPPER(symbol) = ?
               OR UPPER(symbol) = ?
               OR UPPER(base_currency) = ?
               OR UPPER(quote_currency) = ?
               OR REPLACE(UPPER(symbol), '/', '') = ?
            ORDER BY symbol
            """,
            (upper, normalized, upper, upper, compact),
        ).fetchall()
        return [row_to_dict(r) for r in rows]


def add_pair(
    symbol: str,
    base_currency: str,
    quote_currency: str,
    category: str,
    description: str,
) -> dict[str, Any]:
    """Добавить новую валютную пару. Выбрасывает ValueError при дубликате или неверной категории."""
    symbol = normalize_symbol(symbol)
    base_currency = base_currency.upper().strip()
    quote_currency = quote_currency.upper().strip()
    category = category.lower().strip()

    if category not in ("major", "minor", "exotic"):
        raise ValueError("category must be one of: major, minor, exotic")

    from popularity import compute_popularity

    rank, pop_tier = compute_popularity(symbol, category)

    with get_connection() as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO currency_pairs
                    (symbol, base_currency, quote_currency, category, description,
                     popularity_rank, popularity_tier)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    symbol,
                    base_currency,
                    quote_currency,
                    category,
                    description,
                    rank,
                    pop_tier,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM currency_pairs WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            return row_to_dict(row)
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Pair {symbol} already exists") from exc


def normalize_symbol(symbol: str) -> str:
    """Привести символ к единому виду: EURUSD, EUR-USD, eur/usd → EUR/USD."""
    s = symbol.upper().strip().replace("-", "/").replace(" ", "")
    if "/" in s:
        parts = s.split("/")
        if len(parts) == 2 and parts[0] and parts[1]:
            return f"{parts[0]}/{parts[1]}"
        return s
    if len(s) == 6:
        return f"{s[:3]}/{s[3:]}"
    return s


def count_pairs() -> int:
    """Общее количество пар в базе (для /health)."""
    with get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM currency_pairs").fetchone()[0]
