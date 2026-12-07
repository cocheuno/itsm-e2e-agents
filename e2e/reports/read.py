"""Table reads that do not load the dictionary cache.

The dictionary cache is filled only for the account that primes it. The case
export and the metrics report do not open that account. They call the parent
get_table so a runtime user can read the fields that user already reads.
"""

from __future__ import annotations

from typing import Any

from cm_agents.servicenow.client import ServiceNowClient, ServiceNowError

from e2e.instance import http_failure


def rows(
    client: Any,
    table: str,
    query: str,
    fields: list[str],
    *,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Read up to ``limit`` rows. A short page ends the read."""
    found: list[dict[str, Any]] = []
    offset = 0
    while len(found) < limit:
        page_size = min(100, limit - len(found))
        try:
            page = ServiceNowClient.get_table(
                client,
                table,
                query=query,
                fields=fields,
                limit=page_size,
                offset=offset,
            )
        except ServiceNowError as exc:
            raise http_failure(table, exc) from None
        found.extend(page)
        if len(page) < page_size:
            break
        offset += len(page)
    return found[:limit]
