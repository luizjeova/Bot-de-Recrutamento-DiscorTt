import discord

from . import database


def is_server_owner(member: discord.abc.User, guild: discord.Guild) -> bool:
    return member.id == guild.owner_id


def is_authorized_for_action(
    member: discord.Member,
    capability: str,
    *,
    channel: discord.abc.GuildChannel | None = None,
    legacy_staff_fallback: bool = False,
) -> bool:
    guild = member.guild
    if channel is not None and not channel.permissions_for(member).view_channel:
        return False
    if is_server_owner(member, guild):
        return True

    if database.is_capability_configured(guild.id, capability):
        authorized_role_ids = database.get_authorized_role_ids(guild.id, capability)
        member_role_ids = {role.id for role in member.roles}
        return bool(member_role_ids.intersection(authorized_role_ids))

    return legacy_staff_fallback and channel is not None
