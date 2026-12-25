from __future__ import annotations

import re

_NESTED_LINK_RE = re.compile(r"\[\s*\[([^\[\]]*)\]\s*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\[\]]*)\]\([^)]*\)")
_URL_RE = re.compile(r"https?://\S+")
_EMPHASIS_RE = re.compile(r"\*+|__|~~|`")


def strip_markup(text: str) -> str:
    """Drop Telegram markdown: keep link labels, remove URLs and emphasis marks."""
    text = _NESTED_LINK_RE.sub(r"\1", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _URL_RE.sub("", text)
    return _EMPHASIS_RE.sub("", text)


_MULTIPLIERS: dict[str, int] = {
    "к": 1_000,
    "k": 1_000,
    "тыс": 1_000,
    "млн": 1_000_000,
    "million": 1_000_000,
    "mln": 1_000_000,
}

# Letters are not allowed around word markers: "руб" must not match "зарубежный".
_CURRENCY_RES: list[tuple[str, re.Pattern[str]]] = [
    ("RUB", re.compile(r"₽|(?<![a-zа-яё])(?:руб(?:л[а-яё]+)?|rub)(?![a-zа-яё])", re.IGNORECASE)),
    ("USD", re.compile(r"\$|(?<![a-zа-яё])usd(?![a-zа-яё])", re.IGNORECASE)),
    ("EUR", re.compile(r"€|(?<![a-zа-яё])(?:eur|euro|евро)(?![a-zа-яё])", re.IGNORECASE)),
    ("GBP", re.compile(r"£|(?<![a-zа-яё])gbp(?![a-zа-яё])", re.IGNORECASE)),
]

# Company facts (funding, valuation, headcount) that look like money but are not a salary.
_NOT_SALARY_RE = re.compile(
    r"инвестиц|раунд|оценк[аеиу] компани|привлекл|выручк|размер команды"
    r"|бюджет|оборот|прибыл|капитализац|валов|опцион"
    r"|funding|valuation|revenue|series [a-e]\b"
    r"|\b(?:arr|gmv|tam|sam|raised|raising)\b",
    re.IGNORECASE,
)

_NUM = r"\d{1,3}(?:[   ]\d{3})+|\d{1,3}(?:,\d{3})+|\d+\.\d+|\d+"
_MULT = r"\s*(млн|тыс|million|mln|к|k)(?:яч[а-яё]*)?(?![a-zа-яё])\.?"
_RANGE_SEP = r"\s*(?:[-–—]|\.\.\.?|до)\s*"

_RANGE_RE = re.compile(rf"({_NUM})(?:{_MULT})?{_RANGE_SEP}({_NUM})(?:{_MULT})?", re.IGNORECASE)
_FROM_RE = re.compile(
    rf"(?<![а-яёa-z])(?:от|from)(?![a-zа-яё])\s*({_NUM})(?:{_MULT})?", re.IGNORECASE
)
_TO_RE = re.compile(rf"(?:до|up to)\s*({_NUM})(?:{_MULT})?", re.IGNORECASE)
_SINGLE_RE = re.compile(rf"({_NUM})(?:{_MULT})?", re.IGNORECASE)

_MIN_SINGLE_SALARY = 1000
_MIN_SALARY = 300
_MAX_SALARY_BY_CCY: dict[str, int] = {
    "RUB": 20_000_000,
    "USD": 2_000_000,
    "EUR": 2_000_000,
    "GBP": 2_000_000,
}
_DEFAULT_MAX_SALARY = 2_000_000

_YEAR_MARKERS = ("/year", "/yr", "per year", "в год", "годов", "annual", "/ year")
_MONTH_MARKERS = ("/month", "/mo", "per month", "в месяц", "/ month", "в мес")


def _to_int(num: str, mult: str | None) -> int:
    value = float(re.sub(r"[   ,]", "", num))
    if mult:
        value *= _MULTIPLIERS.get(mult.lower(), 1)
    return int(round(value))


def _detect_currency(line_lower: str) -> str:
    for currency, pattern in _CURRENCY_RES:
        if pattern.search(line_lower):
            return currency
    return ""


def _detect_period(line_lower: str, currency: str, amount: int | None) -> str:
    if any(m in line_lower for m in _YEAR_MARKERS):
        return "year"
    if any(m in line_lower for m in _MONTH_MARKERS):
        return "month"
    if currency == "RUB":
        return "month"
    if currency in ("USD", "EUR", "GBP") and amount is not None:
        return "year" if amount >= 50000 else "month"
    return ""


def salary_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in strip_markup(text).splitlines()
        if _detect_currency(line.lower()) and not _NOT_SALARY_RE.search(line)
    ]


def extract_salary_raw(text: str) -> str:
    lines = salary_lines(text)
    parsed = (line for line in lines if parse_salary(line)[2])
    return next(parsed, lines[0] if lines else "")


def parse_salary(text: str) -> tuple[int | None, int | None, str, str]:
    for line in salary_lines(text):
        low = line.lower()
        currency = _detect_currency(low)
        if not currency:
            continue

        salary_min: int | None = None
        salary_max: int | None = None

        match = _RANGE_RE.search(line)
        if match:
            num1, mult1, num2, mult2 = match.groups()
            salary_min = _to_int(num1, mult1 or mult2)
            salary_max = _to_int(num2, mult2 or mult1)
        else:
            m_from = _FROM_RE.search(line)
            m_to = _TO_RE.search(line)
            if m_from:
                salary_min = _to_int(m_from.group(1), m_from.group(2))
            if m_to:
                salary_max = _to_int(m_to.group(1), m_to.group(2))
            if salary_min is None and salary_max is None:
                m_single = _SINGLE_RE.search(line)
                if m_single:
                    value = _to_int(m_single.group(1), m_single.group(2))
                    if value >= _MIN_SINGLE_SALARY:
                        salary_min = salary_max = value

        if salary_min is None and salary_max is None:
            continue
        if salary_min is not None and salary_max is not None and salary_min > salary_max:
            salary_min, salary_max = salary_max, salary_min
        amount = salary_max or salary_min
        if amount is None or amount < _MIN_SALARY:
            continue
        max_salary = _MAX_SALARY_BY_CCY.get(currency, _DEFAULT_MAX_SALARY)
        if (salary_min or 0) > max_salary or (salary_max or 0) > max_salary:
            continue
        period = _detect_period(low, currency, amount)
        return salary_min, salary_max, currency, period

    return None, None, "", ""


def to_eur_month(
    amount: int | None, currency: str | None, period: str | None, rates: dict[str, float]
) -> int | None:
    if amount is None or not currency:
        return None
    rate = rates.get(currency.upper())
    if rate is None:
        return None
    eur = amount * rate
    if period == "year":
        eur /= 12
    return round(eur)


_PERIOD_CANONICAL: dict[str, str] = {
    **dict.fromkeys(("year", "yearly", "annual", "annually", "год", "в год", "pa", "p.a."), "year"),
    **dict.fromkeys(("month", "monthly", "мес", "в месяц", "mo"), "month"),
}


def normalize_period(period: str | None) -> str | None:
    if not period:
        return None
    return _PERIOD_CANONICAL.get(period.strip().lower())


_CITIES: dict[str, tuple[str, ...]] = {
    "Moscow": ("москва", "moscow", "мск"),
    "Saint Petersburg": ("санкт-петербург", "петербург", "спб", "saint petersburg", "st. petersburg"),
    "Novosibirsk": ("новосибирск", "novosibirsk"),
    "Yekaterinburg": ("екатеринбург", "yekaterinburg", "ekaterinburg"),
    "Kazan": ("казань", "kazan"),
    "Nizhny Novgorod": ("нижний новгород", "nizhny novgorod"),
    "Minsk": ("минск", "minsk"),
    "Almaty": ("алматы", "almaty"),
    "Astana": ("астана", "astana"),
    "Tashkent": ("ташкент", "tashkent"),
    "Yerevan": ("ереван", "yerevan"),
    "Tbilisi": ("тбилиси", "tbilisi"),
    "Belgrade": ("белград", "belgrade"),
    "Berlin": ("берлин", "berlin"),
    "London": ("лондон", "london"),
    "Amsterdam": ("амстердам", "amsterdam"),
    "Warsaw": ("варшава", "warsaw"),
    "Barcelona": ("барселона", "barcelona"),
    "Limassol": ("лимассол", "limassol"),
    "Nicosia": ("никосия", "nicosia"),
    "Dubai": ("дубай", "dubai"),
    "New York": ("нью-йорк", "new york", "nyc"),
    "San Francisco": ("сан-франциско", "san francisco"),
}

_REMOTE_MARKERS = ("remote", "удалённо", "удаленно", "удалёнк", "удаленк", "удалённая", "удаленная",
                   "удалённый", "удаленный")
_NO_REMOTE_RE = re.compile(r"(?:без удал[её]нки|удал[её]нк[аи] нет)", re.IGNORECASE)
_HYBRID_MARKERS = ("hybrid", "гибрид")
_OFFICE_MARKERS = ("офис", "office", "on-site", "onsite")
_RELOCATION_MARKERS = ("relocation", "релокация", "релокейшн", "релок")

_LOCATION_LINE_RE = re.compile(
    r"(?:\b(?:локация|location|город|city)\b|📍)(?:\s+на выбор)?\s*[:\-]?\s*(.+)", re.IGNORECASE
)


def parse_location(text: str) -> str:
    text = _NO_REMOTE_RE.sub("", strip_markup(text))
    for line in text.splitlines():
        m = _LOCATION_LINE_RE.search(line)
        if m:
            value = m.group(1).strip().strip(".;,")
            if value:
                return value

    low = text.lower()
    city = next((name for name, aliases in _CITIES.items() if any(a in low for a in aliases)), "")
    remote = any(m in low for m in _REMOTE_MARKERS)
    hybrid = any(m in low for m in _HYBRID_MARKERS)

    if city and remote:
        return f"{city} / remote"
    if city and hybrid:
        return f"{city} / hybrid"
    if city:
        return city
    if remote:
        return "Remote"
    if hybrid:
        return "Hybrid"
    if any(m in low for m in _RELOCATION_MARKERS):
        return "Relocation"
    if any(m in low for m in _OFFICE_MARKERS):
        return "Office"
    return ""


_POSITION_LINE_RE = re.compile(
    r"^\W*(?:(?:открыта|открытая|наша|новая|open)\s+)?"
    r"(?:позиция|должность|вакансия|role|position)\s*[:\-–—]\s*(.+)",
    re.IGNORECASE,
)
_COMPANY_LINE_RE = re.compile(r"(?:\b(?:компания|company)\b|🏢)\s*[:\-–—]\s*(.+)", re.IGNORECASE)
# Without a separator ("Компания Acme") only a short capitalized name counts, not a sentence.
_COMPANY_BARE_RE = re.compile(r"^\W*(?:(?i:компания|company)\b|🏢)\s*([A-ZА-ЯЁ0-9«\"].*)$")
_COMPANY_BARE_MAX_WORDS = 5
_TITLE_COMPANY_RE = re.compile(r"^(.+)\s(?:в|во|at|@)\s+([A-ZА-ЯЁ0-9«\"].{0,59})$")

_LINK_PLACEHOLDERS = frozenset({"ссылка", "тут", "здесь", "по ссылке", "link", "here"})
_NOT_VACANCY_RE = re.compile(r"подборка|дайджест|digest|сколько зарабатыва", re.IGNORECASE)

_DECOR_RE = re.compile(r"[*_#`>\[\]]+")
_LEADING_DECOR_RE = re.compile(r"^[^\w(«\"]+")


def _clean_line(line: str) -> str:
    cleaned = re.sub(r"\s+", " ", _DECOR_RE.sub("", line))
    cleaned = _LEADING_DECOR_RE.sub("", cleaned)
    return cleaned.strip(" \t-–—•:|")


def _title_line(text: str) -> str:
    return next((v for v in map(_clean_line, strip_markup(text).splitlines()) if v), "")


def _split_title(title: str) -> tuple[str, str]:
    """Split "Product Manager в Acme" into position and company."""
    m = _TITLE_COMPANY_RE.match(title)
    if not m:
        return title, ""
    company = m.group(2).strip()
    low = company.lower()
    if any(low.startswith(alias) for aliases in _CITIES.values() for alias in aliases):
        return title, ""
    return m.group(1).strip(), company


def _explicit_company(text: str) -> str:
    for line in strip_markup(text).splitlines():
        m = _COMPANY_LINE_RE.search(line)
        if m:
            value = _clean_line(m.group(1))
            if value:
                return value
        m = _COMPANY_BARE_RE.match(line)
        if m:
            value = _clean_line(m.group(1))
            if value and len(value.split()) <= _COMPANY_BARE_MAX_WORDS:
                return value
    return ""


def extract_position(text: str) -> str:
    for line in strip_markup(text).splitlines():
        m = _POSITION_LINE_RE.search(line)
        if m:
            value = _clean_line(m.group(1))
            if value and value.lower() not in _LINK_PLACEHOLDERS:
                return value[:120]

    position, _ = _split_title(_title_line(text))
    company = _explicit_company(text)
    if company and position.lower().endswith(" " + company.lower()):
        position = position[: -len(company)].rstrip(" -–—|,")
    return position[:120]


def extract_company(text: str) -> str:
    company = _explicit_company(text) or _split_title(_title_line(text))[1]
    return company[:120]


def is_vacancy_post(text: str) -> bool:
    """False for digests and salary round-ups, which are not a single vacancy."""
    return not _NOT_VACANCY_RE.search(_title_line(text))
