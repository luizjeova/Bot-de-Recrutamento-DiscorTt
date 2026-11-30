import os
from dataclasses import dataclass


def _optional_discord_id(name: str) -> int | None:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return None
    if not raw_value.isdecimal():
        raise ValueError(f"{name} precisa conter apenas o ID numérico do Discord.")

    discord_id = int(raw_value)
    if discord_id <= 0:
        raise ValueError(f"{name} precisa ser um ID positivo.")
    return discord_id


@dataclass(frozen=True)
class Settings:
    discord_token: str
    staff_channel_id: int | None
    guild_id: int | None


def load_settings() -> Settings:
    return Settings(
        discord_token=os.getenv("DISCORD_TOKEN", "").strip(),
        staff_channel_id=_optional_discord_id("STAFF_CHANNEL_ID"),
        guild_id=_optional_discord_id("GUILD_ID"),
    )
