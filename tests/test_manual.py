from app.sources.base import make_vacancy_id
from app.sources.manual import canonical_url


def test_strips_tracking_params():
    url = "https://example.com/jobs/1?utm_source=tg&utm_medium=post&gclid=xyz&fbclid=abc&yclid=1"
    assert canonical_url(url) == "https://example.com/jobs/1"


def test_keeps_significant_query():
    url = "https://boards.example.com/embed/job_app?gh_jid=123&utm_campaign=x"
    assert canonical_url(url) == "https://boards.example.com/embed/job_app?gh_jid=123"


def test_query_params_sorted_for_stability():
    assert canonical_url("https://example.com/j?b=2&a=1") == canonical_url("https://example.com/j?a=1&b=2")


def test_different_query_ids_stay_distinct():
    first = canonical_url("https://example.com/vacancy?id=123")
    second = canonical_url("https://example.com/vacancy?id=456")
    assert first != second
    assert make_vacancy_id("manual", first) != make_vacancy_id("manual", second)


def test_url_without_scheme_gets_https():
    assert canonical_url("example.com/jobs/1") == "https://example.com/jobs/1"


def test_trailing_slash_and_case_normalized():
    assert canonical_url("HTTPS://Example.COM/jobs/1/") == "https://example.com/jobs/1"
