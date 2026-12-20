import pytest

from app.normalize import (
    extract_position,
    normalize_period,
    parse_location,
    parse_salary,
    to_eur_month,
)


class TestParseSalary:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("ЗП: 200–300к руб на руки", (200000, 300000, "RUB", "month")),
            ("Вилка 200 000 — 300 000 ₽", (200000, 300000, "RUB", "month")),
            ("от 220 000 руб", (220000, None, "RUB", "month")),
            ("до 150к ₽", (None, 150000, "RUB", "month")),
            ("от 180 до 250 тыс руб", (180000, 250000, "RUB", "month")),
            ("180 тысяч руб", (180000, 180000, "RUB", "month")),
            ("$120k/year", (120000, 120000, "USD", "year")),
            ("$100k", (100000, 100000, "USD", "year")),
            ("до 4000 USD", (None, 4000, "USD", "month")),
            ("€60,000 per year", (60000, 60000, "EUR", "year")),
            ("2500–3500 EUR", (2500, 3500, "EUR", "month")),
            ("$90k-120k/year", (90000, 120000, "USD", "year")),
            ("180-250к ₽", (180000, 250000, "RUB", "month")),
            ("300 000 — 400 000 ₽ на руки", (300000, 400000, "RUB", "month")),
            ("5000 usd в месяц", (5000, 5000, "USD", "month")),
            ("ЗП до 1 млн руб", (None, 1000000, "RUB", "month")),
            ("1–1.5 млн руб на руки", (1000000, 1500000, "RUB", "month")),
            ("2 млн. руб в месяц", (2000000, 2000000, "RUB", "month")),
            ("Salary £90,000 per year", (90000, 90000, "GBP", "year")),
            ("£60k", (60000, 60000, "GBP", "year")),
            ("до 4000 GBP", (None, 4000, "GBP", "month")),
        ],
    )
    def test_corpus(self, text, expected):
        assert parse_salary(text) == expected

    def test_no_currency_marker_returns_empty(self):
        assert parse_salary("Зарплата обсуждается по итогам собеседования") == (None, None, "", "")

    def test_currency_line_without_numbers_returns_empty(self):
        assert parse_salary("Платим в $ конкурентно") == (None, None, "", "")

    def test_picks_salary_line_from_multiline_post(self):
        text = "Senior PM\nКомпания: Пример\nЛокация: Москва\nЗП: от 250 000 ₽\nОписание роли."
        assert parse_salary(text) == (250000, None, "RUB", "month")

    def test_swapped_range_is_normalized(self):
        salary_min, salary_max, _, _ = parse_salary("300-200к руб")
        assert (salary_min, salary_max) == (200000, 300000)

    @pytest.mark.parametrize("text", ["$3 млн", "25 млн руб", "от 5 млн EUR"])
    def test_absurd_amount_is_not_salary(self, text):
        assert parse_salary(text) == (None, None, "", "")


RATES = {"EUR": 1.0, "USD": 0.92, "RUB": 0.0098, "GBP": 1.17}


class TestToEurMonth:
    @pytest.mark.parametrize(
        "amount,currency,period,expected",
        [
            (120000, "USD", "year", 9200),
            (250000, "RUB", "month", 2450),
            (6000, "EUR", "month", 6000),
            (60000, "EUR", "year", 5000),
            (5000, "GBP", "month", 5850),
            (4000, "USD", "", 3680),
            (4000, "USD", None, 3680),
            (1234, "USD", "month", 1135),
            (100000, "RUB", "year", 82),
            (0, "EUR", "month", 0),
        ],
    )
    def test_corpus(self, amount, currency, period, expected):
        assert to_eur_month(amount, currency, period, RATES) == expected

    def test_unknown_currency_returns_none(self):
        assert to_eur_month(5000, "GEL", "month", RATES) is None

    def test_empty_currency_returns_none(self):
        assert to_eur_month(5000, "", "month", RATES) is None

    def test_none_amount_returns_none(self):
        assert to_eur_month(None, "USD", "month", RATES) is None

    def test_empty_rates_returns_none(self):
        assert to_eur_month(5000, "EUR", "month", {}) is None

    @pytest.mark.parametrize(
        "amount,currency,period,expected",
        [
            (5000, "usd", "year", 383),
            (6000, "eur", "month", 6000),
            (250000, "rub", "month", 2450),
        ],
    )
    def test_lowercase_currency_converts(self, amount, currency, period, expected):
        assert to_eur_month(amount, currency, period, RATES) == expected

    def test_none_currency_returns_none(self):
        assert to_eur_month(5000, None, "month", RATES) is None


class TestNormalizePeriod:
    @pytest.mark.parametrize(
        "value,expected",
        [
            ("year", "year"),
            ("yearly", "year"),
            ("annual", "year"),
            ("annually", "year"),
            ("Annual", "year"),
            ("год", "year"),
            ("в год", "year"),
            ("pa", "year"),
            ("p.a.", "year"),
            ("month", "month"),
            ("monthly", "month"),
            ("мес", "month"),
            ("в месяц", "month"),
            ("mo", "month"),
            ("", None),
            (None, None),
            ("quarter", None),
        ],
    )
    def test_corpus(self, value, expected):
        assert normalize_period(value) == expected

    def test_annual_salary_is_divided_by_12(self):
        assert to_eur_month(120000, "USD", normalize_period("annual"), RATES) == 9200
        assert to_eur_month(120000, "USD", normalize_period("год"), RATES) == 9200


class TestParseLocation:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("Локация: Москва, гибрид", "Москва, гибрид"),
            ("Location: Remote", "Remote"),
            ("📍 Санкт-Петербург", "Санкт-Петербург"),
            ("Ищем продакта (Казань), офис", "Казань"),
            ("Полностью удалённо, команда распределённая", "Remote"),
            ("Ищем PM в Amsterdam, формат hybrid", "Амстердам / hybrid"),
            ("Moscow office, remote days possible", "Москва / remote"),
            ("Possible relocation package", "Relocation"),
            ("Просто текст без локации", ""),
        ],
    )
    def test_corpus(self, text, expected):
        assert parse_location(text) == expected


class TestExtractPosition:
    def test_first_nonempty_line(self):
        assert extract_position("\n\nSenior Product Manager\nКомпания: X") == "Senior Product Manager"

    def test_explicit_position_marker(self):
        text = "Ищем человека!\nПозиция: Product Owner\nЛокация: Москва"
        assert extract_position(text) == "Product Owner"

    def test_role_marker(self):
        assert extract_position("Hiring!\nRole: Staff PM") == "Staff PM"

    def test_strips_decorations(self):
        assert extract_position("**Senior PM** в команду") == "Senior PM в команду"

    def test_empty_text(self):
        assert extract_position("") == ""
