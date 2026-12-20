from __future__ import annotations

from app.config import AppConfig
from app.sources.base import SourceAdapter
from app.sources.linkedin import LinkedInAdapter
from app.sources.manual import ManualAdapter
from app.sources.telegram import TelegramAdapter

SOURCES = ("telegram", "linkedin", "manual", "scout")


def build_enabled_adapters(config: AppConfig) -> list[SourceAdapter]:
    adapters: list[SourceAdapter] = []
    if config.sources_enabled.get("telegram"):
        adapters.append(TelegramAdapter(config.telegram))
    if config.sources_enabled.get("linkedin"):
        adapters.append(LinkedInAdapter())
    if config.sources_enabled.get("manual"):
        adapters.append(ManualAdapter())
    return adapters
