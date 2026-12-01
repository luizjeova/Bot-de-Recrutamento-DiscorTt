import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DB_PATH = Path(__file__).resolve().parent / "data" / "recruitment.sqlite3"
VALID_STATUSES = {"pending", "approved", "rejected"}
SCHEMA_VERSION = 3
HISTORY_EVENT_TYPES = (
    "application_submitted",
    "application_approved",
    "application_rejected",
    "interview_scheduled",
    "interview_result",
)
ADMIN_CHANNEL_LABELS = {
    "registration": "Canal público de inscrições",
    "staff": "Canal privado da staff",
    "results": "Canal público de resultados",
    "logs": "Canal privado de logs",
    "punishments": "Canal privado de punições",
    "punishment_removals": "Canal privado de remoção de punições",
    "support_category": "Categoria de atendimento",
    "proof_category": "Categoria de provas",
}
ADMIN_CHANNEL_COLUMNS = {
    "results": "results_channel_id",
    "punishments": "punishments_channel_id",
    "punishment_removals": "punishment_removals_channel_id",
    "support_category": "support_category_id",
    "proof_category": "proof_category_id",
}
ROLE_CAPABILITY_LABELS = {
    "application_approve": "Aprovar inscrições",
    "application_reject": "Reprovar inscrições",
    "staff_test_review": "Avaliar testes de staff",
    "pvp_test_review": "Avaliar testes de PvP",
    "candidate_history_view": "Consultar histórico de candidatos",
    "candidate_statistics_view": "Consultar estatísticas de inscrições",
    "punishment_history_view": "Consultar registros de punições",
    "temporary_role_assign": "Atribuir cargos temporários",
    "temporary_role_remove": "Remover cargos temporários",
    "temporary_role_view": "Consultar cargos temporários",
    "staff_vote_create": "Criar votações da staff",
    "staff_vote_cast": "Votar em decisões da staff",
    "staff_vote_close": "Encerrar votações da staff",
    "staff_vote_results": "Consultar resultados de votações",
    "member_evaluate": "Avaliar membros",
    "member_evaluation_view": "Consultar avaliações",
    "member_evaluation_remove": "Remover avaliações",
    "member_evaluation_stats": "Consultar estatísticas de avaliações",
}


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _ensure_column(
    connection: sqlite3.Connection,
    table_name: str,
    column_name: str,
    column_definition: str,
) -> None:
    existing_columns = {
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in existing_columns:
        connection.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}"
        )


def _insert_audit_event(
    connection: sqlite3.Connection,
    *,
    guild_id: int,
    event_type: str,
    application_id: int | None = None,
    candidate_user_id: int | None = None,
    nickname: str | None = None,
    actor_id: int | None = None,
    details: dict[str, Any] | None = None,
    occurred_at: str | None = None,
) -> int:
    cursor = connection.execute(
        """
        INSERT INTO audit_events (
            guild_id, event_type, application_id, candidate_user_id,
            nickname, actor_id, occurred_at, details
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            guild_id,
            event_type,
            application_id,
            candidate_user_id,
            nickname,
            actor_id,
            occurred_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
            json.dumps(details or {}, ensure_ascii=False),
        ),
    )
    return int(cursor.lastrowid)


def initialize() -> None:
    with _connect() as connection:
        current_version = int(
            connection.execute("PRAGMA user_version").fetchone()[0]
        )
        if current_version > SCHEMA_VERSION:
            raise RuntimeError(
                f"O banco está na versão {current_version}, acima da versão "
                f"suportada pelo bot ({SCHEMA_VERSION})."
            )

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
        if current_version < 1:
            _ensure_column(connection, "applications", "nickname", "TEXT")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS channel_settings (
                    guild_id INTEGER PRIMARY KEY,
                    registration_channel_id INTEGER,
                    logs_channel_id INTEGER
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    application_id INTEGER,
                    candidate_user_id INTEGER,
                    nickname TEXT,
                    actor_id INTEGER,
                    occurred_at TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY (application_id)
                        REFERENCES applications(id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS interviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    application_id INTEGER NOT NULL,
                    candidate_user_id INTEGER NOT NULL,
                    nickname TEXT,
                    scheduled_at_utc TEXT NOT NULL,
                    scheduled_offset TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    scheduled_by INTEGER NOT NULL,
                    staff_channel_id INTEGER NOT NULL,
                    staff_message_id INTEGER UNIQUE,
                    status TEXT NOT NULL DEFAULT 'scheduled'
                        CHECK (status IN ('scheduled', 'completed')),
                    result TEXT,
                    result_by INTEGER,
                    result_at TEXT,
                    FOREIGN KEY (application_id)
                        REFERENCES applications(id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_applications_guild_status
                ON applications(guild_id, status)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_applications_candidate
                ON applications(guild_id, candidate_user_id)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_audit_events_guild_date
                ON audit_events(guild_id, occurred_at DESC)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_interviews_candidate
                ON interviews(guild_id, candidate_user_id, scheduled_at_utc DESC)
                """
            )

            decided_applications = connection.execute(
                """
                SELECT id, guild_id, candidate_user_id, nickname, status,
                       decided_by, decided_at, created_at
                FROM applications
                WHERE status IN ('approved', 'rejected')
                """
            ).fetchall()
            for application in decided_applications:
                event_type = f"application_{application['status']}"
                exists = connection.execute(
                    """
                    SELECT 1 FROM audit_events
                    WHERE application_id = ? AND event_type = ?
                    LIMIT 1
                    """,
                    (application["id"], event_type),
                ).fetchone()
                if exists is None:
                    _insert_audit_event(
                        connection,
                        guild_id=application["guild_id"],
                        event_type=event_type,
                        application_id=application["id"],
                        candidate_user_id=application["candidate_user_id"],
                        nickname=application["nickname"],
                        actor_id=application["decided_by"],
                        details={"backfilled": True},
                        occurred_at=application["decided_at"]
                        or application["created_at"],
                    )

            connection.execute("PRAGMA user_version = 1")

        if current_version < 2:
            _ensure_column(connection, "audit_events", "published_at", "TEXT")
            _ensure_column(connection, "audit_events", "logs_message_id", "INTEGER")
            connection.execute("PRAGMA user_version = 2")

        if current_version < 3:
            for column_name in ADMIN_CHANNEL_COLUMNS.values():
                _ensure_column(
                    connection,
                    "channel_settings",
                    column_name,
                    "INTEGER",
                )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_role_permissions (
                    guild_id INTEGER NOT NULL,
                    capability TEXT NOT NULL,
                    role_id INTEGER NOT NULL,
                    changed_by INTEGER NOT NULL,
                    changed_at TEXT NOT NULL,
                    PRIMARY KEY (guild_id, capability, role_id)
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_admin_roles_capability
                ON admin_role_permissions(guild_id, capability)
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_capability_policies (
                    guild_id INTEGER NOT NULL,
                    capability TEXT NOT NULL,
                    configured_by INTEGER NOT NULL,
                    configured_at TEXT NOT NULL,
                    PRIMARY KEY (guild_id, capability)
                )
                """
            )
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def set_staff_channel(
    guild_id: int,
    channel_id: int,
    actor_id: int | None = None,
) -> int | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT staff_channel_id FROM guild_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
        old_channel_id = int(row["staff_channel_id"]) if row else None
        if old_channel_id == channel_id:
            return None
        connection.execute(
            """
            INSERT INTO guild_settings (guild_id, staff_channel_id)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                staff_channel_id = excluded.staff_channel_id
            """,
            (guild_id, channel_id),
        )
        return _insert_audit_event(
            connection,
            guild_id=guild_id,
            event_type="channel_configured",
            actor_id=actor_id,
            details={
                "setting": "staff",
                "old_channel_id": old_channel_id,
                "new_channel_id": channel_id,
            },
        )


def get_staff_channel(guild_id: int) -> int | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT staff_channel_id FROM guild_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
    return int(row["staff_channel_id"]) if row else None


def _set_channel_setting(
    guild_id: int,
    column_name: str,
    channel_id: int,
    setting_name: str,
    actor_id: int | None,
) -> int | None:
    if column_name not in {"registration_channel_id", "logs_channel_id"}:
        raise ValueError("A configuração do canal não é válida.")

    with _connect() as connection:
        row = connection.execute(
            f"SELECT {column_name} FROM channel_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
        old_channel_id = int(row[column_name]) if row and row[column_name] else None
        if old_channel_id == channel_id:
            return None

        if row is None:
            connection.execute(
                f"INSERT INTO channel_settings (guild_id, {column_name}) "
                f"VALUES (?, ?)",
                (guild_id, channel_id),
            )
        else:
            connection.execute(
                f"UPDATE channel_settings SET {column_name} = ? WHERE guild_id = ?",
                (channel_id, guild_id),
            )

        return _insert_audit_event(
            connection,
            guild_id=guild_id,
            event_type="channel_configured",
            actor_id=actor_id,
            details={
                "setting": setting_name,
                "old_channel_id": old_channel_id,
                "new_channel_id": channel_id,
            },
        )


def set_registration_channel(
    guild_id: int,
    channel_id: int,
    actor_id: int | None = None,
) -> int | None:
    return _set_channel_setting(
        guild_id,
        "registration_channel_id",
        channel_id,
        "inscrições",
        actor_id,
    )


def set_logs_channel(
    guild_id: int,
    channel_id: int,
    actor_id: int | None = None,
) -> int | None:
    return _set_channel_setting(
        guild_id,
        "logs_channel_id",
        channel_id,
        "logs",
        actor_id,
    )


def get_channel_settings(guild_id: int) -> dict[str, int | None]:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM channel_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
    return (
        {
            "registration_channel_id": row["registration_channel_id"],
            "logs_channel_id": row["logs_channel_id"],
        }
        if row
        else {"registration_channel_id": None, "logs_channel_id": None}
    )


def get_admin_channel_settings(guild_id: int) -> dict[str, int | None]:
    with _connect() as connection:
        channel_row = connection.execute(
            "SELECT * FROM channel_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
        staff_row = connection.execute(
            "SELECT staff_channel_id FROM guild_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
    settings: dict[str, int | None] = {
        "registration": channel_row["registration_channel_id"] if channel_row else None,
        "staff": staff_row["staff_channel_id"] if staff_row else None,
        "logs": channel_row["logs_channel_id"] if channel_row else None,
    }
    for setting, column_name in ADMIN_CHANNEL_COLUMNS.items():
        settings[setting] = channel_row[column_name] if channel_row else None
    return settings


def set_admin_channel_setting(
    guild_id: int,
    setting: str,
    channel_id: int | None,
    actor_id: int,
) -> int | None:
    if setting == "staff":
        if channel_id is None:
            raise ValueError("O canal da staff não pode ser removido.")
        return set_staff_channel(guild_id, channel_id, actor_id)
    if setting == "registration":
        if channel_id is None:
            raise ValueError("O canal de inscrições não pode ser removido.")
        return set_registration_channel(guild_id, channel_id, actor_id)
    if setting == "logs":
        if channel_id is None:
            raise ValueError("O canal de logs não pode ser removido.")
        return set_logs_channel(guild_id, channel_id, actor_id)
    column_name = ADMIN_CHANNEL_COLUMNS.get(setting)
    if column_name is None:
        raise ValueError("A configuração de canal não é válida.")

    with _connect() as connection:
        row = connection.execute(
            f"SELECT {column_name} FROM channel_settings WHERE guild_id = ?",
            (guild_id,),
        ).fetchone()
        old_channel_id = (
            int(row[column_name])
            if row is not None and row[column_name] is not None
            else None
        )
        if old_channel_id == channel_id:
            return None
        if row is None:
            if channel_id is None:
                return None
            connection.execute(
                f"INSERT INTO channel_settings (guild_id, {column_name}) VALUES (?, ?)",
                (guild_id, channel_id),
            )
        else:
            connection.execute(
                f"UPDATE channel_settings SET {column_name} = ? WHERE guild_id = ?",
                (channel_id, guild_id),
            )
        return _insert_audit_event(
            connection,
            guild_id=guild_id,
            event_type="admin_config_changed",
            actor_id=actor_id,
            details={
                "setting": setting,
                "value_type": "channel",
                "old_value": old_channel_id,
                "new_value": channel_id,
            },
        )


def get_authorized_role_ids(guild_id: int, capability: str) -> list[int]:
    if capability not in ROLE_CAPABILITY_LABELS:
        raise ValueError("A permissão administrativa não é válida.")
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT role_id FROM admin_role_permissions
            WHERE guild_id = ? AND capability = ?
            ORDER BY role_id
            """,
            (guild_id, capability),
        ).fetchall()
    return [int(row["role_id"]) for row in rows]


def is_capability_configured(guild_id: int, capability: str) -> bool:
    if capability not in ROLE_CAPABILITY_LABELS:
        raise ValueError("A permissão administrativa não é válida.")
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT 1 FROM admin_capability_policies
            WHERE guild_id = ? AND capability = ?
            """,
            (guild_id, capability),
        ).fetchone()
    return row is not None


def get_authorized_roles(guild_id: int) -> dict[str, list[int]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT capability, role_id FROM admin_role_permissions
            WHERE guild_id = ?
            ORDER BY capability, role_id
            """,
            (guild_id,),
        ).fetchall()
    roles = {capability: [] for capability in ROLE_CAPABILITY_LABELS}
    for row in rows:
        roles[row["capability"]].append(int(row["role_id"]))
    return roles


def update_authorized_roles(
    guild_id: int,
    capability: str,
    role_ids: list[int],
    actor_id: int,
    *,
    action: str = "replace",
) -> int | None:
    if capability not in ROLE_CAPABILITY_LABELS:
        raise ValueError("A permissão administrativa não é válida.")
    if action not in {"add", "remove", "replace", "clear"}:
        raise ValueError("A alteração de cargos não é válida.")
    clean_role_ids = sorted({int(role_id) for role_id in role_ids})
    if any(role_id <= 0 or role_id == guild_id for role_id in clean_role_ids):
        raise ValueError("O cargo @everyone ou um ID inválido não pode ser autorizado.")
    if action == "clear":
        clean_role_ids = []

    changed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        existing_rows = connection.execute(
            """
            SELECT role_id FROM admin_role_permissions
            WHERE guild_id = ? AND capability = ?
            """,
            (guild_id, capability),
        ).fetchall()
        old_role_ids = sorted(int(row["role_id"]) for row in existing_rows)
        policy_row = connection.execute(
            """
            SELECT 1 FROM admin_capability_policies
            WHERE guild_id = ? AND capability = ?
            """,
            (guild_id, capability),
        ).fetchone()
        was_configured = policy_row is not None
        if action == "add":
            new_role_ids = sorted(set(old_role_ids) | set(clean_role_ids))
        elif action == "remove":
            new_role_ids = sorted(set(old_role_ids) - set(clean_role_ids))
        else:
            new_role_ids = clean_role_ids
        policy_changed = action == "clear" and not was_configured
        if old_role_ids == new_role_ids and not policy_changed:
            return None

        if old_role_ids != new_role_ids:
            connection.execute(
                """
                DELETE FROM admin_role_permissions
                WHERE guild_id = ? AND capability = ?
                """,
                (guild_id, capability),
            )
            connection.executemany(
                """
                INSERT INTO admin_role_permissions (
                    guild_id, capability, role_id, changed_by, changed_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (guild_id, capability, role_id, actor_id, changed_at)
                    for role_id in new_role_ids
                ],
            )
        connection.execute(
            """
            INSERT INTO admin_capability_policies (
                guild_id, capability, configured_by, configured_at
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, capability) DO UPDATE SET
                configured_by = excluded.configured_by,
                configured_at = excluded.configured_at
            """,
            (guild_id, capability, actor_id, changed_at),
        )
        return _insert_audit_event(
            connection,
            guild_id=guild_id,
            event_type="admin_config_changed",
            actor_id=actor_id,
            details={
                "setting": capability,
                "value_type": "roles",
                "action": action,
                "old_value": old_role_ids,
                "new_value": new_role_ids,
                "old_configured": was_configured,
                "new_configured": True,
            },
        )


def get_logs_channel(guild_id: int) -> int | None:
    return get_channel_settings(guild_id)["logs_channel_id"]


def create_application(
    guild_id: int,
    user_id: int,
    staff_channel_id: int,
    nickname: str,
) -> tuple[int, int]:
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO applications (
                guild_id, candidate_user_id, staff_channel_id, status, created_at,
                nickname
            ) VALUES (?, ?, ?, 'pending', ?, ?)
            """,
            (guild_id, user_id, staff_channel_id, created_at, nickname),
        )
        application_id = int(cursor.lastrowid)
        event_id = _insert_audit_event(
            connection,
            guild_id=guild_id,
            event_type="application_submitted",
            application_id=application_id,
            candidate_user_id=user_id,
            nickname=nickname,
            details={"application_id": application_id},
            occurred_at=created_at,
        )
        return application_id, event_id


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


def get_applications_missing_nickname() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, guild_id, candidate_user_id, staff_channel_id,
                   staff_message_id
            FROM applications
            WHERE nickname IS NULL OR nickname = ''
            ORDER BY id
            """
        ).fetchall()
    return [dict(row) for row in rows]


def set_application_nickname(application_id: int, nickname: str) -> None:
    clean_nickname = nickname.strip()
    if not clean_nickname:
        return
    with _connect() as connection:
        connection.execute(
            """
            UPDATE applications
            SET nickname = ?
            WHERE id = ? AND (nickname IS NULL OR nickname = '')
            """,
            (clean_nickname[:100], application_id),
        )
        connection.execute(
            """
            UPDATE audit_events
            SET nickname = ?
            WHERE application_id = ? AND (nickname IS NULL OR nickname = '')
            """,
            (clean_nickname[:100], application_id),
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
) -> tuple[dict[str, Any] | None, bool, int | None]:
    if new_status not in VALID_STATUSES - {"pending"}:
        raise ValueError("O status da decisão não é válido.")

    decided_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current_row = connection.execute(
            "SELECT * FROM applications WHERE staff_message_id = ?",
            (message_id,),
        ).fetchone()
        if current_row is None:
            return None, False, None

        cursor = connection.execute(
            """
            UPDATE applications
            SET status = ?, decided_at = ?, decided_by = ?
            WHERE staff_message_id = ? AND status = 'pending'
            """,
            (new_status, decided_at, reviewer_id, message_id),
        )
        if cursor.rowcount != 1:
            return dict(current_row), False, None

        row = connection.execute(
            "SELECT * FROM applications WHERE staff_message_id = ?",
            (message_id,),
        ).fetchone()
        application = dict(row)
        event_id = _insert_audit_event(
            connection,
            guild_id=application["guild_id"],
            event_type=f"application_{new_status}",
            application_id=application["id"],
            candidate_user_id=application["candidate_user_id"],
            nickname=application["nickname"],
            actor_id=reviewer_id,
            details={"application_id": application["id"]},
            occurred_at=decided_at,
        )
    return application, True, event_id


def get_statistics(guild_id: int) -> dict[str, int]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT status, COUNT(*) AS total
            FROM applications
            WHERE guild_id = ?
            GROUP BY status
            """,
            (guild_id,),
        ).fetchall()
    counts = {status: 0 for status in VALID_STATUSES}
    for row in rows:
        counts[row["status"]] = int(row["total"])
    counts["total"] = sum(counts.values())
    return counts


def search_candidates(guild_id: int, query: str, limit: int = 25) -> list[int]:
    normalized = query.strip()
    if not normalized:
        return []

    pattern = f"%{normalized}%"
    with _connect() as connection:
        if normalized.isdecimal():
            rows = connection.execute(
                """
                SELECT candidate_user_id, MAX(created_at) AS latest
                FROM applications
                WHERE guild_id = ?
                  AND (candidate_user_id = ? OR nickname LIKE ? COLLATE NOCASE)
                GROUP BY candidate_user_id
                ORDER BY latest DESC
                LIMIT ?
                """,
                (guild_id, int(normalized), pattern, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT candidate_user_id, MAX(created_at) AS latest
                FROM applications
                WHERE guild_id = ? AND nickname LIKE ? COLLATE NOCASE
                GROUP BY candidate_user_id
                ORDER BY latest DESC
                LIMIT ?
                """,
                (guild_id, pattern, limit),
            ).fetchall()
    return [int(row["candidate_user_id"]) for row in rows]


def get_candidate_applications(
    guild_id: int,
    candidate_user_id: int,
) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM applications
            WHERE guild_id = ? AND candidate_user_id = ?
            ORDER BY created_at DESC
            """,
            (guild_id, candidate_user_id),
        ).fetchall()
    return [dict(row) for row in rows]


def get_candidate_interviews(
    guild_id: int,
    candidate_user_id: int,
) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM interviews
            WHERE guild_id = ? AND candidate_user_id = ?
            ORDER BY scheduled_at_utc DESC
            """,
            (guild_id, candidate_user_id),
        ).fetchall()
    return [dict(row) for row in rows]


def get_history_events(
    guild_id: int,
    *,
    candidate_user_id: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    allowed_types = ",".join("?" for _ in HISTORY_EVENT_TYPES)
    parameters: list[Any] = [guild_id, *HISTORY_EVENT_TYPES]
    filter_candidate = ""
    if candidate_user_id is not None:
        filter_candidate = " AND candidate_user_id = ?"
        parameters.append(candidate_user_id)
    parameters.append(limit)

    with _connect() as connection:
        rows = connection.execute(
            f"""
            SELECT * FROM audit_events
            WHERE guild_id = ?
              AND event_type IN ({allowed_types})
              {filter_candidate}
            ORDER BY occurred_at DESC, id DESC
            LIMIT ?
            """,
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]


def get_audit_event(event_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM audit_events WHERE id = ?",
            (event_id,),
        ).fetchone()
    return dict(row) if row else None


def get_pending_audit_events(
    guild_id: int,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM audit_events
            WHERE guild_id = ? AND published_at IS NULL
            ORDER BY occurred_at, id
            LIMIT ?
            """,
            (guild_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_audit_event_published(event_id: int, message_id: int) -> None:
    published_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        connection.execute(
            """
            UPDATE audit_events
            SET published_at = ?, logs_message_id = ?
            WHERE id = ? AND published_at IS NULL
            """,
            (published_at, message_id, event_id),
        )


def create_interview(
    *,
    guild_id: int,
    application_id: int,
    candidate_user_id: int,
    nickname: str | None,
    scheduled_at_utc: str,
    scheduled_offset: str,
    staff_channel_id: int,
    scheduled_by: int,
) -> tuple[int, int]:
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO interviews (
                guild_id, application_id, candidate_user_id, nickname,
                scheduled_at_utc, scheduled_offset, created_at, scheduled_by,
                staff_channel_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                application_id,
                candidate_user_id,
                nickname,
                scheduled_at_utc,
                scheduled_offset,
                created_at,
                scheduled_by,
                staff_channel_id,
            ),
        )
        interview_id = int(cursor.lastrowid)
        event_id = _insert_audit_event(
            connection,
            guild_id=guild_id,
            event_type="interview_scheduled",
            application_id=application_id,
            candidate_user_id=candidate_user_id,
            nickname=nickname,
            actor_id=scheduled_by,
            details={
                "interview_id": interview_id,
                "scheduled_at_utc": scheduled_at_utc,
                "scheduled_offset": scheduled_offset,
            },
            occurred_at=created_at,
        )
    return interview_id, event_id


def link_interview_message(interview_id: int, message_id: int) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE interviews SET staff_message_id = ? WHERE id = ?",
            (message_id, interview_id),
        )


def delete_interview(interview_id: int) -> None:
    with _connect() as connection:
        connection.execute(
            "DELETE FROM interviews WHERE id = ?",
            (interview_id,),
        )
        connection.execute(
            """
            DELETE FROM audit_events
            WHERE event_type = 'interview_scheduled'
              AND json_extract(details, '$.interview_id') = ?
            """,
            (interview_id,),
        )


def get_interview_by_message(message_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM interviews WHERE staff_message_id = ?",
            (message_id,),
        ).fetchone()
    return dict(row) if row else None


def complete_interview(
    message_id: int,
    result: str,
    reviewer_id: int,
) -> tuple[dict[str, Any] | None, bool, int | None]:
    clean_result = result.strip()
    if not clean_result:
        raise ValueError("O resultado da entrevista não pode ficar vazio.")

    result_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current_row = connection.execute(
            "SELECT * FROM interviews WHERE staff_message_id = ?",
            (message_id,),
        ).fetchone()
        if current_row is None:
            return None, False, None
        if current_row["status"] != "scheduled":
            return dict(current_row), False, None

        connection.execute(
            """
            UPDATE interviews
            SET status = 'completed', result = ?, result_by = ?, result_at = ?
            WHERE id = ? AND status = 'scheduled'
            """,
            (clean_result[:1000], reviewer_id, result_at, current_row["id"]),
        )
        row = connection.execute(
            "SELECT * FROM interviews WHERE id = ?",
            (current_row["id"],),
        ).fetchone()
        interview = dict(row)
        event_id = _insert_audit_event(
            connection,
            guild_id=interview["guild_id"],
            event_type="interview_result",
            application_id=interview["application_id"],
            candidate_user_id=interview["candidate_user_id"],
            nickname=interview["nickname"],
            actor_id=reviewer_id,
            details={
                "interview_id": interview["id"],
                "result": interview["result"],
            },
            occurred_at=result_at,
        )
    return interview, True, event_id
