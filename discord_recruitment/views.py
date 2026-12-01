import logging
import time
from typing import Any

import discord

from . import database
from .audit import publish_audit_event
from .channels import ChannelConfigurationError, resolve_staff_channel
from .permissions import is_authorized_for_action


logger = logging.getLogger(__name__)
DRAFT_TTL_SECONDS = 10 * 60
DraftKey = tuple[int, int]
DRAFTS: dict[DraftKey, tuple[float, dict[str, str]]] = {}

STATUS_LABELS = {
    "pending": "🟡 PENDENTE",
    "approved": "✅ APROVADA",
    "rejected": "❌ REPROVADA",
}
PURPLE = discord.Color.from_rgb(126, 87, 194)


def _safe_text(value: str, limit: int = 1024) -> str:
    cleaned = discord.utils.escape_mentions(discord.utils.escape_markdown(value.strip()))
    return cleaned[:limit] or "Não informado"


def recruitment_panel_embed() -> discord.Embed:
    embed = discord.Embed(
        title="Faça parte da equipe",
        description=(
            "Estamos recebendo novas candidaturas. Clique no botão abaixo e "
            "conte um pouco sobre você. A inscrição é privada e será analisada "
            "pela equipe de staff."
        ),
        color=PURPLE,
    )
    embed.add_field(
        name="O que você vai informar",
        value=(
            "Nickname, nome no Discord, idade, plataforma/função, "
            "disponibilidade e motivo para entrar."
        ),
        inline=False,
    )
    embed.set_footer(text="O formulário abre em duas etapas rápidas.")
    return embed


def application_embed(application_id: int, values: dict[str, Any]) -> discord.Embed:
    embed = discord.Embed(
        title="Nova candidatura",
        description=f"**Status:** {STATUS_LABELS[values.get('status', 'pending')]}",
        color=PURPLE,
    )
    embed.add_field(name="Nickname", value=_safe_text(values["nickname"], 128), inline=True)
    embed.add_field(
        name="Nome no Discord",
        value=_safe_text(values["discord_name"], 128),
        inline=True,
    )
    embed.add_field(name="Idade", value=_safe_text(values["age"], 32), inline=True)
    embed.add_field(
        name="Plataforma / função",
        value=_safe_text(values["platform_role"], 256),
        inline=True,
    )
    embed.add_field(
        name="Disponibilidade",
        value=_safe_text(values["availability"], 256),
        inline=True,
    )
    embed.add_field(
        name="Motivo para entrar",
        value=_safe_text(values["reason"], 1024),
        inline=False,
    )
    embed.add_field(
        name="Conta candidata",
        value=f"`{values['candidate_user_id']}`",
        inline=False,
    )
    embed.set_footer(text=f"Candidatura #{application_id}")
    return embed


class RecruitmentPanelView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Fazer inscrição",
        style=discord.ButtonStyle.success,
        emoji="📝",
        custom_id="recruitment:open-form",
    )
    async def open_form(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Use o formulário dentro do servidor.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(ApplicationDetailsModal(interaction.guild.id))


class ApplicationDetailsModal(discord.ui.Modal):
    def __init__(self, guild_id: int) -> None:
        super().__init__(title="Inscrição — etapa 1 de 2")
        self.guild_id = guild_id

        self.nickname = discord.ui.TextInput(
            label="Nickname",
            placeholder="Como você será conhecido no servidor?",
            max_length=32,
        )
        self.discord_name = discord.ui.TextInput(
            label="Nome no Discord",
            placeholder="Seu nome de exibição no Discord",
            max_length=100,
        )
        self.age = discord.ui.TextInput(
            label="Idade",
            placeholder="Sua idade em anos",
            max_length=3,
        )
        self.platform_role = discord.ui.TextInput(
            label="Plataforma / função",
            placeholder="Ex.: PC, console, moderador, suporte",
            max_length=100,
        )
        self.availability = discord.ui.TextInput(
            label="Disponibilidade",
            placeholder="Dias e horários em que costuma estar disponível",
            max_length=150,
        )

        self.add_item(self.nickname)
        self.add_item(self.discord_name)
        self.add_item(self.age)
        self.add_item(self.platform_role)
        self.add_item(self.availability)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.guild.id != self.guild_id:
            await interaction.response.send_message(
                "Não consegui confirmar o servidor desta inscrição.",
                ephemeral=True,
            )
            return

        age_value = self.age.value.strip()
        if not age_value.isdecimal() or not 1 <= int(age_value) <= 120:
            await interaction.response.send_message(
                "Informe uma idade válida entre 1 e 120.",
                ephemeral=True,
            )
            return

        values = {
            "nickname": self.nickname.value.strip(),
            "discord_name": self.discord_name.value.strip(),
            "age": age_value,
            "platform_role": self.platform_role.value.strip(),
            "availability": self.availability.value.strip(),
        }
        key = (self.guild_id, interaction.user.id)
        DRAFTS[key] = (time.monotonic(), values)
        await interaction.response.send_message(
            "Primeira etapa salva. Clique abaixo para informar o motivo da inscrição.",
            view=ContinueApplicationView(self.guild_id, interaction.user.id),
            ephemeral=True,
        )


class ContinueApplicationView(discord.ui.View):
    def __init__(self, guild_id: int, owner_id: int) -> None:
        super().__init__(timeout=DRAFT_TTL_SECONDS)
        self.guild_id = guild_id
        self.owner_id = owner_id

    @discord.ui.button(
        label="Continuar inscrição",
        style=discord.ButtonStyle.primary,
        custom_id="recruitment:continue-form",
    )
    async def continue_form(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Este formulário pertence a outra pessoa.",
                ephemeral=True,
            )
            return

        draft = DRAFTS.get((self.guild_id, self.owner_id))
        if draft is None or time.monotonic() - draft[0] > DRAFT_TTL_SECONDS:
            DRAFTS.pop((self.guild_id, self.owner_id), None)
            await interaction.response.send_message(
                "Esta etapa expirou. Clique em Fazer inscrição para começar novamente.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            ApplicationReasonModal(self.guild_id, self.owner_id)
        )


class ApplicationReasonModal(discord.ui.Modal):
    def __init__(self, guild_id: int, owner_id: int) -> None:
        super().__init__(title="Inscrição — etapa 2 de 2")
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.reason = discord.ui.TextInput(
            label="Motivo para entrar",
            placeholder="Por que você quer fazer parte da equipe?",
            style=discord.TextStyle.paragraph,
            max_length=1000,
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.owner_id or interaction.guild is None:
            await interaction.response.send_message(
                "Não consegui confirmar os dados desta inscrição.",
                ephemeral=True,
            )
            return

        key = (self.guild_id, self.owner_id)
        draft = DRAFTS.get(key)
        if (
            interaction.guild.id != self.guild_id
            or draft is None
            or time.monotonic() - draft[0] > DRAFT_TTL_SECONDS
        ):
            DRAFTS.pop(key, None)
            await interaction.response.send_message(
                "Esta inscrição expirou. Clique em Fazer inscrição para começar novamente.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        values = {**draft[1], "reason": self.reason.value.strip()}
        try:
            staff_channel = await resolve_staff_channel(
                interaction.guild,
                interaction.client,
            )
        except ChannelConfigurationError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return

        application_id, event_id = database.create_application(
            interaction.guild.id,
            self.owner_id,
            staff_channel.id,
            values["nickname"],
        )
        values["candidate_user_id"] = self.owner_id

        try:
            message = await staff_channel.send(
                embed=application_embed(application_id, values),
                view=ReviewView(),
            )
            database.link_staff_message(application_id, message.id)
        except discord.Forbidden:
            database.delete_application(application_id)
            logger.warning(
                "Sem permissão para publicar candidatura no canal %s.",
                staff_channel.id,
            )
            await interaction.followup.send(
                "Não consegui enviar sua inscrição. Avise a staff para conferir "
                "as permissões do bot.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            database.delete_application(application_id)
            logger.exception("Falha ao publicar uma candidatura no canal da staff.")
            await interaction.followup.send(
                "O Discord não aceitou o envio agora. Tente novamente em instantes.",
                ephemeral=True,
            )
            return

        logs_delivered = await publish_audit_event(interaction.client, event_id)
        if not logs_delivered and database.get_logs_channel(interaction.guild.id):
            logger.warning(
                "A nova candidatura foi salva, mas o evento aguarda publicação no canal de logs."
            )
        DRAFTS.pop(key, None)
        await interaction.followup.send(
            "Inscrição enviada com sucesso. A staff vai analisar e avisará você por "
            "mensagem privada.",
            ephemeral=True,
        )


class ReviewView(discord.ui.View):
    def __init__(self, *, disabled: bool = False) -> None:
        super().__init__(timeout=None)
        if disabled:
            for item in self.children:
                if isinstance(item, discord.ui.Button):
                    item.disabled = True

    @discord.ui.button(
        label="✅ APROVAR",
        style=discord.ButtonStyle.success,
        custom_id="recruitment:approve",
    )
    async def approve(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._decide(interaction, "approved")

    @discord.ui.button(
        label="❌ REPROVAR",
        style=discord.ButtonStyle.danger,
        custom_id="recruitment:reject",
    )
    async def reject(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._decide(interaction, "rejected")

    async def _decide(
        self,
        interaction: discord.Interaction,
        new_status: str,
    ) -> None:
        if interaction.guild is None or interaction.message is None:
            await interaction.response.send_message(
                "Esta ação só pode ser usada no canal da staff.",
                ephemeral=True,
            )
            return

        channel = interaction.channel
        capability = (
            "application_approve"
            if new_status == "approved"
            else "application_reject"
        )
        if (
            channel is None
            or not isinstance(interaction.user, discord.Member)
            or not is_authorized_for_action(
                interaction.user,
                capability,
                channel=channel,
                legacy_staff_fallback=True,
            )
        ):
            await interaction.response.send_message(
                "Seu cargo não está autorizado a tomar esta decisão ou você não tem "
                "acesso ao canal da staff.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        application, changed, event_id = database.decide_application(
            interaction.message.id,
            new_status,
            interaction.user.id,
        )
        if application is None:
            await interaction.followup.send(
                "Não encontrei esta candidatura no registro local.",
                ephemeral=True,
            )
            return
        if not changed:
            await interaction.followup.send(
                f"Esta candidatura já foi analisada: "
                f"{STATUS_LABELS.get(application['status'], application['status'])}.",
                ephemeral=True,
            )
            return

        if interaction.message.embeds:
            updated_embed = discord.Embed.from_dict(
                interaction.message.embeds[0].to_dict()
            )
            updated_embed.description = (
                f"**Status:** {STATUS_LABELS[new_status]}\n"
                f"**Analisado por:** {discord.utils.escape_mentions(interaction.user.display_name)}"
            )
            try:
                await interaction.message.edit(
                    embed=updated_embed,
                    view=ReviewView(disabled=True),
                )
            except discord.HTTPException:
                logger.exception(
                    "Não foi possível atualizar a mensagem da candidatura #%s.",
                    application["id"],
                )

        logs_delivered = await publish_audit_event(interaction.client, event_id)
        dm_sent = await self._notify_candidate(interaction, application, new_status)
        result_text = (
            f"Candidatura #{application['id']} marcada como "
            f"{STATUS_LABELS[new_status]}."
        )
        if dm_sent:
            result_text += " O candidato foi avisado por mensagem privada."
        else:
            result_text += (
                " Não consegui enviar a mensagem privada; o candidato pode ter "
                "bloqueado DMs do servidor."
            )
        if not logs_delivered and database.get_logs_channel(application["guild_id"]):
            result_text += (
                " A decisão foi salva e será reenviada ao canal de logs; "
                "confira as permissões do bot."
            )
        await interaction.followup.send(result_text, ephemeral=True)

    @staticmethod
    async def _notify_candidate(
        interaction: discord.Interaction,
        application: dict[str, Any],
        status: str,
    ) -> bool:
        candidate_message = {
            "approved": (
                "Sua candidatura foi **aprovada**. A staff entrará em contato "
                "com os próximos passos."
            ),
            "rejected": (
                "Sua candidatura foi **reprovada** desta vez. Agradecemos seu "
                "interesse em fazer parte da equipe."
            ),
        }[status]
        embed = discord.Embed(
            title="Resultado da candidatura",
            description=candidate_message,
            color=discord.Color.green()
            if status == "approved"
            else discord.Color.red(),
        )
        embed.set_footer(text=f"Candidatura #{application['id']}")

        try:
            candidate = await interaction.client.fetch_user(
                application["candidate_user_id"]
            )
            await candidate.send(embed=embed)
            return True
        except (discord.Forbidden, discord.HTTPException):
            logger.info(
                "Não foi possível enviar o resultado por DM para o usuário %s.",
                application["candidate_user_id"],
            )
            return False
