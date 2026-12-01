import discord

from . import database


class ChannelConfigurationError(ValueError):
    """Raised when a configured channel is missing or not private and usable."""


def validate_staff_channel(
    channel: discord.TextChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
) -> None:
    validate_private_channel(channel, guild, bot_member, "da staff")


def validate_logs_channel(
    channel: discord.TextChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
) -> None:
    validate_private_channel(channel, guild, bot_member, "de logs")


def validate_results_channel(
    channel: discord.TextChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
) -> None:
    validate_registration_channel(channel, guild, bot_member)


def validate_admin_private_channel(
    channel: discord.TextChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
    purpose: str,
) -> None:
    validate_private_channel(channel, guild, bot_member, purpose)


def validate_private_category(
    category: discord.CategoryChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
    purpose: str,
) -> None:
    if category.guild.id != guild.id:
        raise ChannelConfigurationError(
            f"A categoria {purpose} precisa pertencer a este servidor."
        )
    if category.permissions_for(guild.default_role).view_channel:
        raise ChannelConfigurationError(
            f"A categoria {purpose} precisa estar privada para @everyone."
        )
    if bot_member is None:
        raise ChannelConfigurationError(
            f"O bot não conseguiu confirmar suas permissões na categoria {purpose}."
        )
    bot_permissions = category.permissions_for(bot_member)
    if not bot_permissions.view_channel or not bot_permissions.manage_channels:
        raise ChannelConfigurationError(
            f"O bot precisa ver a categoria {purpose} e ter permissão para gerenciar canais."
        )


def validate_private_channel(
    channel: discord.TextChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
    purpose: str,
) -> None:
    if channel.guild.id != guild.id:
        raise ChannelConfigurationError(f"O canal {purpose} precisa pertencer a este servidor.")

    everyone_permissions = channel.permissions_for(guild.default_role)
    if everyone_permissions.view_channel:
        raise ChannelConfigurationError(
            f"Esse canal {purpose} não parece privado: o cargo @everyone consegue "
            "visualizá-lo. Feche o acesso geral e tente novamente."
        )

    if bot_member is None:
        raise ChannelConfigurationError(
            f"O bot não conseguiu confirmar suas permissões no canal {purpose}."
        )

    bot_permissions = channel.permissions_for(bot_member)
    if not bot_permissions.view_channel:
        raise ChannelConfigurationError(f"Dê ao bot acesso ao canal {purpose}.")
    if not bot_permissions.send_messages or not bot_permissions.embed_links:
        raise ChannelConfigurationError(
            f"Dê ao bot as permissões de enviar mensagens e incorporar links no canal {purpose}."
        )


def validate_registration_channel(
    channel: discord.TextChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
) -> None:
    if channel.guild.id != guild.id:
        raise ChannelConfigurationError(
            "O canal de inscrições precisa pertencer a este servidor."
        )
    if not channel.permissions_for(guild.default_role).view_channel:
        raise ChannelConfigurationError(
            "O canal de inscrições precisa estar visível para os candidatos."
        )
    if bot_member is None:
        raise ChannelConfigurationError(
            "O bot não conseguiu confirmar suas permissões no canal de inscrições."
        )

    bot_permissions = channel.permissions_for(bot_member)
    if not bot_permissions.view_channel:
        raise ChannelConfigurationError(
            "Dê ao bot acesso ao canal público de inscrições."
        )
    if not bot_permissions.send_messages or not bot_permissions.embed_links:
        raise ChannelConfigurationError(
            "Dê ao bot permissão para enviar mensagens e embeds no canal de inscrições."
        )


def validate_channel_separation(
    channel_id: int,
    other_channel_ids: list[int | None],
) -> None:
    if channel_id in {other_id for other_id in other_channel_ids if other_id is not None}:
        raise ChannelConfigurationError(
            "Não use o mesmo canal para configurações administrativas diferentes."
        )


async def resolve_staff_channel(
    guild: discord.Guild,
    bot: discord.Client,
    channel_id_override: int | None = None,
) -> discord.TextChannel:
    settings = getattr(bot, "settings", None)
    channel_id = (
        channel_id_override
        or database.get_staff_channel(guild.id)
        or getattr(settings, "staff_channel_id", None)
    )
    if channel_id is None:
        raise ChannelConfigurationError(
            "Defina o canal privado da staff usando `/painel canal_staff:#canal`."
        )

    channel = guild.get_channel(channel_id)
    if channel is None:
        try:
            channel = await guild.fetch_channel(channel_id)
        except discord.NotFound as exc:
            raise ChannelConfigurationError(
                "Não encontrei o canal configurado. Escolha outro em `/painel`."
            ) from exc
        except discord.Forbidden as exc:
            raise ChannelConfigurationError(
                "O bot não tem acesso ao canal configurado."
            ) from exc
        except discord.HTTPException as exc:
            raise ChannelConfigurationError(
                "Não consegui verificar o canal da staff. Tente novamente."
            ) from exc

    if not isinstance(channel, discord.TextChannel):
        raise ChannelConfigurationError(
            "O destino das candidaturas precisa ser um canal de texto."
        )

    validate_staff_channel(channel, guild, guild.me)
    return channel


async def resolve_guild_text_channel(
    guild: discord.Guild,
    bot: discord.Client,
    channel_id: int,
    purpose: str,
) -> discord.TextChannel:
    channel = guild.get_channel(channel_id)
    if channel is None:
        try:
            channel = await guild.fetch_channel(channel_id)
        except discord.NotFound as exc:
            raise ChannelConfigurationError(
                f"Não encontrei o canal {purpose} configurado."
            ) from exc
        except discord.Forbidden as exc:
            raise ChannelConfigurationError(
                f"O bot não tem acesso ao canal {purpose} configurado."
            ) from exc
        except discord.HTTPException as exc:
            raise ChannelConfigurationError(
                f"Não consegui verificar o canal {purpose}. Tente novamente."
            ) from exc

    if not isinstance(channel, discord.TextChannel):
        raise ChannelConfigurationError(
            f"O canal {purpose} precisa ser um canal de texto."
        )
    if channel.guild.id != guild.id:
        raise ChannelConfigurationError(
            f"O canal {purpose} precisa pertencer a este servidor."
        )
    return channel
