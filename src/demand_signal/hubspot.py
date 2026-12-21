"""Writes signals to HubSpot as tasks. The only module that talks to HubSpot."""
from datetime import datetime, timedelta, timezone

import requests

from .signals import Anomaly, Outlook

BASE = "https://api.hubapi.com/crm/v3/objects/tasks"
WORKING_DAYS_TO_DUE = 2


def due_date(start: datetime, working_days: int = WORKING_DAYS_TO_DUE) -> datetime:
    """`working_days` Monday-to-Friday days after `start`."""
    due = start
    while working_days:
        due += timedelta(days=1)
        if due.weekday() < 5:
            working_days -= 1
    return due


def anomaly_task(a: Anomaly) -> dict:
    return _task(
        subject=f"[OSS demand] {a.library}: download {a.kind} on {a.day.isoformat()}",
        body=(
            f"{a.library} had {a.actual:,} PyPI downloads on {a.day.isoformat()}. "
            f"TimeGPT expected {a.low:,} to {a.high:,}. "
            "Check what shipped or was published that day."
        ),
        priority="HIGH",
    )


def outlook_task(o: Outlook, as_of: str) -> dict:
    body = (
        f"Last {o.horizon} days: {o.trailing:,} downloads. "
        f"TimeGPT point forecast for the next {o.horizon}: {o.forecast:,} ({o.change_pct:+.0f}%)."
    )
    if o.backtest_error_pct is not None:
        body += f" In backtests it missed the {o.horizon}-day total by {o.backtest_error_pct:.0f}% on average"
        body += ", so treat it as flat." if abs(o.change_pct) < o.backtest_error_pct else "."
    return _task(
        subject=f"[OSS demand] {o.library}: {o.horizon}-day outlook as of {as_of}", body=body, priority="MEDIUM"
    )


def _task(subject: str, body: str, priority: str) -> dict:
    return {
        "properties": {
            "hs_timestamp": due_date(datetime.now(timezone.utc)).isoformat(timespec="seconds"),  # the due date
            "hs_task_subject": subject,
            "hs_task_body": body,
            "hs_task_status": "NOT_STARTED",
            "hs_task_priority": priority,
            "hs_task_type": "TODO",
        }
    }


class HubSpot:
    def __init__(self, token: str, session: requests.Session | None = None, owner_id: str | None = None):
        if owner_id is not None and not owner_id.isdigit():
            raise ValueError(f"HubSpot owner id must be a number, got {owner_id!r}")
        self._session = session or requests.Session()
        self._headers = {"Authorization": f"Bearer {token}"}
        self._owner = {"hubspot_owner_id": owner_id} if owner_id else {}

    def _exists(self, subject: str) -> bool:
        query = {
            "filterGroups": [
                {"filters": [{"propertyName": "hs_task_subject", "operator": "EQ", "value": subject}]}
            ],
            "limit": 1,
        }
        r = self._session.post(f"{BASE}/search", json=query, headers=self._headers, timeout=30)
        r.raise_for_status()
        return r.json().get("total", 0) > 0

    def write(self, tasks: list[dict]) -> int:
        """Creates each task once: a rerun on the same day adds nothing. Returns how many were new."""
        created = 0
        for task in tasks:
            if self._exists(task["properties"]["hs_task_subject"]):
                continue
            task = {"properties": {**task["properties"], **self._owner}}
            r = self._session.post(BASE, json=task, headers=self._headers, timeout=30)
            r.raise_for_status()
            created += 1
        return created
