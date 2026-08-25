"""Local SQLite storage: cert cache, scan history, and API quota tracking.

The cert cache exists to protect the PSA free-tier quota (~100 calls/day). A
cert record is immutable once graded, so cached rows never expire.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).parent / "data" / "scans.db"

SCAN_COLUMNS = [
    "cert_number",
    "subject",
    "year",
    "brand",
    "variety",
    "card_number",
    "category",
    "grade",
    "attributes",
    "image_url",
    "query",
    "scanned_at",
]


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    """Create tables if absent. Safe to call on every run."""
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS cert_cache (
                cert_number TEXT PRIMARY KEY,
                payload     TEXT NOT NULL,
                fetched_at  TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS scans (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                cert_number TEXT NOT NULL,
                subject     TEXT,
                year        TEXT,
                brand       TEXT,
                variety     TEXT,
                card_number TEXT,
                category    TEXT,
                grade       TEXT,
                attributes  TEXT,
                image_url   TEXT,
                query       TEXT,
                scanned_at  TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS api_usage (
                day   TEXT PRIMARY KEY,
                calls INTEGER NOT NULL DEFAULT 0
            )
            """
        )


def get_cached_cert(cert_number: str) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT payload FROM cert_cache WHERE cert_number = ?", (cert_number,)
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def cache_cert(cert_number: str, data: dict[str, Any]) -> None:
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO cert_cache (cert_number, payload, fetched_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cert_number) DO UPDATE SET
                payload = excluded.payload,
                fetched_at = excluded.fetched_at
            """,
            (cert_number, json.dumps(data), datetime.now(timezone.utc).isoformat()),
        )


def cached_cert_count() -> int:
    with _connect() as connection:
        return connection.execute("SELECT COUNT(*) FROM cert_cache").fetchone()[0]


def clear_cert_cache() -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM cert_cache")


def record_scan(cert: dict[str, Any], query: str) -> None:
    values = {column: cert.get(column, "") for column in SCAN_COLUMNS}
    values["query"] = query
    values["scanned_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    placeholders = ", ".join("?" for _ in SCAN_COLUMNS)
    columns = ", ".join(SCAN_COLUMNS)
    with _connect() as connection:
        connection.execute(
            f"INSERT INTO scans ({columns}) VALUES ({placeholders})",
            [values[column] for column in SCAN_COLUMNS],
        )


def list_scans(limit: int = 500) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT * FROM scans ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


def delete_scan(scan_id: int) -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM scans WHERE id = ?", (scan_id,))


def clear_scans() -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM scans")


def scans_to_csv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=SCAN_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def _today() -> str:
    return date.today().isoformat()


def usage_today() -> int:
    with _connect() as connection:
        row = connection.execute(
            "SELECT calls FROM api_usage WHERE day = ?", (_today(),)
        ).fetchone()
    return row["calls"] if row else 0


def increment_usage() -> int:
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO api_usage (day, calls) VALUES (?, 1)
            ON CONFLICT(day) DO UPDATE SET calls = calls + 1
            """,
            (_today(),),
        )
        row = connection.execute(
            "SELECT calls FROM api_usage WHERE day = ?", (_today(),)
        ).fetchone()
    return row["calls"]


# --- Persisted settings -----------------------------------------------------
# Keeps the detected Card Ladder templates across restarts so the one-time
# detection stays one-time.


def _ensure_settings_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )


def get_setting(key: str, default: str = "") -> str:
    with _connect() as connection:
        _ensure_settings_table(connection)
        row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with _connect() as connection:
        _ensure_settings_table(connection)
        connection.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )


def cached_cert_numbers(cert_numbers: list[str]) -> set[str]:
    """Which of these are already cached — used to preview bulk API cost."""
    if not cert_numbers:
        return set()
    placeholders = ", ".join("?" for _ in cert_numbers)
    with _connect() as connection:
        rows = connection.execute(
            f"SELECT cert_number FROM cert_cache WHERE cert_number IN ({placeholders})",
            cert_numbers,
        ).fetchall()
    return {row["cert_number"] for row in rows}


# --- Shows and lots ---------------------------------------------------------

LOT_FIELDS = [
    "show_id", "position", "cert_number", "title", "serial", "cost_basis",
    "comp_low", "comp_high", "comp_n", "comp_url", "cl_url", "comp_source",
    "floor_override", "airtime_seconds", "notes", "status", "sold_price",
]


def _ensure_show_tables(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS shows (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL,
            scheduled_for   TEXT,
            commission_pct  REAL NOT NULL DEFAULT 8.0,
            payment_pct     REAL NOT NULL DEFAULT 2.9,
            payment_flat    REAL NOT NULL DEFAULT 0.30,
            comp_floor_pct  REAL NOT NULL DEFAULT 60.0,
            created_at      TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS lots (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            show_id         INTEGER NOT NULL,
            position        INTEGER NOT NULL DEFAULT 0,
            cert_number     TEXT,
            title           TEXT,
            serial          TEXT,
            cost_basis      REAL DEFAULT 0,
            comp_low        REAL DEFAULT 0,
            comp_high       REAL DEFAULT 0,
            comp_n          INTEGER DEFAULT 0,
            comp_url        TEXT,
            cl_url          TEXT,
            comp_source     TEXT,
            floor_override  REAL,
            airtime_seconds INTEGER DEFAULT 45,
            notes           TEXT,
            status          TEXT DEFAULT 'pending',
            sold_price      REAL,
            FOREIGN KEY (show_id) REFERENCES shows(id) ON DELETE CASCADE
        )
        """
    )
    _add_column_if_missing(connection, "lots", "cl_url", "TEXT")
    _add_column_if_missing(connection, "lots", "comp_source", "TEXT")


def _add_column_if_missing(connection: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def create_show(name: str, scheduled_for: str = "") -> int:
    with _connect() as connection:
        _ensure_show_tables(connection)
        cursor = connection.execute(
            "INSERT INTO shows (name, scheduled_for, created_at) VALUES (?, ?, ?)",
            (name, scheduled_for, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        return int(cursor.lastrowid)


def list_shows() -> list[dict[str, Any]]:
    with _connect() as connection:
        _ensure_show_tables(connection)
        rows = connection.execute("SELECT * FROM shows ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


def get_show(show_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        _ensure_show_tables(connection)
        row = connection.execute("SELECT * FROM shows WHERE id = ?", (show_id,)).fetchone()
    return dict(row) if row else None


def update_show(show_id: int, **fields: Any) -> None:
    allowed = {
        "name", "scheduled_for", "commission_pct", "payment_pct",
        "payment_flat", "comp_floor_pct",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return
    assignments = ", ".join(f"{key} = ?" for key in updates)
    with _connect() as connection:
        _ensure_show_tables(connection)
        connection.execute(
            f"UPDATE shows SET {assignments} WHERE id = ?", [*updates.values(), show_id]
        )


def delete_show(show_id: int) -> None:
    with _connect() as connection:
        _ensure_show_tables(connection)
        connection.execute("DELETE FROM lots WHERE show_id = ?", (show_id,))
        connection.execute("DELETE FROM shows WHERE id = ?", (show_id,))


def list_lots(show_id: int) -> list[dict[str, Any]]:
    with _connect() as connection:
        _ensure_show_tables(connection)
        rows = connection.execute(
            "SELECT * FROM lots WHERE show_id = ? ORDER BY position, id", (show_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def add_lot(show_id: int, **fields: Any) -> int:
    existing = list_lots(show_id)
    values = {name: None for name in LOT_FIELDS}
    values.update(
        show_id=show_id,
        position=len(existing),
        cost_basis=0.0,
        comp_low=0.0,
        comp_high=0.0,
        comp_n=0,
        airtime_seconds=45,
        status="pending",
    )
    values.update({key: value for key, value in fields.items() if key in LOT_FIELDS})
    values["show_id"] = show_id

    columns = ", ".join(LOT_FIELDS)
    placeholders = ", ".join("?" for _ in LOT_FIELDS)
    with _connect() as connection:
        _ensure_show_tables(connection)
        cursor = connection.execute(
            f"INSERT INTO lots ({columns}) VALUES ({placeholders})",
            [values[name] for name in LOT_FIELDS],
        )
        return int(cursor.lastrowid)


def save_lots(show_id: int, rows: list[dict[str, Any]]) -> None:
    """Persist an edited sheet: upsert by id, drop rows no longer present."""
    keep_ids = [int(row["id"]) for row in rows if row.get("id") not in (None, "")]

    with _connect() as connection:
        _ensure_show_tables(connection)
        if keep_ids:
            placeholders = ", ".join("?" for _ in keep_ids)
            connection.execute(
                f"DELETE FROM lots WHERE show_id = ? AND id NOT IN ({placeholders})",
                [show_id, *keep_ids],
            )
        else:
            connection.execute("DELETE FROM lots WHERE show_id = ?", (show_id,))

        for position, row in enumerate(rows):
            values = {name: row.get(name) for name in LOT_FIELDS}
            values["show_id"] = show_id
            values["position"] = position
            row_id = row.get("id")
            if row_id in (None, ""):
                columns = ", ".join(LOT_FIELDS)
                marks = ", ".join("?" for _ in LOT_FIELDS)
                connection.execute(
                    f"INSERT INTO lots ({columns}) VALUES ({marks})",
                    [values[name] for name in LOT_FIELDS],
                )
            else:
                assignments = ", ".join(f"{name} = ?" for name in LOT_FIELDS)
                connection.execute(
                    f"UPDATE lots SET {assignments} WHERE id = ?",
                    [*[values[name] for name in LOT_FIELDS], int(row_id)],
                )


def update_lot(lot_id: int, **fields: Any) -> None:
    updates = {key: value for key, value in fields.items() if key in LOT_FIELDS}
    if not updates:
        return
    assignments = ", ".join(f"{key} = ?" for key in updates)
    with _connect() as connection:
        _ensure_show_tables(connection)
        connection.execute(
            f"UPDATE lots SET {assignments} WHERE id = ?", [*updates.values(), lot_id]
        )


# --- Price book (Card Ladder export) ----------------------------------------


def _ensure_pricebook_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS pricebook (
            id     INTEGER PRIMARY KEY AUTOINCREMENT,
            name   TEXT NOT NULL,
            price  REAL NOT NULL,
            date   TEXT,
            grade  TEXT
        )
        """
    )


def replace_pricebook(rows: list[dict[str, Any]], source: str) -> int:
    """Replace the price book with a fresh import. Returns rows stored."""
    with _connect() as connection:
        _ensure_pricebook_table(connection)
        connection.execute("DELETE FROM pricebook")
        connection.executemany(
            "INSERT INTO pricebook (name, price, date, grade) VALUES (?, ?, ?, ?)",
            [
                (row["name"], row["price"], row.get("date", ""), row.get("grade", ""))
                for row in rows
            ],
        )
        count = connection.execute("SELECT COUNT(*) FROM pricebook").fetchone()[0]
    set_setting("pricebook_source", source)
    set_setting("pricebook_imported_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    set_setting("pricebook_version", str(int(get_setting("pricebook_version", "0")) + 1))
    return count


def load_pricebook_rows() -> list[dict[str, Any]]:
    with _connect() as connection:
        _ensure_pricebook_table(connection)
        rows = connection.execute("SELECT name, price, date, grade FROM pricebook").fetchall()
    return [dict(row) for row in rows]


def pricebook_meta() -> dict[str, str]:
    with _connect() as connection:
        _ensure_pricebook_table(connection)
        count = connection.execute("SELECT COUNT(*) FROM pricebook").fetchone()[0]
    return {
        "count": count,
        "source": get_setting("pricebook_source"),
        "imported_at": get_setting("pricebook_imported_at"),
        "version": get_setting("pricebook_version", "0"),
    }
