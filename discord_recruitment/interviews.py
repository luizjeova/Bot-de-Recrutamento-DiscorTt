import logging
from datetime import datetime, timezone

import discord

from . import database
from .audit import publish_audit_event
from .channels import ChannelConfigurationError, resolve_staff_channel


logger = logging.getLogger(__name__)


def _staff_can_view(channel: discord.abc.GuildChannel, user: discord.abc.User) -> bool:
    try:
        return channel.permissions_for(user).view_channel
    except (AttributeError, TypeError):
        return False


def _interview_embed(
    interview_id: int,
    application_id: int,
    nickname: str | None,
    candidate_user_id: int,
    scheduled_at_utc: str,
    offset: str,
) -> discord.Embed:
    timestamp = int(datetime.fromisoformat(scheduled_at_utc).timestamp())
    embed = discord.Embed(
        title=f"Entrevista #{interview_id}",
        description=(
            f"**Status:** 🟡 AGENDADA\n"
            f"**Candidatura:** #{application_id}\n"
            f"**Data e hora:** <t:{timestamp}:F> "
            f"(fuso informado: `{offset}`)"
        ),
        color=discord.Color.from_rgb(126, 87, 194),
    )
    embed.add_field(
        name="Nickname",
        value=discord.utils.escape_mentions(nickname or "Não disponível"),
        inline=True,
    )
    embed.add_field(name="ID do candidato", value=f"`{candidate_user_id}`", inline=True)
    embed.set_footer(text="A staff pode registrar o resultado nesta mensagem.")
    return embed


class ScheduleInterviewView(discord.ui.View):
    def __init__(
        self,
        *,
        application_id: int,
        candidate_user_id: int,
        nickname: str | None,
        owner_id: int,
    ) -> None:
        super().__init__(timeout=300)
        self.application_id = application_id
        self.candidate_user_id = candidate_user_id
        self.nickname = nickname
        self.owner_id = owner_id

    @discord.ui.button(
        label="Agendar entrevista",
        style=discord.ButtonStyle.primary,
        custom_id="recruitment:interview:schedule",
    )
    async def schedule(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Esta busca pertence a outro membro da staff.",
                ephemeral=True,
            )
            return
        if interaction.guild is None:
            await interaction.response.send_message(
                "Agende a entrevista a partir do servidor.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(
            ScheduleInterviewModal(
                application_id=self.application_id,
                candidate_user_id=self.candidate_user_id,
                nickname=self.nickname,
                owner_id=self.owner_id,
                guild_id=interaction.guild.id,
            )
        )


class ScheduleInterviewModal(discord.ui.Modal):
    def __init__(
        self,
        *,
        application_id: int,
        candidate_user_id: int,
        nickname: str | None,
        owner_id: int,
        guild_id: int,
    ) -> None:
        super().__init__(title="Agendar entrevista")
        self.application_id = application_id
        self.candidate_user_id = candidate_user_id
        self.nickname = nickname
        self.owner_id = owner_id
        self.guild_id = guild_id
        self.date_time = discord.ui.TextInput(
            label="Data e hora com fuso",
            placeholder="Ex.: 2026-12-05T19:30:00-04:00",
            max_length=40,
        )
        self.add_item(self.date_time)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if (
            interaction.guild is None
            or interaction.guild.id != self.guild_id
            or interaction.user.id != self.owner_id
        ):
            await interaction.response.send_message(
                "Não consegui confirmar o servidor ou o responsável pela entrevista.",
                ephemeral=True,
            )
            return

        try:
            local_time = datetime.fromisoformat(self.date_time.value.strip())
        except ValueError:
            await interaction.response.send_message(
                "Use o formato ISO 8601 e inclua o fuso, por exemplo "
                "`2026-12-05T19:30:00-04:00`.",
                ephemeral=True,
            )
            return
        if local_time.tzinfo is None or local_time.utcoffset() is None:
            await interaction.response.send_message(
                "Inclua o fuso horário no final da data e hora, como `-04:00`.",
                ephemeral=True,
            )
            return

        utc_time = local_time.astimezone(timezone.utc)
        if utc_time <= datetime.now(timezone.utc):
            await interaction.response.send_message(
                "Escolha uma data e horário no futuro.",
                ephemeral=True,
            )
            return

        applications = database.get_candidate_applications(
            interaction.guild.id,
            self.candidate_user_id,
        )
        application = next(
            (row for row in applications if row["id"] == self.application_id),
            None,
        )
        if application is None:
            await interaction.response.send_message(
                "Não encontrei essa candidatura neste servidor.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            staff_channel = await resolve_staff_channel(
                interaction.guild,
                interaction.client,
            )
        except ChannelConfigurationError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return
        if not _staff_can_view(staff_channel, interaction.user):
            await interaction.followup.send(
                "Somente a staff com acesso ao canal privado pode agendar entrevistas.",
                ephemeral=True,
            )
            return

        offset = local_time.strftime("%z")
        if len(offset) == 5:
            offset = f"{offset[:3]}:{offset[3:]}"
        scheduled_at_utc = utc_time.isoformat(timespec="seconds")
        interview_id, event_id = database.create_interview(
            guild_id=interaction.guild.id,
            application_id=self.application_id,
            candidate_user_id=self.candidate_user_id,
            nickname=application["nickname"] or self.nickname,
            scheduled_at_utc=scheduled_at_utc,
            scheduled_offset=offset,
            staff_channel_id=staff_channel.id,
            scheduled_by=interaction.user.id,
        )

        try:
            message = await staff_channel.send(
                embed=_interview_embed(
                    interview_id,
                    self.application_id,
                    application["nickname"] or self.nickname,
                    self.candidate_user_id,
                    scheduled_at_utc,
                    offset,
                ),
                view=InterviewResultView(),
            )
            database.link_interview_message(interview_id, message.id)
        except discord.Forbidden:
            database.delete_interview(interview_id)
            await interaction.followup.send(
                "Não consegui publicar a entrevista no canal privado da staff. "
                "Confira as permissões do bot.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            database.delete_interview(interview_id)
            logger.exception("Falha ao publicar uma entrevista para a staff.")
            await interaction.followup.send(
                "O Discord não aceitou o agendamento. Tente novamente em instantes.",
                ephemeral=True,
            )
            return

        logs_delivered = await publish_audit_event(interaction.client, event_id)
        dm_sent = await self._notify_candidate(
            interaction,
            interview_id,
            scheduled_at_utc,
        )
        message = f"Entrevista #{interview_id} agendada e salva."
        message += (
            " O candidato recebeu uma mensagem privada."
            if dm_sent
            else " Não consegui enviar a DM; a entrevista continua salva."
        )
        if not logs_delivered and database.get_logs_channel(interaction.guild.id):
            message += (
                " O registro do log está salvo e será reenviado; confira as "
                "permissões do canal."
            )
        await interaction.followup.send(message, ephemeral=True)

    async def _notify_candidate(
        self,
        interaction: discord.Interaction,
        interview_id: int,
        scheduled_at_utc: str,
    ) -> bool:
        timestamp = int(datetime.fromisoformat(scheduled_at_utc).timestamp())
        embed = discord.Embed(
            title="Entrevista agendada",
            description=(
                f"Sua entrevista para a equipe H4RD foi marcada para "
                f"<t:{timestamp}:F> (<t:{timestamp}:R>). "
                "O horário será exibido no fuso local da sua conta do Discord."
            ),
            color=discord.Color.from_rgb(126, 87, 194),
        )
        embed.set_footer(text=f"Entrevista #{interview_id}")
        try:
            candidate = await interaction.client.fetch_user(self.candidate_user_id)
            await candidate.send(embed=embed)
            return True
        except (discord.Forbidden, discord.HTTPException):
            logger.info(
                "Não foi possível enviar por DM o agendamento ao candidato %s.",
                self.candidate_user_id,
            )
            return False


class InterviewResultView(discord.ui.View):
    def __init__(self, *, disabled: bool = False) -> None:
        super().__init__(timeout=None)
        if disabled:
            for item in self.children:
                if isinstance(item, discord.ui.Button):
                    item.disabled = True

    @discord.ui.button(
        label="Registrar resultado",
        style=discord.ButtonStyle.secondary,
        custom_id="recruitment:interview:result",
    )
    async def register_result(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.guild is None or interaction.message is None:
            await interaction.response.send_message(
                "Esta ação só pode ser usada no canal da staff.",
                ephemeral=True,
            )
            return
        channel = interaction.channel
        if channel is None or not _staff_can_view(channel, interaction.user):
            await interaction.response.send_message(
                "Somente a staff com acesso ao canal pode registrar o resultado.",
                ephemeral=True,
            )
            return

        interview = database.get_interview_by_message(interaction.message.id)
        if interview is None:
            await interaction.response.send_message(
                "Não encontrei este agendamento no banco de dados.",
                ephemeral=True,
            )
            return
        if interview["status"] != "scheduled":
            await interaction.response.send_message(
                "O resultado desta entrevista já foi registrado.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(
            InterviewResultModal(
                interview_id=interview["id"],
                message_id=interaction.message.id,
                guild_id=interaction.guild.id,
            )
        )


class InterviewResultModal(discord.ui.Modal):
    def __init__(
        self,
        *,
        interview_id: int,
        message_id: int,
        guild_id: int,
    ) -> None:
        super().__init__(title="Registrar resultado da entrevista")
        self.interview_id = interview_id
        self.message_id = message_id
        self.guild_id = guild_id
        self.result = discord.ui.TextInput(
            label="Resultado",
            placeholder="Resumo da decisão ou próximo passo",
            style=discord.TextStyle.paragraph,
            max_length=1000,
        )
        self.add_item(self.result)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.guild.id != self.guild_id:
            await interaction.response.send_message(
                "Não consegui confirmar o servidor desta entrevista.",
                ephemeral=True,
            )
            return
        channel = interaction.channel
        if channel is None or not _staff_can_view(channel, interaction.user):
            await interaction.response.send_message(
                "Somente a staff com acesso ao canal pode registrar o resultado.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        interview, changed, event_id = database.complete_interview(
            self.message_id,
            self.result.value,
            interaction.user.id,
        )
        if interview is None:
            await interaction.followup.send(
                "Não encontrei esse agendamento.",
                ephemeral=True,
            )
            return
        if not changed:
            await interaction.followup.send(
                "O resultado desta entrevista já foi registrado.",
                ephemeral=True,
            )
            return

        if interaction.message is not None and interaction.message.embeds:
            updated_embed = discord.Embed.from_dict(
                interaction.message.embeds[0].to_dict()
            )
            safe_result = discord.utils.escape_mentions(
                discord.utils.escape_markdown(self.result.value.strip())
            )
            updated_embed.description = (
                f"**Status:** ✅ RESULTADO REGISTRADO\n"
                f"**Resultado:** {safe_result[:1000]}\n"
                f"**Registrado por:** "
                f"{discord.utils.escape_mentions(interaction.user.display_name)}"
            )
            try:
                await interaction.message.edit(
                    embed=updated_embed,
                    view=InterviewResultView(disabled=True),
                )
            except discord.HTTPException:
                logger.exception(
                    "Não foi possível atualizar a mensagem da entrevista #%s.",
                    self.interview_id,
                )

        logs_delivered = await publish_audit_event(interaction.client, event_id)
        response_message = (
            f"Resultado da entrevista #{self.interview_id} salvo no histórico."
        )
        if not logs_delivered and database.get_logs_channel(interaction.guild.id):
            response_message += (
                " O log ficou salvo e será reenviado; confira as permissões do canal."
            )
        await interaction.followup.send(
            response_message,
            ephemeral=True,
        )
