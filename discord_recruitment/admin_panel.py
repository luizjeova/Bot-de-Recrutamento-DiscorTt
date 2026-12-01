from collections.abc import Sequence

import discord

from . import database
from .audit import publish_audit_event
from .channels import (
    ChannelConfigurationError,
    validate_admin_private_channel,
    validate_channel_separation,
    validate_private_category,
    validate_registration_channel,
    validate_results_channel,
    validate_staff_channel,
)


CHANNEL_SECTIONS = {
    "recruitment_channels": (
        "Canais de recrutamento",
        (
            "registration",
            "staff",
            "results",
        ),
    ),
    "log_channels": (
        "Canais de logs",
        (
            "logs",
            "punishments",
            "punishment_removals",
        ),
    ),
    "categories": (
        "Categorias",
        (
            "support_category",
            "proof_category",
        ),
    ),
}
CHANNEL_SELECT_LABELS = {
    "registration": "Canal público de inscrições",
    "staff": "Canal privado de análise da staff",
    "results": "Canal público de resultados",
    "logs": "Canal privado de logs",
    "punishments": "Canal privado de punições",
    "punishment_removals": "Canal privado de remoção de punições",
    "support_category": "Categoria privada de atendimento",
    "proof_category": "Categoria privada de provas",
}
ROLE_SECTIONS = {
    "review_roles": (
        "Cargos de recrutamento",
        (
            "application_approve",
            "application_reject",
            "staff_test_review",
            "pvp_test_review",
            "candidate_history_view",
            "candidate_statistics_view",
        ),
    ),
    "moderation_roles": (
        "Cargos de consulta de punições",
        ("punishment_history_view",),
    ),
    "temporary_roles": (
        "Cargos temporários",
        (
            "temporary_role_assign",
            "temporary_role_remove",
            "temporary_role_view",
        ),
    ),
    "vote_roles": (
        "Cargos de votações",
        (
            "staff_vote_create",
            "staff_vote_cast",
            "staff_vote_close",
            "staff_vote_results",
        ),
    ),
    "evaluation_roles": (
        "Cargos de avaliações",
        (
            "member_evaluate",
            "member_evaluation_view",
            "member_evaluation_remove",
            "member_evaluation_stats",
        ),
    ),
}
SECTION_LABELS = {
    **{key: value[0] for key, value in CHANNEL_SECTIONS.items()},
    **{key: value[0] for key, value in ROLE_SECTIONS.items()},
}
CHANNEL_KIND = {
    "registration": "public",
    "staff": "private",
    "results": "public",
    "logs": "private",
    "punishments": "private",
    "punishment_removals": "private",
    "support_category": "category",
    "proof_category": "category",
}
TEXT_CHANNEL_SETTINGS = (
    "registration",
    "staff",
    "results",
    "logs",
    "punishments",
    "punishment_removals",
)
ROLE_ACTIONS = {
    "add": "Adicionar os cargos selecionados",
    "remove": "Remover os cargos selecionados",
    "replace": "Substituir a lista completa",
}


def _channel_value(setting: str, channel_id: int | None) -> str:
    if channel_id is None:
        return "Não configurado"
    if CHANNEL_KIND[setting] == "category":
        return f"Categoria `{channel_id}`"
    return f"<#{channel_id}>"


def admin_panel_embed(
    guild_id: int,
    *,
    staff_fallback_id: int | None = None,
    notice: str | None = None,
) -> discord.Embed:
    settings = database.get_admin_channel_settings(guild_id)
    if settings["staff"] is None:
        settings["staff"] = staff_fallback_id
    embed = discord.Embed(
        title="Painel de configuração H4RD",
        description=(
            "Escolha uma seção no menu. Cada alteração é salva no SQLite "
            "imediatamente e registrada no histórico administrativo."
        ),
        color=discord.Color.from_rgb(126, 87, 194),
    )
    for setting, label in database.ADMIN_CHANNEL_LABELS.items():
        embed.add_field(
            name=label,
            value=_channel_value(setting, settings.get(setting)),
            inline=True,
        )
    if notice:
        embed.add_field(name="Última alteração", value=notice[:1024], inline=False)
    embed.set_footer(text="Somente quem abriu este painel pode usá-lo.")
    return embed


class AdminConfigPanelView(discord.ui.View):
    def __init__(self, bot: discord.Client, guild_id: int, owner_id: int) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.add_item(ConfigSectionSelect())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.user.id != self.owner_id
            or interaction.guild is None
            or interaction.guild.id != self.guild_id
        ):
            await interaction.response.send_message(
                "Este painel pertence a outro administrador ou servidor.",
                ephemeral=True,
            )
            return False
        if not isinstance(interaction.user, discord.Member) or not (
            interaction.user.guild_permissions.manage_guild
        ):
            await interaction.response.send_message(
                "A permissão Gerenciar Servidor é necessária para alterar estas opções.",
                ephemeral=True,
            )
            return False
        return True


class ConfigSectionSelect(discord.ui.Select):
    def __init__(self) -> None:
        options = [
            discord.SelectOption(label=label, value=value)
            for value, label in SECTION_LABELS.items()
        ]
        super().__init__(
            placeholder="Escolha o que configurar",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        parent = self.view
        if not isinstance(parent, AdminConfigPanelView):
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        section = self.values[0]
        if section in CHANNEL_SECTIONS:
            view: discord.ui.View = ChannelSettingsView(
                parent.bot,
                parent.guild_id,
                parent.owner_id,
                section,
            )
            embed = view.render()
        else:
            view = RoleSettingsView(
                parent.bot,
                parent.guild_id,
                parent.owner_id,
                section,
            )
            embed = view.render()
        await interaction.response.edit_message(embed=embed, view=view)


class BackToConfigButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Voltar ao painel",
            style=discord.ButtonStyle.secondary,
            row=4,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, (ChannelSettingsView, RoleSettingsView)):
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        parent = AdminConfigPanelView(view.bot, view.guild_id, view.owner_id)
        await interaction.response.edit_message(
            embed=admin_panel_embed(
                view.guild_id,
                staff_fallback_id=getattr(
                    getattr(view.bot, "settings", None),
                    "staff_channel_id",
                    None,
                ),
            ),
            view=parent,
        )


class ChannelSettingsView(AdminConfigPanelView):
    def __init__(
        self,
        bot: discord.Client,
        guild_id: int,
        owner_id: int,
        section: str,
    ) -> None:
        super().__init__(bot, guild_id, owner_id)
        self.clear_items()
        self.section = section
        _, settings = CHANNEL_SECTIONS[section]
        for row, setting in enumerate(settings):
            self.add_item(AdminChannelSelect(setting, row))
        self.add_item(BackToConfigButton())

    def render(self, *, notice: str | None = None) -> discord.Embed:
        title, settings = CHANNEL_SECTIONS[self.section]
        values = database.get_admin_channel_settings(self.guild_id)
        embed = discord.Embed(
            title=title,
            description=(
                "Selecione os canais da lista. Cada campo é salvo após a seleção; "
                "canais de texto administrativos precisam ser distintos."
            ),
            color=discord.Color.from_rgb(126, 87, 194),
        )
        for setting in settings:
            embed.add_field(
                name=CHANNEL_SELECT_LABELS[setting],
                value=_channel_value(setting, values.get(setting)),
                inline=False,
            )
        if notice:
            embed.add_field(name="Última alteração", value=notice[:1024], inline=False)
        return embed

    async def save_channel(
        self,
        interaction: discord.Interaction,
        setting: str,
        selected_channel: discord.abc.GuildChannel,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "Este painel só funciona dentro do servidor.",
                ephemeral=True,
            )
            return
        bot_member = guild.me
        try:
            if CHANNEL_KIND[setting] == "category":
                if not isinstance(selected_channel, discord.CategoryChannel):
                    raise ChannelConfigurationError("Escolha uma categoria.")
                purpose = (
                    "de atendimento"
                    if setting == "support_category"
                    else "de provas"
                )
                validate_private_category(
                    selected_channel,
                    guild,
                    bot_member,
                    purpose,
                )
            else:
                if not isinstance(selected_channel, discord.TextChannel):
                    raise ChannelConfigurationError(
                        "Escolha um canal de texto para esta opção."
                    )
                if setting == "registration":
                    validate_registration_channel(
                        selected_channel,
                        guild,
                        bot_member,
                    )
                elif setting == "results":
                    validate_results_channel(
                        selected_channel,
                        guild,
                        bot_member,
                    )
                elif setting == "staff":
                    validate_staff_channel(selected_channel, guild, bot_member)
                else:
                    validate_admin_private_channel(
                        selected_channel,
                        guild,
                        bot_member,
                        CHANNEL_SELECT_LABELS[setting].lower(),
                    )
                self._validate_distinct_text_channel(setting, selected_channel.id)
        except ChannelConfigurationError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        event_id = database.set_admin_channel_setting(
            self.guild_id,
            setting,
            selected_channel.id,
            interaction.user.id,
        )
        await interaction.response.defer()
        delivered = await publish_audit_event(self.bot, event_id)
        notice = f"{CHANNEL_SELECT_LABELS[setting]} salvo."
        if not delivered and database.get_logs_channel(self.guild_id) is not None:
            notice += " O registro está salvo e será tentado novamente no canal de logs."
        await interaction.edit_original_response(
            embed=self.render(notice=notice),
            view=self,
        )

    def _validate_distinct_text_channel(self, setting: str, channel_id: int) -> None:
        settings = database.get_admin_channel_settings(self.guild_id)
        other_ids = [
            settings[key]
            for key in TEXT_CHANNEL_SETTINGS
            if key != setting
        ]
        legacy_staff_channel = getattr(self.bot, "settings", None)
        legacy_staff_channel_id = getattr(
            legacy_staff_channel,
            "staff_channel_id",
            None,
        )
        if setting != "staff" and settings["staff"] is None:
            other_ids.append(legacy_staff_channel_id)
        validate_channel_separation(channel_id, other_ids)


class AdminChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, setting: str, row: int) -> None:
        if CHANNEL_KIND[setting] == "category":
            channel_types = [discord.ChannelType.category]
        else:
            channel_types = [discord.ChannelType.text]
        super().__init__(
            channel_types=channel_types,
            placeholder=CHANNEL_SELECT_LABELS[setting],
            min_values=1,
            max_values=1,
            row=row,
        )
        self.setting = setting

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, ChannelSettingsView) or not self.values:
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        await view.save_channel(
            interaction,
            self.setting,
            self.values[0],
        )


class RoleSettingsView(AdminConfigPanelView):
    def __init__(
        self,
        bot: discord.Client,
        guild_id: int,
        owner_id: int,
        section: str,
    ) -> None:
        super().__init__(bot, guild_id, owner_id)
        self.clear_items()
        self.section = section
        self.selected_capability: str | None = None
        self.selected_role_ids: list[int] = []
        self.action = "add"
        self.add_item(RoleCapabilitySelect(section))
        self.add_item(RoleActionSelect())
        self.add_item(AuthorizedRoleSelect())
        self.add_item(ApplyAuthorizedRolesButton())
        self.add_item(ClearAuthorizedRolesButton())
        self.add_item(BackToConfigButton())

    def render(self, *, notice: str | None = None) -> discord.Embed:
        title, _ = ROLE_SECTIONS[self.section]
        embed = discord.Embed(
            title=title,
            description=(
                "Escolha uma permissão, os cargos e a operação. Adicionar e remover "
                "alteram apenas os cargos selecionados; substituir troca a lista toda."
            ),
            color=discord.Color.from_rgb(126, 87, 194),
        )
        if self.selected_capability is None:
            embed.add_field(
                name="Permissão selecionada",
                value="Escolha uma opção no primeiro menu.",
                inline=False,
            )
        else:
            roles = database.get_authorized_role_ids(
                self.guild_id,
                self.selected_capability,
            )
            if roles:
                allowed_text = ", ".join(
                    f"<@&{role_id}>" for role_id in roles
                )
            elif database.is_capability_configured(
                self.guild_id,
                self.selected_capability,
            ):
                allowed_text = (
                    "Nenhum cargo autorizado; a ação fica bloqueada para todos "
                    "exceto o proprietário."
                )
            else:
                allowed_text = (
                    "Nenhum cargo definido; as permissões atuais da staff "
                    "continuam valendo."
                )
            embed.add_field(
                name=database.ROLE_CAPABILITY_LABELS[self.selected_capability],
                value=f"**Cargos atuais:** {allowed_text}",
                inline=False,
            )
        if self.selected_role_ids:
            selected_text = ", ".join(
                f"<@&{role_id}>" for role_id in self.selected_role_ids
            )
            embed.add_field(
                name="Cargos selecionados para a operação",
                value=selected_text[:1024],
                inline=False,
            )
        if notice:
            embed.add_field(name="Última alteração", value=notice[:1024], inline=False)
        return embed

    async def set_capability(
        self,
        interaction: discord.Interaction,
        capability: str,
    ) -> None:
        self.selected_capability = capability
        self.selected_role_ids = []
        await interaction.response.edit_message(embed=self.render(), view=self)

    async def apply_role_change(
        self,
        interaction: discord.Interaction,
        *,
        action: str,
        role_ids: Sequence[int],
    ) -> None:
        if self.selected_capability is None:
            await interaction.response.send_message(
                "Escolha primeiro qual permissão está sendo configurada.",
                ephemeral=True,
            )
            return
        if action != "clear" and not role_ids:
            await interaction.response.send_message(
                "Selecione ao menos um cargo antes de aplicar.",
                ephemeral=True,
            )
            return
        event_id = database.update_authorized_roles(
            self.guild_id,
            self.selected_capability,
            list(role_ids),
            interaction.user.id,
            action=action,
        )
        await interaction.response.defer()
        delivered = await publish_audit_event(self.bot, event_id)
        self.selected_role_ids = []
        notice = "Lista de cargos autorizados atualizada."
        if not delivered and database.get_logs_channel(self.guild_id) is not None:
            notice += " A alteração está salva e será tentada novamente no canal de logs."
        await interaction.edit_original_response(
            embed=self.render(notice=notice),
            view=self,
        )


class RoleCapabilitySelect(discord.ui.Select):
    def __init__(self, section: str) -> None:
        _, capabilities = ROLE_SECTIONS[section]
        options = [
            discord.SelectOption(
                label=database.ROLE_CAPABILITY_LABELS[capability],
                value=capability,
            )
            for capability in capabilities
        ]
        super().__init__(
            placeholder="Escolha a permissão",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, RoleSettingsView):
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        await view.set_capability(interaction, self.values[0])


class RoleActionSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Escolha adicionar, remover ou substituir",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label=label, value=value)
                for value, label in ROLE_ACTIONS.items()
            ],
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, RoleSettingsView):
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        view.action = self.values[0]
        await interaction.response.edit_message(embed=view.render(), view=view)


class AuthorizedRoleSelect(discord.ui.RoleSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione um ou mais cargos",
            min_values=1,
            max_values=25,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, RoleSettingsView):
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        if any(role.is_default() for role in self.values):
            await interaction.response.send_message(
                "O cargo @everyone não pode receber uma permissão administrativa.",
                ephemeral=True,
            )
            return
        view.selected_role_ids = [role.id for role in self.values]
        await interaction.response.edit_message(embed=view.render(), view=view)


class ApplyAuthorizedRolesButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Aplicar operação",
            style=discord.ButtonStyle.success,
            row=3,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, RoleSettingsView):
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        await view.apply_role_change(
            interaction,
            action=view.action,
            role_ids=view.selected_role_ids,
        )


class ClearAuthorizedRolesButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Limpar todos",
            style=discord.ButtonStyle.danger,
            row=3,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, RoleSettingsView):
            await interaction.response.send_message(
                "O painel expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        confirmation = ConfirmClearRolesView(
            view.bot,
            view.guild_id,
            view.owner_id,
            view,
        )
        embed = discord.Embed(
            title="Confirmar limpeza de cargos",
            description=(
                "Isso removerá todos os cargos desta permissão. A ação ficará "
                "bloqueada para todos, exceto o proprietário do servidor, até "
                "novos cargos serem adicionados."
            ),
            color=discord.Color.red(),
        )
        await interaction.response.edit_message(embed=embed, view=confirmation)


class ConfirmClearRolesView(AdminConfigPanelView):
    def __init__(
        self,
        bot: discord.Client,
        guild_id: int,
        owner_id: int,
        role_view: RoleSettingsView,
    ) -> None:
        super().__init__(bot, guild_id, owner_id)
        self.clear_items()
        self.role_view = role_view
        self.add_item(ConfirmClearRolesButton())
        self.add_item(CancelClearRolesButton())


class ConfirmClearRolesButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Confirmar",
            style=discord.ButtonStyle.danger,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, ConfirmClearRolesView):
            await interaction.response.send_message(
                "A confirmação expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        await view.role_view.apply_role_change(
            interaction,
            action="clear",
            role_ids=[],
        )


class CancelClearRolesButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Cancelar",
            style=discord.ButtonStyle.secondary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, ConfirmClearRolesView):
            await interaction.response.send_message(
                "A confirmação expirou. Execute `/config painel` novamente.",
                ephemeral=True,
            )
            return
        await interaction.response.edit_message(
            embed=view.role_view.render(),
            view=view.role_view,
        )
