import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from discord_recruitment import database
from discord_recruitment.permissions import (
    is_authorized_for_action,
    is_server_owner,
)


class PermissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.original_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_directory.name) / "permissions.sqlite3"
        database.initialize()
        self.guild = SimpleNamespace(id=100, owner_id=999)
        self.member = SimpleNamespace(
            id=101,
            guild=self.guild,
            roles=[SimpleNamespace(id=701)],
        )
        self.staff_channel = SimpleNamespace(
            permissions_for=Mock(
                return_value=SimpleNamespace(view_channel=True)
            )
        )

    def tearDown(self) -> None:
        database.DB_PATH = self.original_path
        self.temp_directory.cleanup()

    def test_legacy_staff_access_remains_when_no_roles_are_configured(self) -> None:
        self.assertTrue(
            is_authorized_for_action(
                self.member,
                "application_approve",
                channel=self.staff_channel,
                legacy_staff_fallback=True,
            )
        )
        self.assertFalse(
            is_authorized_for_action(
                self.member,
                "application_approve",
                channel=self.staff_channel,
            )
        )

    def test_configured_role_limits_action_and_server_owner_remains_authorized(self) -> None:
        database.update_authorized_roles(
            self.guild.id,
            "application_approve",
            [701],
            actor_id=999,
        )
        self.assertTrue(
            is_authorized_for_action(
                self.member,
                "application_approve",
                channel=self.staff_channel,
                legacy_staff_fallback=True,
            )
        )
        self.member.roles = [SimpleNamespace(id=702)]
        self.assertFalse(
            is_authorized_for_action(
                self.member,
                "application_approve",
                channel=self.staff_channel,
                legacy_staff_fallback=True,
            )
        )
        database.update_authorized_roles(
            self.guild.id,
            "application_approve",
            [],
            actor_id=999,
            action="clear",
        )
        self.assertTrue(
            database.is_capability_configured(
                self.guild.id,
                "application_approve",
            )
        )
        self.assertFalse(
            is_authorized_for_action(
                self.member,
                "application_approve",
                channel=self.staff_channel,
                legacy_staff_fallback=True,
            )
        )

        owner = SimpleNamespace(
            id=self.guild.owner_id,
            guild=self.guild,
            roles=[],
        )
        self.assertTrue(is_server_owner(owner, self.guild))
        self.assertTrue(
            is_authorized_for_action(
                owner,
                "application_approve",
                channel=self.staff_channel,
            )
        )

    def test_staff_channel_visibility_is_always_required(self) -> None:
        self.staff_channel.permissions_for.return_value = SimpleNamespace(
            view_channel=False
        )
        self.assertFalse(
            is_authorized_for_action(
                self.member,
                "application_approve",
                channel=self.staff_channel,
                legacy_staff_fallback=True,
            )
        )


if __name__ == "__main__":
    unittest.main()
