import asyncio
import logging
import re
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from . import database
from .admin_panel import AdminConfigPanelView, admin_panel_embed
from .audit import flush_pending_audit_events, publish_audit_event
from .channels import (
    ChannelConfigurationError,
    resolve_guild_text_channel,
    resolve_staff_channel,
    validate_channel_separation,
    validate_logs_channel,
    validate_registration_channel,
    validate_staff_channel,
)
from .config import Settings
from .history import HistoryPaginationView, history_embed
from .interviews import InterviewResultView, ScheduleInterviewView
from .permissions import is_authorized_for_action
from .views import RecruitmentPanelView, ReviewView, recruitment_panel_embed


logger = logging.getLogger(__name__)


class RecruitmentBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.settings = settings
        self._nickname_backfill_started = False
        self._pending_log_flush_task: asyncio.Task | None = None

    async def setup_hook(self) -> None:
        database.initialize()
        self.add_view(RecruitmentPanelView())
        self.add_view(ReviewView())
        self.add_view(InterviewResultView())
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
        if not self._nickname_backfill_started:
            self._nickname_backfill_started = True
            asyncio.create_task(self._backfill_legacy_nicknames())
        if (
            self._pending_log_flush_task is None
            or self._pending_log_flush_task.done()
        ):
            self._pending_log_flush_task = asyncio.create_task(
                self._flush_configured_logs()
            )

    async def _flush_configured_logs(self) -> None:
        for guild in self.guilds:
            if database.get_logs_channel(guild.id) is None:
                continue
            published, pending = await flush_pending_audit_events(self, guild.id)
            if published:
                logger.info(
                    "Publicados %s eventos pendentes no canal de logs.",
                    published,
                )
            if pending:
                logger.warning(
                    "Ainda há eventos administrativos pendentes de publicação."
                )

    async def _backfill_legacy_nicknames(self) -> None:
        for application in database.get_applications_missing_nickname():
            guild = self.get_guild(application["guild_id"])
            if guild is None or application["staff_message_id"] is None:
                continue

            channel = guild.get_channel(application["staff_channel_id"])
            if channel is None:
                try:
                    channel = await guild.fetch_channel(application["staff_channel_id"])
                except discord.HTTPException:
                    continue
            if not isinstance(channel, discord.TextChannel):
                continue

            bot_member = guild.me
            if (
                bot_member is None
                or not channel.permissions_for(bot_member).read_message_history
            ):
                continue
            try:
                message = await channel.fetch_message(application["staff_message_id"])
            except discord.HTTPException:
                continue

            for embed in message.embeds:
                nickname_field = next(
                    (
                        field.value
                        for field in embed.fields
                        if field.name.casefold() == "nickname"
                    ),
                    None,
                )
                if nickname_field:
                    nickname = re.sub(r"\\([*_~|`>])", r"\1", nickname_field).strip()
                    database.set_application_nickname(
                        application["id"],
                        nickname,
                    )
                    break


class RecruitmentCommands(commands.Cog):
    config = app_commands.Group(
        name="config",
        description="Configura os canais, categorias e cargos do H4RD.",
    )

    def __init__(self, bot: RecruitmentBot) -> None:
        self.bot = bot

    async def _has_manage_server(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Este comando só pode ser usado dentro de um servidor.",
                ephemeral=True,
            )
            return False
        if not isinstance(interaction.user, discord.Member) or not (
            interaction.user.guild_permissions.manage_guild
        ):
            await interaction.response.send_message(
                "Apenas membros com permissão de gerenciar o servidor podem alterar essa configuração.",
                ephemeral=True,
            )
            return False
        return True

    async def _require_staff(
        self,
        interaction: discord.Interaction,
        capability: str,
    ) -> bool:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Este comando só pode ser usado dentro de um servidor.",
                ephemeral=True,
            )
            return False
        try:
            staff_channel = await resolve_staff_channel(interaction.guild, self.bot)
        except ChannelConfigurationError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return False
        if not is_authorized_for_action(
            interaction.user,
            capability,
            channel=staff_channel,
            legacy_staff_fallback=True,
        ):
            await interaction.response.send_message(
                "Seu cargo não está autorizado a consultar esses dados ou você não "
                "tem acesso ao canal privado da staff.",
                ephemeral=True,
            )
            return False
        return True

    def _assert_channels_are_separate(
        self,
        guild_id: int,
        target_channel_id: int,
        target_name: str,
    ) -> None:
        target_setting = {
            "inscrições": "registration",
            "staff": "staff",
            "logs": "logs",
        }.get(target_name, target_name)
        settings = database.get_admin_channel_settings(guild_id)
        other_ids = [
            settings[key]
            for key in (
                "registration",
                "staff",
                "results",
                "logs",
                "punishments",
                "punishment_removals",
            )
            if key != target_setting
        ]
        if target_setting != "staff" and settings["staff"] is None:
            other_ids.append(self.bot.settings.staff_channel_id)
        validate_channel_separation(target_channel_id, other_ids)

    def _audit_delivery_note(self, guild_id: int, delivered: bool) -> str:
        if not delivered and database.get_logs_channel(guild_id) is not None:
            return (
                " A alteração ficou salva e será tentada novamente, mas não chegou "
                "ao canal de logs; confira as permissões do bot."
            )
        return ""

    @config.command(
        name="painel",
        description="Abre o painel de configuração administrativa do H4RD.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def config_painel(self, interaction: discord.Interaction) -> None:
        if not await self._has_manage_server(interaction):
            return
        if interaction.guild is None:
            return
        await interaction.response.send_message(
            embed=admin_panel_embed(
                interaction.guild.id,
                staff_fallback_id=self.bot.settings.staff_channel_id,
            ),
            view=AdminConfigPanelView(
                self.bot,
                interaction.guild.id,
                interaction.user.id,
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="painel",
        description="Publica o painel no canal de inscrições configurado.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(
        canal_staff="Compatibilidade: canal privado da staff (opcional após configurar)"
    )
    async def painel(
        self,
        interaction: discord.Interaction,
        canal_staff: discord.TextChannel | None = None,
    ) -> None:
        if not await self._has_manage_server(interaction):
            return
        if interaction.guild is None or not isinstance(
            interaction.channel, discord.TextChannel
        ):
            await interaction.response.send_message(
                "Use `/painel` em um canal de texto.",
                ephemeral=True,
            )
            return

        bot_member = interaction.guild.me
        if bot_member is None:
            await interaction.response.send_message(
                "O bot não conseguiu confirmar as permissões no servidor.",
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
            registration_channel_id = database.get_channel_settings(
                interaction.guild.id
            )["registration_channel_id"]
            if registration_channel_id is None:
                registration_channel = interaction.channel
            else:
                registration_channel = await resolve_guild_text_channel(
                    interaction.guild,
                    self.bot,
                    registration_channel_id,
                    "público de inscrições",
                )
            validate_registration_channel(
                registration_channel,
                interaction.guild,
                bot_member,
            )
            self._assert_channels_are_separate(
                interaction.guild.id,
                registration_channel.id,
                "inscrições",
            )
            staff_event_id = database.set_staff_channel(
                interaction.guild.id,
                staff_channel.id,
                interaction.user.id,
            )
            logs_delivered = await publish_audit_event(self.bot, staff_event_id)
            await registration_channel.send(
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
            f"Painel publicado em {registration_channel.mention}. As candidaturas "
            f"serão encaminhadas para {staff_channel.mention}."
            f"{self._audit_delivery_note(interaction.guild.id, logs_delivered)}",
            ephemeral=True,
        )

    @app_commands.command(
        name="configurar_inscricoes",
        description="Escolhe o canal público para o painel de recrutamento.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(canal="Canal público onde os candidatos farão inscrição")
    async def configurar_inscricoes(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel,
    ) -> None:
        if not await self._has_manage_server(interaction):
            return
        if interaction.guild is None:
            return
        bot_member = interaction.guild.me
        try:
            validate_registration_channel(canal, interaction.guild, bot_member)
            self._assert_channels_are_separate(
                interaction.guild.id,
                canal.id,
                "inscrições",
            )
        except ChannelConfigurationError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        event_id = database.set_registration_channel(
            interaction.guild.id,
            canal.id,
            interaction.user.id,
        )
        logs_delivered = await publish_audit_event(self.bot, event_id)
        await interaction.followup.send(
            f"Canal público de inscrições configurado: {canal.mention}. "
            f"Use `/painel` para publicar o formulário."
            f"{self._audit_delivery_note(interaction.guild.id, logs_delivered)}",
            ephemeral=True,
        )

    @app_commands.command(
        name="configurar_staff",
        description="Escolhe o canal privado que receberá as candidaturas.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(canal="Canal privado de candidaturas da staff")
    async def configurar_staff(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel,
    ) -> None:
        if not await self._has_manage_server(interaction):
            return
        if interaction.guild is None:
            return
        bot_member = interaction.guild.me
        try:
            validate_staff_channel(canal, interaction.guild, bot_member)
            self._assert_channels_are_separate(
                interaction.guild.id,
                canal.id,
                "staff",
            )
        except ChannelConfigurationError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        event_id = database.set_staff_channel(
            interaction.guild.id,
            canal.id,
            interaction.user.id,
        )
        logs_delivered = await publish_audit_event(self.bot, event_id)
        await interaction.followup.send(
            f"Canal privado da staff configurado: {canal.mention}."
            f"{self._audit_delivery_note(interaction.guild.id, logs_delivered)}",
            ephemeral=True,
        )

    @app_commands.command(
        name="configurar_logs",
        description="Escolhe o canal privado para logs administrativos.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(canal="Canal privado de logs administrativos")
    async def configurar_logs(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel,
    ) -> None:
        if not await self._has_manage_server(interaction):
            return
        if interaction.guild is None:
            return
        bot_member = interaction.guild.me
        try:
            validate_logs_channel(canal, interaction.guild, bot_member)
            self._assert_channels_are_separate(
                interaction.guild.id,
                canal.id,
                "logs",
            )
        except ChannelConfigurationError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        database.set_logs_channel(
            interaction.guild.id,
            canal.id,
            interaction.user.id,
        )
        published, pending = await flush_pending_audit_events(
            self.bot,
            interaction.guild.id,
        )
        status_message = f"Canal privado de logs configurado: {canal.mention}."
        if pending:
            status_message += (
                " Há eventos salvos que não puderam ser publicados; confira as "
                "permissões do bot nesse canal."
            )
        elif published:
            status_message += f" Publiquei {published} evento(s) pendente(s)."
        await interaction.followup.send(
            status_message,
            ephemeral=True,
        )

    @app_commands.command(
        name="estatisticas",
        description="Mostra o total de candidaturas por status.",
    )
    @app_commands.guild_only()
    async def estatisticas(self, interaction: discord.Interaction) -> None:
        if not await self._require_staff(
            interaction,
            "candidate_statistics_view",
        ):
            return
        if interaction.guild is None:
            return
        counts = database.get_statistics(interaction.guild.id)
        embed = discord.Embed(
            title="Estatísticas de recrutamento",
            color=discord.Color.from_rgb(126, 87, 194),
        )
        embed.add_field(name="Total de inscrições", value=str(counts["total"]), inline=True)
        embed.add_field(name="Aprovados", value=str(counts["approved"]), inline=True)
        embed.add_field(name="Reprovados", value=str(counts["rejected"]), inline=True)
        embed.add_field(name="Pendentes", value=str(counts["pending"]), inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name="buscar_candidato",
        description="Pesquisa inscrições pelo nickname ou ID do Discord.",
    )
    @app_commands.guild_only()
    @app_commands.describe(consulta="Nickname ou ID numérico do candidato")
    async def buscar_candidato(
        self,
        interaction: discord.Interaction,
        consulta: app_commands.Range[str, 1, 100],
    ) -> None:
        if not await self._require_staff(interaction, "candidate_history_view"):
            return
        if interaction.guild is None:
            return

        candidate_ids = database.search_candidates(
            interaction.guild.id,
            consulta,
        )
        if not candidate_ids:
            await interaction.response.send_message(
                "Não encontrei candidaturas com esse nickname ou ID.",
                ephemeral=True,
            )
            return
        if len(candidate_ids) > 1:
            embed = discord.Embed(
                title="Mais de um candidato encontrado",
                description=(
                    "Pesquise novamente usando o ID do Discord para abrir o "
                    "histórico correto."
                ),
                color=discord.Color.from_rgb(126, 87, 194),
            )
            for candidate_id in candidate_ids[:10]:
                applications = database.get_candidate_applications(
                    interaction.guild.id,
                    candidate_id,
                )
                nickname = (
                    applications[0]["nickname"]
                    if applications and applications[0]["nickname"]
                    else "Nickname indisponível"
                )
                embed.add_field(
                    name=discord.utils.escape_mentions(nickname)[:128],
                    value=f"ID `{candidate_id}`",
                    inline=True,
                )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        candidate_id = candidate_ids[0]
        applications = database.get_candidate_applications(
            interaction.guild.id,
            candidate_id,
        )
        interviews = database.get_candidate_interviews(
            interaction.guild.id,
            candidate_id,
        )
        events = database.get_history_events(
            interaction.guild.id,
            candidate_user_id=candidate_id,
            limit=8,
        )
        nickname = next(
            (row["nickname"] for row in applications if row["nickname"]),
            "Nickname indisponível",
        )
        safe_nickname = discord.utils.escape_mentions(
            discord.utils.escape_markdown(nickname)
        )
        status_labels = {
            "pending": "🟡 PENDENTE",
            "approved": "✅ APROVADA",
            "rejected": "❌ REPROVADA",
        }
        embed = discord.Embed(
            title=f"Candidato: {safe_nickname[:200]}",
            description=f"**ID do Discord:** `{candidate_id}`",
            color=discord.Color.from_rgb(126, 87, 194),
        )
        for application in applications[:5]:
            created_at = int(
                datetime.fromisoformat(application["created_at"]).timestamp()
            )
            decision = ""
            if application["decided_at"]:
                decision_time = int(
                    datetime.fromisoformat(application["decided_at"]).timestamp()
                )
                decision = (
                    f"\n**Decisão:** <t:{decision_time}:F> · "
                    f"responsável <@{application['decided_by']}>"
                )
            embed.add_field(
                name=f"Inscrição #{application['id']}",
                value=(
                    f"**Status:** {status_labels[application['status']]}\n"
                    f"**Enviada:** <t:{created_at}:F>{decision}"
                ),
                inline=False,
            )
        for interview in interviews[:3]:
            scheduled_time = int(
                datetime.fromisoformat(interview["scheduled_at_utc"]).timestamp()
            )
            outcome = (
                f"\n**Resultado:** "
                f"{discord.utils.escape_mentions(discord.utils.escape_markdown(interview['result']))[:500]}"
                if interview["result"]
                else ""
            )
            embed.add_field(
                name=f"Entrevista #{interview['id']}",
                value=(
                    f"**Data:** <t:{scheduled_time}:F> "
                    f"(fuso informado {interview['scheduled_offset']})\n"
                    f"**Status:** {interview['status']}{outcome}"
                ),
                inline=False,
            )
        if events:
            recent_events = [
                (
                    f"{event['event_type'].replace('_', ' ')} — "
                    f"<t:{int(datetime.fromisoformat(event['occurred_at']).timestamp())}:F>"
                )
                for event in events[:5]
            ]
            embed.add_field(
                name="Histórico recente",
                value="\n".join(recent_events)[:1024],
                inline=False,
            )

        view = None
        if applications:
            view = ScheduleInterviewView(
                application_id=applications[0]["id"],
                candidate_user_id=candidate_id,
                nickname=nickname,
                owner_id=interaction.user.id,
            )
        await interaction.response.send_message(
            embed=embed,
            view=view,
            ephemeral=True,
        )

    @app_commands.command(
        name="historico",
        description="Mostra decisões e entrevistas registradas.",
    )
    @app_commands.guild_only()
    @app_commands.describe(limite="Quantidade máxima de eventos para consultar")
    async def historico(
        self,
        interaction: discord.Interaction,
        limite: app_commands.Range[int, 1, 100] = 40,
    ) -> None:
        if not await self._require_staff(interaction, "candidate_history_view"):
            return
        if interaction.guild is None:
            return
        events = database.get_history_events(
            interaction.guild.id,
            limit=limite,
        )
        await interaction.response.send_message(
            embed=history_embed(events),
            view=HistoryPaginationView(
                owner_id=interaction.user.id,
                events=events,
            ),
            ephemeral=True,
        )
