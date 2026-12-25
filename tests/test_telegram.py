import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import telethon
from telethon.errors import FloodWaitError

import app.sources.telegram as telegram_module
from app.config import TelegramConfig
from app.sources.telegram import TelegramAdapter

SINCE = datetime(2026, 12, 18, tzinfo=timezone.utc)


def test_missing_session_returns_error_message(tmp_path):
    config = TelegramConfig(session_path=tmp_path / "telegram.session")
    result = asyncio.run(TelegramAdapter(config).fetch(since=SINCE))
    assert result.postings == []
    assert result.errors == len(result.error_messages) == 1
    assert "tg_login" in result.error_messages[0]


def test_missing_api_keys_returns_error_message(tmp_path):
    session_path = tmp_path / "telegram.session"
    session_path.touch()
    config = TelegramConfig(session_path=session_path, api_id=None, api_hash="")
    result = asyncio.run(TelegramAdapter(config).fetch(since=SINCE))
    assert result.errors == len(result.error_messages) == 1
    assert "TG_API_ID" in result.error_messages[0]


class StubClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def iter_messages(self, channel, **kwargs):
        if channel == "@flooded":
            raise FloodWaitError(request=None, capture=0)
        if channel == "@broken":
            raise RuntimeError("boom")
        yield SimpleNamespace(id=1, text="Вакансия продакта", date=SINCE)


def test_per_channel_errors_collected(tmp_path, monkeypatch):
    session_path = tmp_path / "telegram.session"
    session_path.touch()
    config = TelegramConfig(
        channels=["@flooded", "@broken", "@good"],
        api_id=123,
        api_hash="hash",
        session_path=session_path,
    )
    monkeypatch.setattr(telethon, "TelegramClient", StubClient)
    monkeypatch.setattr(telegram_module, "CHANNEL_PAUSE_SECONDS", 0)

    result = asyncio.run(TelegramAdapter(config).fetch(since=SINCE))

    assert result.errors == len(result.error_messages) == 2
    assert "FloodWait on @flooded" in result.error_messages[0]
    assert result.error_messages[1].startswith("@broken: RuntimeError: boom")
    assert len(result.postings) == 1
    assert result.postings[0].url == "https://t.me/good/1"
