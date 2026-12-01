import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from discord_recruitment.channels import (
    ChannelConfigurationError,
    validate_channel_separation,
    validate_logs_channel,
    validate_private_category,
    validate_registration_channel,
    validate_results_channel,
    validate_staff_channel,
)


class ChannelValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.everyone = object()
        self.bot_member = object()
        self.guild = SimpleNamespace(id=1, default_role=self.everyone)
        self.public_permissions = SimpleNamespace(
            view_channel=True,
            send_messages=True,
            embed_links=True,
        )
        self.private_permissions = SimpleNamespace(
            view_channel=False,
            send_messages=False,
            embed_links=False,
        )
        self.bot_permissions = SimpleNamespace(
            view_channel=True,
            send_messages=True,
            embed_links=True,
            manage_channels=True,
        )

    def make_channel(self, everyone_permissions):
        permissions = {
            self.everyone: everyone_permissions,
            self.bot_member: self.bot_permissions,
        }
        return SimpleNamespace(
            guild=self.guild,
            permissions_for=Mock(side_effect=lambda role: permissions[role]),
        )

    def test_public_registration_channel_must_be_visible_to_candidates(self) -> None:
        channel = self.make_channel(self.public_permissions)
        validate_registration_channel(channel, self.guild, self.bot_member)

        hidden_channel = self.make_channel(self.private_permissions)
        with self.assertRaises(ChannelConfigurationError):
            validate_registration_channel(hidden_channel, self.guild, self.bot_member)

    def test_staff_and_logs_channels_must_be_private(self) -> None:
        private_channel = self.make_channel(self.private_permissions)
        validate_staff_channel(private_channel, self.guild, self.bot_member)
        validate_logs_channel(private_channel, self.guild, self.bot_member)

        public_channel = self.make_channel(self.public_permissions)
        with self.assertRaises(ChannelConfigurationError):
            validate_staff_channel(public_channel, self.guild, self.bot_member)

    def test_registration_staff_and_logs_must_be_separate(self) -> None:
        validate_channel_separation(10, [20, 30])
        with self.assertRaises(ChannelConfigurationError):
            validate_channel_separation(10, [20, 10])

    def test_results_are_public_and_categories_are_private(self) -> None:
        public_channel = self.make_channel(self.public_permissions)
        validate_results_channel(public_channel, self.guild, self.bot_member)

        private_channel = self.make_channel(self.private_permissions)
        with self.assertRaises(ChannelConfigurationError):
            validate_results_channel(private_channel, self.guild, self.bot_member)

        private_category = SimpleNamespace(
            guild=self.guild,
            permissions_for=Mock(
                side_effect=lambda role: (
                    self.private_permissions
                    if role is self.everyone
                    else self.bot_permissions
                )
            ),
        )
        validate_private_category(
            private_category,
            self.guild,
            self.bot_member,
            "de atendimento",
        )
        with self.assertRaises(ChannelConfigurationError):
            validate_private_category(
                SimpleNamespace(
                    guild=self.guild,
                    permissions_for=Mock(
                        side_effect=lambda role: self.public_permissions
                    ),
                ),
                self.guild,
                self.bot_member,
                "de provas",
            )


if __name__ == "__main__":
    unittest.main()
