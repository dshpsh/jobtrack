from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.sources.base import FetchResult, RawPosting, SourceAdapter

_TRACKING_PARAM_PREFIXES = ("utm_",)
_TRACKING_PARAMS = frozenset({"gclid", "fbclid", "yclid"})


def _is_tracking_param(name: str) -> bool:
    low = name.lower()
    return low in _TRACKING_PARAMS or low.startswith(_TRACKING_PARAM_PREFIXES)


def canonical_url(url: str) -> str:
    cleaned = url.strip()
    parts = urlsplit(cleaned)
    if not parts.netloc:
        parts = urlsplit(f"https://{cleaned}")
    path = parts.path.rstrip("/") or "/"
    params = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking_param(key)
    )
    query = urlencode(params)
    return urlunsplit((parts.scheme.lower() or "https", parts.netloc.lower(), path, query, ""))


class ManualAdapter(SourceAdapter):
    name = "manual"

    async def fetch(self, since: datetime) -> FetchResult:
        return FetchResult()

    @staticmethod
    def build_raw(url: str, text: str) -> RawPosting:
        canon = canonical_url(url)
        return RawPosting(
            source="manual",
            external_id=canon,
            url=canon,
            text=text,
            posted_at=datetime.now(timezone.utc),
        )
