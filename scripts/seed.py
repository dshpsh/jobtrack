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
        "Product Manager (payments)\nCompany: Cloud Whale\nLocation: Remote\n"
        "Salary: 3000–4200 EUR\nPayment flows, A/B tests, conversion metrics.",
    ),
    (
        "manual",
        "https://example.com/jobs/cpo-startup",
        "CPO / Head of Product\nCompany: Glass Owl\nLocation: Belgrade, relocation\n"
        "$90k-120k/year\nBuilding a product team from scratch.",
    ),
    (
        "telegram",
        "jobs_demo:102",
        "Middle Product Manager\nCompany: Warm Wind\nLocation: Remote\n"
        "Salary range not listed, discussed after the interview.",
    ),
    (
        "telegram",
        "jobs_demo:103",
        "Senior PM, growth\nCompany: Blue Lighthouse\nLocation: Amsterdam, hybrid\n"
        "€70,000 per year\nGrowth area, activation funnels.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-mobile",
        "Product Manager (mobile)\nCompany: Moon Badger\nLocation: Yerevan\n"
        "up to 4000 USD\nMobile app with 2 million MAU.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-data",
        "Product Manager, Data Platform\nCompany: Crystal Grotto\nLocation: London\n"
        "£ competitive, range not disclosed\nData products for internal teams.",
    ),
    (
        "telegram",
        "jobs_demo:105",
        "Product Owner (logistics)\nCompany: Swift Hedgehog\nLocation: Almaty\n"
        "from 1 500 000 KZT, base + bonus\nWMS and routing.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-saas",
        "Senior Product Manager, SaaS\nCompany: Green Harbor\nLocation: Remote (EU timezones)\n"
        "$100k/year\nB2B SaaS, PLG motion.",
    ),
    (
        "manual",
        "https://example.com/jobs/pm-health",
        "Product Manager (healthtech)\nCompany: Quiet Bay\nLocation: Tbilisi, hybrid\n"
        "2500–3500 EUR\nTelemedicine, regulatory work.",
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
