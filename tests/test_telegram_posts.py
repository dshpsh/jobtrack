"""Parsing of real-world Telegram post shapes (markdown, footers, digests)."""

import pytest

from app.normalize import (
    extract_company,
    extract_position,
    extract_salary_raw,
    is_vacancy_post,
    parse_location,
    parse_salary,
)
from app.pipeline import passes_keyword_filter
from app.sources.base import RawPosting

KEYWORDS = ["product manager", "продакт", "PM", "head of product"]


def post(text: str) -> RawPosting:
    return RawPosting(source="telegram", external_id="c:1", url="", text=text)


@pytest.mark.parametrize(
    "text,position,company",
    [
        ("**⚡️**** Head of Product в Т-Банк**\nВакансия:[ [ссылка]](https://x.y/a)", "Head of Product", "Т-Банк"),
        ("**⚡️**** Growth** **Продакт менеджер во Вкусвилл**", "Growth Продакт менеджер", "Вкусвилл"),
        ("[**Applied PM, AI**](https://x.y/?id=1)** в Samsara**", "Applied PM, AI", "Samsara"),
        ("👨‍💻 Product Manager Acme \n**▪️**Компания [Acme](https://acme.com/)", "Product Manager", "Acme"),
        ("**Продакт оунер в страховую компанию**", "Продакт оунер в страховую компанию", ""),
        ("Product Manager в Казань", "Product Manager в Казань", ""),
        ("Product Analyst\nЕщё вакансии в компаниях с русскоговорящими", "Product Analyst", ""),
    ],
)
def test_position_and_company(text, position, company):
    assert (extract_position(text), extract_company(text)) == (position, company)


@pytest.mark.parametrize(
    "line",
    [
        "Дайджест вакансий в зарубежных стартапах 4482",
        "Размер команды — 201-500 | Размер инвестиций — $28M",
        "В 2025 году привлекла $100 млн в раунде Series D",
        "Привлекли $100 млн в раунде Series D",
        "выручка 500 млн $",
        "Опыт с entrepreneur-командами 2000",
        "бюджет на маркетинг 5 млн ₽",
        "оборот 20 млрд €",
        "ARR $3 млн",
        "raised $100 million last year",
        "GMV $10 млрд",
        "прибыль 2 млрд руб",
        "$3 млн",
    ],
)
def test_company_facts_are_not_salary(line):
    assert parse_salary(line) == (None, None, "", "")


def test_headcount_with_currency_is_not_salary_range():
    salary_min, salary_max, _, _ = parse_salary("200-300 клиентов, бонус в ₽")
    assert (salary_min, salary_max) != (200000, 300000)


def test_salary_found_after_funding_line():
    text = "Инвестиции — $120M+\nЗП: 4000–5000 EUR"
    assert parse_salary(text) == (4000, 5000, "EUR", "month")
    assert extract_salary_raw(text) == "ЗП: 4000–5000 EUR"


def test_no_remote_phrase_is_not_remote():
    assert parse_location("Алматы, офис, удаленки нет!") == "Алматы"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Product Managers Acme", True),
        ("Ищем продактов", True),
        ("Senior PM", True),
        ("Software Development Engineer", False),
        (
            "Designer в Acme\nДубай\nОпыт 2 года\nFigma\nПрототипы\nАнимации\nПортфолио\nCEO\n"
            "Ещё 200 вакансий для продактов",
            False,
        ),
    ],
)
def test_keyword_filter_matches_role_not_footer(text, expected):
    assert passes_keyword_filter(post(text), KEYWORDS) is expected


def test_keyword_filter_finds_role_below_company_intro():
    text = (
        "Мы — вымышленный финтех-стартап\n"
        "Работаем на рынке ЕС с 2020 года\n"
        "Команда 40 человек\n"
        "Офис в Белграде\n"
        "Ищем продакт менеджера на платежи\n"
        "Опыт от 3 лет"
    )
    assert passes_keyword_filter(post(text), KEYWORDS)


def test_digests_are_not_vacancies():
    assert not is_vacancy_post("🔥 **Подборка вакансий** **№ 123**\nProduct Manager в Monzo")
    assert not is_vacancy_post("💸** Сколько зарабатывают продакты?**")
    assert is_vacancy_post("**Product Manager в Monzo**")
