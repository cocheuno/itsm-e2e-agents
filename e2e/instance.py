"""Open a ServiceNow client. Failure text keeps the status code and drops the host."""

from __future__ import annotations

from typing import Any

from cm_agents.servicenow.client import PdiAsleepError, ServiceNowClient, ServiceNowError

from e2e.errors import WorldError
from e2e.fields import confirm_query, dictionary_ready, prime
from e2e.settings import Settings


class CheckingClient(ServiceNowClient):
    """Reject a query field that is not on the table, and reject a direct delete."""

    def get_table(
        self,
        table: str,
        *,
        query: str | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        confirm_query(table, query)
        return super().get_table(table, query=query, **kwargs)

    def count(self, table: str, query: str | None = None) -> int:
        confirm_query(table, query)
        return super().count(table, query)

    def delete_record(self, table: str, sys_id: str) -> None:
        raise WorldError("delete must use delete_owned")


def open_client(settings: Settings, user: str, password: str) -> CheckingClient:
    client = CheckingClient(
        settings.sn_instance_url,
        user,
        password,
        secrets=settings.secret_values(),
        timeout=180,
    )
    if user == settings.sn_admin_user and not dictionary_ready():
        prime(client)
    return client


def http_failure(action: str, exc: ServiceNowError) -> WorldError:
    if isinstance(exc, PdiAsleepError):
        return WorldError(f"{action} failed because the instance returned a non-JSON response")
    code = exc.status_code if exc.status_code is not None else "none"
    return WorldError(f"{action} failed HTTP {code}")
