from __future__ import annotations

import logging
from datetime import datetime

from app.sources.base import FetchResult, SourceAdapter

logger = logging.getLogger(__name__)


class LinkedInAdapter(SourceAdapter):
    name = "linkedin"

    async def fetch(self, since: datetime) -> FetchResult:
        logger.info("LinkedInAdapter.fetch: not implemented, returning no postings")
        return FetchResult()
