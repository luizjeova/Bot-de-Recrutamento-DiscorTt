import json
from datetime import datetime
from typing import Any

import discord


PAGE_SIZE = 8
EVENT_LABELS = {
    "application_submitted": "Nova inscrição",
    "application_approved": "Aprovada",
    "application_rejected": "Reprovada",
    "interview_scheduled": "Entrevista agendada",
    "interview_result": "Resultado da entrevista",
}


def history_embed(
    events: list[dict[str, Any]],
    *,
    page: int = 0,
    per_page: int = PAGE_SIZE,
) -> discord.Embed:
    page_count = max(1, (len(events) + per_page - 1) // per_page)
    page = min(max(page, 0), page_count - 1)
    start = page * per_page
    visible_events = events[start : start + per_page]
    embed = discord.Embed(
        title="Histórico de recrutamento",
        description=(
            f"{len(events)} evento(s) encontrados · "
            f"página {page + 1} de {page_count}"
        ),
        color=discord.Color.from_rgb(126, 87, 194),
    )

    for event in visible_events:
        event_type = event["event_type"]
        title = EVENT_LABELS.get(event_type, "Evento")
        nickname = discord.utils.escape_mentions(
            discord.utils.escape_markdown(event["nickname"] or "Nickname indisponível")
        )
        timestamp = int(datetime.fromisoformat(event["occurred_at"]).timestamp())
        lines = [
            f"**Candidato:** {nickname} · ID `{event['candidate_user_id']}`",
            f"**Data e hora:** <t:{timestamp}:F>",
        ]
        if event["actor_id"]:
            lines.append(f"**Responsável:** <@{event['actor_id']}>")
        try:
            details = json.loads(event["details"] or "{}")
        except json.JSONDecodeError:
            details = {}
        if event_type == "interview_scheduled":
            scheduled_at = details.get("scheduled_at_utc")
            if scheduled_at:
                interview_time = int(datetime.fromisoformat(scheduled_at).timestamp())
                lines.append(
                    f"**Entrevista:** <t:{interview_time}:F> "
                    f"(fuso informado {details.get('scheduled_offset', '')})"
                )
        elif event_type == "interview_result":
            result = discord.utils.escape_mentions(
                discord.utils.escape_markdown(str(details.get("result", "")))
            )
            lines.append(f"**Resultado:** {result[:500] or 'Não informado'}")
        elif event_type.startswith("application_"):
            lines.append(f"**Resultado:** {title}")

        application_id = event["application_id"]
        if application_id:
            lines.append(f"**Inscrição:** #{application_id}")
        embed.add_field(
            name=f"{title} · {nickname[:80]}",
            value="\n".join(lines)[:1024],
            inline=False,
        )

    if not visible_events:
        embed.add_field(
            name="Sem registros",
            value="Ainda não há inscrições, decisões ou entrevistas registradas.",
            inline=False,
        )
    return embed


class HistoryPaginationView(discord.ui.View):
    def __init__(
        self,
        *,
        owner_id: int,
        events: list[dict[str, Any]],
    ) -> None:
        super().__init__(timeout=300)
        self.owner_id = owner_id
        self.events = events
        self.page = 0
        self.page_count = max(1, (len(events) + PAGE_SIZE - 1) // PAGE_SIZE)
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.previous_page.disabled = self.page <= 0
        self.next_page.disabled = self.page >= self.page_count - 1

    async def _move(self, interaction: discord.Interaction, change: int) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Esta consulta pertence a outro membro da staff.",
                ephemeral=True,
            )
            return
        self.page = min(max(self.page + change, 0), self.page_count - 1)
        self._update_buttons()
        await interaction.response.edit_message(
            embed=history_embed(self.events, page=self.page),
            view=self,
        )

    @discord.ui.button(
        label="Anterior",
        style=discord.ButtonStyle.secondary,
        custom_id="recruitment:history:previous",
    )
    async def previous_page(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._move(interaction, -1)

    @discord.ui.button(
        label="Próxima",
        style=discord.ButtonStyle.secondary,
        custom_id="recruitment:history:next",
    )
    async def next_page(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._move(interaction, 1)
