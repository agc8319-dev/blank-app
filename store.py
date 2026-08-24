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
