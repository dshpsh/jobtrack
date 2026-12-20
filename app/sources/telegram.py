from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from app.config import TelegramConfig
from app.sources.base import FetchResult, RawPosting, SourceAdapter

logger = logging.getLogger(__name__)

CHANNEL_PAUSE_SECONDS = 1.5
FLOOD_WAIT_CAP_SECONDS = 120


class TelegramAdapter(SourceAdapter):
    name = "telegram"

    def __init__(self, config: TelegramConfig):
        self.config = config

    async def fetch(self, since: datetime) -> FetchResult:
        cfg = self.config
        if not cfg.session_path.exists():
            logger.warning(
                "Telegram session not found at %s; run scripts/tg_login_qr.py first. Skipping.",
                cfg.session_path,
            )
            return FetchResult(
                error_messages=["Нет сессии Telegram — запусти scripts/tg_login_qr.py"],
            )
        if not cfg.api_id or not cfg.api_hash:
            logger.warning("TG_API_ID/TG_API_HASH are not set; skipping telegram source.")
            return FetchResult(
                error_messages=["Не заданы TG_API_ID/TG_API_HASH в .env"],
            )

        from telethon import TelegramClient
        from telethon.errors import FloodWaitError

        postings: list[RawPosting] = []
        error_messages: list[str] = []
        client = TelegramClient(str(cfg.session_path.with_suffix("")), cfg.api_id, cfg.api_hash)
        async with client:
            for channel in cfg.channels:
                username = channel.lstrip("@")
                try:
                    async for message in client.iter_messages(
                        channel, offset_date=since, reverse=True
                    ):
                        text = message.text or ""
                        if not text.strip():
                            continue
                        postings.append(
                            RawPosting(
                                source=self.name,
                                external_id=f"{username}:{message.id}",
                                url=f"https://t.me/{username}/{message.id}",
                                text=text,
                                posted_at=message.date,
                            )
                        )
                except FloodWaitError as exc:
                    error_messages.append(
                        f"FloodWait на {channel}: Telegram просит подождать {exc.seconds} c"
                    )
                    wait = min(exc.seconds, FLOOD_WAIT_CAP_SECONDS)
                    logger.warning("FloodWait on %s: sleeping %ss", channel, wait)
                    await asyncio.sleep(wait)
                except Exception as exc:
                    error_messages.append(f"{channel}: {type(exc).__name__}: {exc}"[:200])
                    logger.exception("Failed to fetch channel %s", channel)
                await asyncio.sleep(CHANNEL_PAUSE_SECONDS)
        return FetchResult(postings=postings, error_messages=error_messages)
