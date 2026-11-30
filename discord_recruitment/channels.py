import discord

from . import database


class ChannelConfigurationError(ValueError):
    """Raised when a configured channel is missing or not private and usable."""


def validate_staff_channel(
    channel: discord.TextChannel,
    guild: discord.Guild,
    bot_member: discord.Member | None,
) -> None:
    if channel.guild.id != guild.id:
        raise ChannelConfigurationError(
            "O canal da staff precisa pertencer a este servidor."
        )

    everyone_permissions = channel.permissions_for(guild.default_role)
    if everyone_permissions.view_channel:
        raise ChannelConfigurationError(
            "Esse canal não parece privado: o cargo @everyone consegue visualizá-lo. "
            "Feche o acesso geral e tente novamente."
        )

    if bot_member is None:
        raise ChannelConfigurationError(
            "O bot não conseguiu confirmar suas permissões nesse canal."
        )

    bot_permissions = channel.permissions_for(bot_member)
    if not bot_permissions.view_channel:
        raise ChannelConfigurationError(
            "Dê ao bot acesso ao canal privado da staff."
        )
    if not bot_permissions.send_messages or not bot_permissions.embed_links:
        raise ChannelConfigurationError(
            "Dê ao bot as permissões de enviar mensagens e incorporar links."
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
