"""Seed data/vacancies.csv with fake PM vacancies for a demo board."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import load_config
from app.sources.base import RawPosting, normalize
from app.sources.manual import canonical_url
from app.storage import Storage

SEED_POSTS: list[tuple[str, str, str]] = [
    (
        "manual",
        "https://example.com/jobs/pm-fintech-remote",
        "Product Manager (платежи)\nКомпания: Облачный Кит\nLocation: Remote\n"
        "ЗП: 3000–4200 EUR\nПлатёжные сценарии, A/B-эксперименты, метрики конверсии.",
    ),
    (
        "manual",
        "https://example.com/jobs/cpo-startup",
        "CPO / Head of Product\nКомпания: Стеклянная Сова\nЛокация: Белград, relocation\n"
        "$90k-120k/year\nПостроение продуктовой команды с нуля.",
    ),
    (
        "telegram",
        "jobs_demo:102",
        "Middle Product Manager\nКомпания: Тёплый Ветер\nЛокация: удалённо\n"
        "Вилка не указана, обсуждается по итогам собеседования.",
    ),
    (
        "telegram",
        "jobs_demo:103",
        "Senior PM, growth\nКомпания: Синий Маяк\nLocation: Amsterdam, hybrid\n"
        "€70,000 per year\nGrowth-направление, воронки активации.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-mobile",
        "Product Manager (mobile)\nКомпания: Лунный Барсук\nЛокация: Ереван\n"
        "до 4000 USD\nМобильное приложение, 2 млн MAU.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-data",
        "Product Manager, Data Platform\nКомпания: Хрустальный Грот\nLocation: London\n"
        "£ competitive, вилку не раскрывают\nData-продукты для внутренних команд.",
    ),
    (
        "telegram",
        "jobs_demo:105",
        "Product Owner (логистика)\nКомпания: Быстрый Еж\nЛокация: Алматы\n"
        "от 1 500 000 тг, оклад + бонус\nWMS и маршрутизация.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-saas",
        "Senior Product Manager, SaaS\nКомпания: Зелёная Миля\nLocation: Remote (EU timezones)\n"
        "$100k/year\nB2B SaaS, PLG-мотион.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-health",
        "Product Manager (healthtech)\nКомпания: Тихая Гавань\nЛокация: Тбилиси, гибрид\n"
        "2500–3500 EUR\nТелемедицина, регуляторика.",
    ),
]

SEED_FITS: dict[str, str] = {
    "https://example.com/jobs/cpo-startup": "strong",
    "https://example.com/jobs/pm-saas": "strong",
    "jobs_demo:103": "maybe",
    "https://example.com/jobs/pm-health": "maybe",
}


async def main() -> None:
    config = load_config()
    storage = Storage(config.data_dir)
    now = datetime.now(timezone.utc)
    raws = []
    for i, (source, external_id, text) in enumerate(SEED_POSTS):
        if source == "manual":
            external_id = canonical_url(external_id)
            url = external_id
        else:
            url = f"https://t.me/{external_id.replace(':', '/')}"
        raws.append(
            RawPosting(
                source=source,
                external_id=external_id,
                url=url,
                text=text,
                posted_at=now - timedelta(hours=3 * i),
            )
        )
    vacancies = [normalize(r) for r in raws]
    for (_, external_id, _), vacancy in zip(SEED_POSTS, vacancies):
        vacancy.fit = SEED_FITS.get(external_id, "")
    new, updated = await storage.merge_vacancies(vacancies)
    print(f"Seeded: {new} new, {updated} updated -> {storage.vacancies_path}")


if __name__ == "__main__":
    asyncio.run(main())
