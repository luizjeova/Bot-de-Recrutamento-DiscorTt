import logging

import discord

from .bot import RecruitmentBot
from .config import load_settings


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = load_settings()
    if not settings.discord_token:
        raise SystemExit(
            "DISCORD_TOKEN não está definido. Adicione o token em Secrets "
            "antes de iniciar o bot."
        )

    try:
        RecruitmentBot(settings).run(settings.discord_token, log_handler=None)
    except discord.LoginFailure as exc:
        raise SystemExit(
            "O Discord recusou o token do bot. Confira DISCORD_TOKEN em Secrets."
        ) from exc


if __name__ == "__main__":
    main()
