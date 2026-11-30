import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DB_PATH = Path(__file__).resolve().parent / "data" / "recruitment.sqlite3"
VALID_STATUSES = {"pending", "approved", "rejected"}


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize() -> None:
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_settings (
                guild_id INTEGER PRIMARY KEY,
                staff_channel_id INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                candidate_user_id INTEGER NOT NULL,
                staff_channel_id INTEGER NOT NULL,
                staff_message_id INTEGER UNIQUE,
                status TEXT NOT NULL CHECK (
                    status IN ('pending', 'approved', 'rejected')
                ),
                created_at TEXT NOT NULL,
                decided_at TEXT,
                decided_by INTEGER
            )
            """
        )


def set_staff_channel(guild_id: int, channel_id: int) -> None:
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO guild_settings (guild_id, staff_channel_id)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                staff_channel_id = excluded.staff_channel_id
            """,
            (guild_id, channel_id),
        )


def get_staff_channel(guild_id: int) -> int | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT staff_channel_id FROM guild_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
    return int(row["staff_channel_id"]) if row else None


def create_application(guild_id: int, user_id: int, staff_channel_id: int) -> int:
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO applications (
                guild_id, candidate_user_id, staff_channel_id, status, created_at
            ) VALUES (?, ?, ?, 'pending', ?)
            """,
            (guild_id, user_id, staff_channel_id, created_at),
        )
        return int(cursor.lastrowid)


def link_staff_message(application_id: int, message_id: int) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE applications SET staff_message_id = ? WHERE id = ?",
            (message_id, application_id),
        )


def delete_application(application_id: int) -> None:
    with _connect() as connection:
        connection.execute(
            "DELETE FROM applications WHERE id = ?",
            (application_id,),
        )


def get_application_by_message(message_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM applications WHERE staff_message_id = ?",
            (message_id,),
        ).fetchone()
    return dict(row) if row else None


def decide_application(
    message_id: int,
    new_status: str,
    reviewer_id: int,
) -> tuple[dict[str, Any] | None, bool]:
    if new_status not in VALID_STATUSES - {"pending"}:
        raise ValueError("O status da decisão não é válido.")

    decided_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        cursor = connection.execute(
            """
            UPDATE applications
            SET status = ?, decided_at = ?, decided_by = ?
            WHERE staff_message_id = ? AND status = 'pending'
            """,
            (new_status, decided_at, reviewer_id, message_id),
        )
        row = connection.execute(
            "SELECT * FROM applications WHERE staff_message_id = ?",
            (message_id,),
        ).fetchone()
    return (dict(row) if row else None, cursor.rowcount == 1)
