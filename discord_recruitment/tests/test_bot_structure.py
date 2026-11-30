import unittest

import discord

from discord_recruitment.bot import RecruitmentBot, RecruitmentCommands
from discord_recruitment.config import Settings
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
        self.assertEqual(len(command_payloads), 7)
        await bot.close()

    def test_restart_sensitive_views_are_persistent(self) -> None:
        self.assertTrue(RecruitmentPanelView().is_persistent())
        self.assertTrue(ReviewView().is_persistent())
        self.assertTrue(InterviewResultView().is_persistent())

    def test_review_buttons_keep_their_green_and_red_actions(self) -> None:
        buttons = {item.label: item.style for item in ReviewView().children}
        self.assertEqual(buttons["✅ APROVAR"], discord.ButtonStyle.success)
        self.assertEqual(buttons["❌ REPROVAR"], discord.ButtonStyle.danger)


if __name__ == "__main__":
    unittest.main()
