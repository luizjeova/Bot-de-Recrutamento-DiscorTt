import json
import logging
from datetime import datetime
from typing import Any

import discord

from . import database


logger = logging.getLogger(__name__)

EVENT_TITLES = {
    "application_submitted": "Nova inscrição",
    "application_approved": "Candidatura aprovada",
    "application_rejected": "Candidatura reprovada",
    "interview_scheduled": "Entrevista agendada",
    "interview_result": "Resultado da entrevista",
    "channel_configured": "Canal administrativo alterado",
    "admin_config_changed": "Configuração administrativa alterada",
}
SETTING_LABELS = {
    "inscrições": "Canal público de inscrições",
    "staff": "Canal privado da staff",
    "logs": "Canal privado de logs",
    **database.ADMIN_CHANNEL_LABELS,
    **database.ROLE_CAPABILITY_LABELS,
}


def _safe_text(value: str, limit: int = 1024) -> str:
    escaped = discord.utils.escape_mentions(discord.utils.escape_markdown(value))
    return escaped[:limit] or "Não informado"


def _describe_event(event: dict[str, Any], details: dict[str, Any]) -> str:
    event_type = event["event_type"]
    application_id = event["application_id"]

    if event_type == "application_submitted":
        return f"Candidatura #{application_id} recebida."
    if event_type == "application_approved":
        return f"Candidatura #{application_id} aprovada."
    if event_type == "application_rejected":
        return f"Candidatura #{application_id} reprovada."
    if event_type == "interview_scheduled":
        offset = details.get("scheduled_offset", "")
        when = details.get("scheduled_at_utc", "")
        if when:
            timestamp = int(datetime.fromisoformat(when).timestamp())
            return (
                f"Entrevista #{details.get('interview_id')} para a candidatura "
                f"#{application_id}: <t:{timestamp}:F> (fuso informado {offset})."
            )
        return f"Entrevista agendada para a candidatura #{application_id}."
    if event_type == "interview_result":
        result = _safe_text(str(details.get("result", "")), 700)
        return (
            f"Resultado da entrevista #{details.get('interview_id')} "
            f"para a candidatura #{application_id}: {result}"
        )
    if event_type == "channel_configured":
        setting = details.get("setting", "")
        old_id = details.get("old_channel_id")
        new_id = details.get("new_channel_id")
        old_channel = f"<#{old_id}>" if old_id else "não configurado"
        return (
            f"{SETTING_LABELS.get(setting, 'Configuração de canal')}: "
            f"{old_channel} → <#{new_id}>."
        )
    if event_type == "admin_config_changed":
        setting = details.get("setting", "")
        label = SETTING_LABELS.get(setting, "Configuração administrativa")
        old_value = details.get("old_value")
        new_value = details.get("new_value")
        if details.get("value_type") == "roles":
            old_text = (
                ", ".join(f"<@&{role_id}>" for role_id in old_value)
                if old_value
                else "nenhum cargo"
            )
            new_text = (
                ", ".join(f"<@&{role_id}>" for role_id in new_value)
                if new_value
                else "nenhum cargo"
            )
            action = details.get("action", "replace")
            action_labels = {
                "add": "adicionou",
                "remove": "removeu",
                "replace": "substituiu",
                "clear": "limpou",
            }
            return (
                f"{label}: {action_labels.get(action, 'alterou')} a lista de cargos. "
                f"Antes: {old_text}. Agora: {new_text}."
            )
        if setting.endswith("_category"):
            old_text = f"categoria `{old_value}`" if old_value else "não configurada"
            new_text = f"categoria `{new_value}`" if new_value else "não configurada"
        else:
            old_text = f"<#{old_value}>" if old_value else "não configurado"
            new_text = f"<#{new_value}>" if new_value else "não configurado"
        return f"{label}: {old_text} → {new_text}."
    return "Evento administrativo registrado."


async def publish_audit_event(
    client: discord.Client,
    event_id: int | None,
) -> bool:
    if event_id is None:
        return True

    event = database.get_audit_event(event_id)
    if event is None:
        logger.error("O evento administrativo %s não foi encontrado.", event_id)
        return False
    if event["published_at"] is not None:
        return True

    channel_id = database.get_logs_channel(event["guild_id"])
    guild = client.get_guild(event["guild_id"])
    if channel_id is None or guild is None:
        return False

    channel = guild.get_channel(channel_id)
    if channel is None:
        try:
            channel = await client.fetch_channel(channel_id)
        except discord.HTTPException:
            logger.exception("Não foi possível localizar o canal privado de logs.")
            return False
    if not isinstance(channel, discord.TextChannel):
        logger.error("O destino de logs configurado não é um canal de texto.")
        return False

    bot_member = guild.me
    if bot_member is None:
        logger.error("O bot não conseguiu confirmar suas permissões no servidor.")
        return False
    if channel.permissions_for(guild.default_role).view_channel:
        logger.error("O canal de logs não está privado para @everyone.")
        return False
    bot_permissions = channel.permissions_for(bot_member)
    if not (
        bot_permissions.view_channel
        and bot_permissions.send_messages
        and bot_permissions.embed_links
    ):
        logger.error("O bot não tem permissão para publicar no canal de logs.")
        return False

    try:
        details = json.loads(event["details"] or "{}")
    except json.JSONDecodeError:
        details = {}

    embed = discord.Embed(
        title=EVENT_TITLES.get(event["event_type"], "Evento administrativo"),
        description=_describe_event(event, details),
        color=discord.Color.from_rgb(126, 87, 194),
    )
    if event["nickname"]:
        embed.add_field(
            name="Nickname",
            value=_safe_text(event["nickname"], 128),
            inline=True,
        )
    if event["candidate_user_id"]:
        embed.add_field(
            name="ID do candidato",
            value=f"`{event['candidate_user_id']}`",
            inline=True,
        )
    if event["actor_id"]:
        embed.add_field(
            name="Responsável",
            value=f"<@{event['actor_id']}> (`{event['actor_id']}`)",
            inline=True,
        )
    try:
        timestamp = int(datetime.fromisoformat(event["occurred_at"]).timestamp())
        embed.add_field(name="Data e hora", value=f"<t:{timestamp}:F>", inline=False)
        message = await channel.send(embed=embed)
        database.mark_audit_event_published(event_id, message.id)
        return True
    except discord.HTTPException:
        logger.exception("Não foi possível publicar um evento no canal de logs.")
        return False


async def flush_pending_audit_events(
    client: discord.Client,
    guild_id: int,
) -> tuple[int, int]:
    published = 0
    pending = 0
    while True:
        events = database.get_pending_audit_events(guild_id)
        if not events:
            pending = 0
            break
        pending = len(events)
        for event in events:
            if await publish_audit_event(client, event["id"]):
                published += 1
            else:
                return published, pending
        if len(events) < 50:
            pending = 0
            break
    return published, pending
