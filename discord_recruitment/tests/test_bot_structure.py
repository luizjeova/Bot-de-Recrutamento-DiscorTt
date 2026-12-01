import unittest

import discord

from discord_recruitment.bot import RecruitmentBot, RecruitmentCommands
from discord_recruitment.config import Settings
from discord_recruitment.admin_panel import (
    AdminConfigPanelView,
    ChannelSettingsView,
    RoleSettingsView,
)
from discord_recruitment.interviews import InterviewResultView
from discord_recruitment.views import RecruitmentPanelView, ReviewView


class BotStructureTests(unittest.IsolatedAsyncioTestCase):
    async def test_expected_commands_register_once(self) -> None:
        bot = RecruitmentBot(
            Settings(
                discord_token="not-a-real-token",
                staff_channel_id=None,
                guild_id=None,
            )
        )
        await bot.add_cog(RecruitmentCommands(bot))
        names = [command.name for command in bot.tree.get_commands()]
        expected = {
            "config",
            "painel",
            "configurar_inscricoes",
            "configurar_staff",
            "configurar_logs",
            "buscar_candidato",
            "estatisticas",
            "historico",
        }
        self.assertEqual(set(names), expected)
        self.assertEqual(len(names), len(expected))
        command_payloads = [
            command.to_dict(bot.tree)
            for command in bot.tree.get_commands()
        ]
        config_command = next(
            command
            for command in bot.tree.get_commands()
            if command.name == "config"
        )
        self.assertEqual(
            [command.name for command in config_command.commands],
            ["painel"],
        )
        self.assertEqual(len(command_payloads), 8)
        await bot.close()

    def test_restart_sensitive_views_are_persistent(self) -> None:
        self.assertTrue(RecruitmentPanelView().is_persistent())
        self.assertTrue(ReviewView().is_persistent())
        self.assertTrue(InterviewResultView().is_persistent())

    def test_review_buttons_keep_their_green_and_red_actions(self) -> None:
        buttons = {item.label: item.style for item in ReviewView().children}
        self.assertEqual(buttons["✅ APROVAR"], discord.ButtonStyle.success)
        self.assertEqual(buttons["❌ REPROVAR"], discord.ButtonStyle.danger)

    def test_admin_panel_sections_stay_within_discord_component_limits(self) -> None:
        home = AdminConfigPanelView(object(), 1, 2)
        self.assertLessEqual(len(home.children), 25)
        self.assertLessEqual(len({item.row for item in home.children}), 5)
        for section in (
            "recruitment_channels",
            "log_channels",
            "categories",
        ):
            view = ChannelSettingsView(object(), 1, 2, section)
            self.assertLessEqual(len(view.children), 25)
            self.assertLessEqual(len({item.row for item in view.children}), 5)
        for section in (
            "review_roles",
            "moderation_roles",
            "temporary_roles",
            "vote_roles",
            "evaluation_roles",
        ):
            view = RoleSettingsView(object(), 1, 2, section)
            self.assertLessEqual(len(view.children), 25)
            self.assertLessEqual(len({item.row for item in view.children}), 5)


if __name__ == "__main__":
    unittest.main()
