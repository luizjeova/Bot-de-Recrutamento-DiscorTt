import sqlite3
import tempfile
import unittest
from pathlib import Path

from discord_recruitment import database


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.original_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_directory.name) / "test.sqlite3"

    def tearDown(self) -> None:
        database.DB_PATH = self.original_path
        self.temp_directory.cleanup()

    def test_migration_preserves_old_rows_and_backfills_decisions(self) -> None:
        connection = sqlite3.connect(database.DB_PATH)
        connection.executescript(
            """
            CREATE TABLE guild_settings (
                guild_id INTEGER PRIMARY KEY,
                staff_channel_id INTEGER NOT NULL
            );
            CREATE TABLE applications (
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
            );
            INSERT INTO guild_settings (guild_id, staff_channel_id)
            VALUES (10, 20);
            INSERT INTO applications (
                guild_id, candidate_user_id, staff_channel_id,
                staff_message_id, status, created_at, decided_at, decided_by
            ) VALUES (
                10, 30, 20, 40, 'rejected',
                '2026-11-01T10:00:00+00:00',
                '2026-11-02T11:00:00+00:00', 50
            );
            """
        )
        connection.commit()
        connection.close()

        database.initialize()
        database.initialize()

        with sqlite3.connect(database.DB_PATH) as connection:
            row = connection.execute(
                """
                SELECT guild_id, candidate_user_id, staff_channel_id,
                       staff_message_id, status, decided_by
                FROM applications WHERE id = 1
                """
            ).fetchone()
            application_count = connection.execute(
                "SELECT COUNT(*) FROM applications"
            ).fetchone()[0]
        self.assertEqual(row, (10, 30, 20, 40, "rejected", 50))
        self.assertEqual(application_count, 1)
        events = database.get_history_events(10)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "application_rejected")
        self.assertEqual(events[0]["actor_id"], 50)
        self.assertIsNone(events[0]["nickname"])
        self.assertEqual(database.get_staff_channel(10), 20)
        with sqlite3.connect(database.DB_PATH) as connection:
            self.assertEqual(
                connection.execute("PRAGMA user_version").fetchone()[0],
                3,
            )
            audit_columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(audit_events)")
            }
            table_names = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        self.assertIn("published_at", audit_columns)
        self.assertIn("logs_message_id", audit_columns)
        self.assertIn("admin_role_permissions", table_names)
        self.assertIn("admin_capability_policies", table_names)

    def test_settings_are_persisted_and_changes_are_audited(self) -> None:
        database.initialize()

        staff_event = database.set_staff_channel(100, 200, actor_id=900)
        registration_event = database.set_registration_channel(
            100, 300, actor_id=900
        )
        logs_event = database.set_logs_channel(100, 400, actor_id=900)

        self.assertEqual(database.get_staff_channel(100), 200)
        self.assertEqual(
            database.get_channel_settings(100),
            {"registration_channel_id": 300, "logs_channel_id": 400},
        )
        self.assertEqual(database.get_audit_event(staff_event)["event_type"], "channel_configured")
        self.assertEqual(database.get_audit_event(registration_event)["event_type"], "channel_configured")
        self.assertEqual(database.get_audit_event(logs_event)["event_type"], "channel_configured")
        pending_events = database.get_pending_audit_events(100)
        self.assertEqual(len(pending_events), 3)
        database.mark_audit_event_published(logs_event, 999)
        self.assertEqual(len(database.get_pending_audit_events(100)), 2)
        self.assertIsNone(database.set_logs_channel(100, 400, actor_id=900))

    def test_admin_panel_settings_and_role_lists_are_persistent_and_audited(self) -> None:
        database.initialize()

        channel_event = database.set_admin_channel_setting(
            500,
            "results",
            600,
            actor_id=900,
        )
        category_event = database.set_admin_channel_setting(
            500,
            "support_category",
            601,
            actor_id=900,
        )
        self.assertEqual(
            database.get_admin_channel_settings(500),
            {
                "registration": None,
                "staff": None,
                "logs": None,
                "results": 600,
                "punishments": None,
                "punishment_removals": None,
                "support_category": 601,
                "proof_category": None,
            },
        )
        self.assertEqual(
            database.get_audit_event(channel_event)["event_type"],
            "admin_config_changed",
        )
        self.assertEqual(
            database.get_audit_event(category_event)["event_type"],
            "admin_config_changed",
        )

        add_event = database.update_authorized_roles(
            500,
            "application_approve",
            [701, 702],
            900,
            action="add",
        )
        self.assertEqual(
            database.get_authorized_role_ids(500, "application_approve"),
            [701, 702],
        )
        database.update_authorized_roles(
            500,
            "application_approve",
            [701],
            900,
            action="remove",
        )
        self.assertEqual(
            database.get_authorized_role_ids(500, "application_approve"),
            [702],
        )
        self.assertEqual(
            database.get_audit_event(add_event)["event_type"],
            "admin_config_changed",
        )
        database.update_authorized_roles(
            500,
            "application_approve",
            [],
            900,
            action="clear",
        )
        self.assertEqual(
            database.get_authorized_role_ids(500, "application_approve"),
            [],
        )
        self.assertTrue(
            database.is_capability_configured(500, "application_approve")
        )
        with self.assertRaises(ValueError):
            database.update_authorized_roles(
                500,
                "application_approve",
                [500],
                900,
            )

    def test_statistics_search_and_decisions_use_saved_applications(self) -> None:
        database.initialize()
        pending_id, pending_event = database.create_application(
            1, 101, 201, "Lince"
        )
        database.link_staff_message(pending_id, 301)
        approved_id, _ = database.create_application(1, 102, 201, "Trovão")
        database.link_staff_message(approved_id, 302)
        _, changed, decision_event = database.decide_application(302, "approved", 901)

        self.assertTrue(changed)
        self.assertEqual(database.get_statistics(1), {
            "pending": 1, "approved": 1, "rejected": 0, "total": 2
        })
        self.assertEqual(database.search_candidates(1, "linc"), [101])
        self.assertEqual(database.search_candidates(1, "101"), [101])
        self.assertEqual(
            database.get_audit_event(pending_event)["event_type"],
            "application_submitted",
        )
        self.assertEqual(
            database.get_audit_event(decision_event)["event_type"],
            "application_approved",
        )

        application, changed_again, duplicate_event = database.decide_application(
            302,
            "rejected",
            902,
        )
        self.assertFalse(changed_again)
        self.assertIsNone(duplicate_event)
        self.assertEqual(application["status"], "approved")
        self.assertEqual(
            len(database.get_history_events(1, candidate_user_id=102)),
            2,
        )

    def test_interviews_and_results_survive_new_connections(self) -> None:
        database.initialize()
        application_id, _ = database.create_application(7, 70, 700, "Aurora")
        interview_id, scheduled_event = database.create_interview(
            guild_id=7,
            application_id=application_id,
            candidate_user_id=70,
            nickname="Aurora",
            scheduled_at_utc="2026-12-10T23:30:00+00:00",
            scheduled_offset="-04:00",
            staff_channel_id=700,
            scheduled_by=701,
        )
        database.link_interview_message(interview_id, 702)

        saved = database.get_candidate_interviews(7, 70)[0]
        self.assertEqual(saved["status"], "scheduled")
        self.assertEqual(saved["scheduled_offset"], "-04:00")
        self.assertEqual(
            database.get_audit_event(scheduled_event)["event_type"],
            "interview_scheduled",
        )

        interview, changed, result_event = database.complete_interview(
            702,
            "Aprovado na entrevista",
            703,
        )
        self.assertTrue(changed)
        self.assertEqual(interview["status"], "completed")
        self.assertEqual(interview["result"], "Aprovado na entrevista")
        self.assertEqual(
            database.get_audit_event(result_event)["event_type"],
            "interview_result",
        )

        duplicate, changed_again, duplicate_event = database.complete_interview(
            702,
            "Outro resultado",
            704,
        )
        self.assertFalse(changed_again)
        self.assertIsNone(duplicate_event)
        self.assertEqual(duplicate["result"], "Aprovado na entrevista")
        self.assertEqual(len(database.get_candidate_interviews(7, 70)), 1)

    def test_failed_interview_message_can_be_removed_without_losing_application(self) -> None:
        database.initialize()
        application_id, _ = database.create_application(8, 80, 800, "Fênix")
        interview_id, _ = database.create_interview(
            guild_id=8,
            application_id=application_id,
            candidate_user_id=80,
            nickname="Fênix",
            scheduled_at_utc="2026-12-10T23:30:00+00:00",
            scheduled_offset="-04:00",
            staff_channel_id=800,
            scheduled_by=801,
        )
        database.delete_interview(interview_id)

        self.assertEqual(len(database.get_candidate_applications(8, 80)), 1)
        self.assertEqual(database.get_candidate_interviews(8, 80), [])
        events = database.get_history_events(8)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "application_submitted")


if __name__ == "__main__":
    unittest.main()
