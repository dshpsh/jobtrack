from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_RATES_TO_EUR: dict[str, float] = {
    "EUR": 1.0,
    "USD": 0.92,
    "RUB": 0.0098,
    "GBP": 1.17,
}


@dataclass
class TelegramConfig:
    channels: list[str] = field(default_factory=list)
    lookback_days: int = 2
    keywords: list[str] = field(default_factory=list)
    api_id: int | None = None
    api_hash: str = ""
    session_path: Path = PROJECT_ROOT / "data" / "telegram.session"


@dataclass
class AppConfig:
    cron: str = "0 9 * * *"
    telegram: TelegramConfig = field(default_factory=TelegramConfig)
    sources_enabled: dict[str, bool] = field(default_factory=dict)
    rates_to_eur: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_RATES_TO_EUR))
    data_dir: Path = PROJECT_ROOT / "data"


def load_config(config_path: Path | None = None, data_dir: Path | None = None) -> AppConfig:
    load_dotenv(PROJECT_ROOT / ".env")
    path = config_path or PROJECT_ROOT / "config.yaml"
    raw: dict = {}
    if path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    tg_raw = raw.get("telegram") or {}
    api_id_env = os.getenv("TG_API_ID", "").strip()
    resolved_data_dir = data_dir or PROJECT_ROOT / "data"
    telegram = TelegramConfig(
        channels=list(tg_raw.get("channels") or []),
        lookback_days=int(tg_raw.get("lookback_days", 2)),
        keywords=list(tg_raw.get("keywords") or []),
        api_id=int(api_id_env) if api_id_env.isdigit() else None,
        api_hash=os.getenv("TG_API_HASH", "").strip(),
        session_path=resolved_data_dir / "telegram.session",
    )
    rates_raw = (raw.get("currency") or {}).get("rates_to_eur") or {}
    rates_to_eur = {str(code).upper(): float(rate) for code, rate in rates_raw.items()}
    return AppConfig(
        cron=str((raw.get("schedule") or {}).get("cron", "0 9 * * *")),
        telegram=telegram,
        sources_enabled=dict(raw.get("sources") or {"manual": True}),
        rates_to_eur={**DEFAULT_RATES_TO_EUR, **rates_to_eur},
        data_dir=resolved_data_dir,
    )
