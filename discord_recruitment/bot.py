import logging

import discord
from discord import app_commands
from discord.ext import commands

from . import database
from .channels import (
    ChannelConfigurationError,
    resolve_staff_channel,
    validate_staff_channel,
)
from .config import Settings
from .views import RecruitmentPanelView, ReviewView, recruitment_panel_embed


logger = logging.getLogger(__name__)


class RecruitmentBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.settings = settings

    async def setup_hook(self) -> None:
        database.initialize()
        self.add_view(RecruitmentPanelView())
        self.add_view(ReviewView())
        await self.add_cog(RecruitmentCommands(self))

        if self.settings.guild_id is not None:
            guild = discord.Object(id=self.settings.guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(
                "Sincronizados %s comandos no servidor de configuração.",
                len(synced),
            )
        else:
            synced = await self.tree.sync()
            logger.info("Sincronizados %s comandos globais.", len(synced))

    async def on_ready(self) -> None:
        if self.user is not None:
            logger.info("Bot conectado como %s (ID %s).", self.user, self.user.id)


class RecruitmentCommands(commands.Cog):
    def __init__(self, bot: RecruitmentBot) -> None:
        self.bot = bot

    @app_commands.command(
        name="painel",
        description="Publica o painel de recrutamento neste canal.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(
        canal_staff="Canal privado que receberá as candidaturas (opcional após configurar)"
    )
    async def painel(
        self,
        interaction: discord.Interaction,
        canal_staff: discord.TextChannel | None = None,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Este comando só pode ser usado dentro de um servidor.",
                ephemeral=True,
            )
            return
        if not isinstance(interaction.user, discord.Member) or not (
            interaction.user.guild_permissions.manage_guild
        ):
            await interaction.response.send_message(
                "Apenas membros com permissão de gerenciar o servidor podem publicar o painel.",
                ephemeral=True,
            )
            return
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message(
                "Use `/painel` em um canal de texto para publicar o recrutamento.",
                ephemeral=True,
            )
            return

        bot_member = interaction.guild.me
        panel_permissions = interaction.channel.permissions_for(bot_member)
        if not panel_permissions.send_messages or not panel_permissions.embed_links:
            await interaction.response.send_message(
                "O bot precisa poder enviar mensagens e embeds neste canal.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            staff_channel = await resolve_staff_channel(
                interaction.guild,
                self.bot,
                canal_staff.id if canal_staff else None,
            )
            validate_staff_channel(staff_channel, interaction.guild, bot_member)
            database.set_staff_channel(interaction.guild.id, staff_channel.id)
            await interaction.channel.send(
                embed=recruitment_panel_embed(),
                view=RecruitmentPanelView(),
            )
        except ChannelConfigurationError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return
        except discord.Forbidden:
            await interaction.followup.send(
                "Não consegui publicar o painel. Confira as permissões do bot neste canal.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            logger.exception("Falha ao publicar o painel de recrutamento.")
            await interaction.followup.send(
                "O Discord não aceitou a publicação. Tente novamente em instantes.",
                ephemeral=True,
            )
            return

        await interaction.followup.send(
            f"Painel publicado. As candidaturas serão encaminhadas para "
            f"{staff_channel.mention}.",
            ephemeral=True,
        )
