"""Formatter for Prometheus Alertmanager's webhook receiver.

Payload schema: https://prometheus.io/docs/alerting/latest/notifications/#webhook
"""

from datetime import UTC, datetime
from html import escape


def _parse_time(ts: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return dt if dt.tzinfo else None


def _format_time(ts: str) -> str:
    """Return ts as "2026-01-01 03:29 UTC", or unchanged if it does not parse."""
    dt = _parse_time(ts)
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if dt else ts


def _resolved_after(starts_at: str, ends_at: str) -> str:
    """Return the alert's duration as "1d 2h 5m", or "" if it cannot be computed."""
    start, end = _parse_time(starts_at), _parse_time(ends_at)
    if not start or not end or end < start:
        return ""
    minutes = int((end - start).total_seconds() // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    parts = [f"{v}{unit}" for v, unit in ((days, "d"), (hours, "h"), (minutes, "m")) if v]
    return " ".join(parts) or "<1m"


def format_alertmanager(data: dict) -> list[tuple[str, str]]:
    """Format an Alertmanager webhook payload to a Matrix message."""
    out = []
    external_url = data.get("externalURL", "")
    for a in data.get("alerts", []):
        name = a["labels"].get("alertname", "?")
        severity = a["labels"].get("severity", "").upper()
        summary = a.get("annotations", {}).get("summary", name)
        desc = a.get("annotations", {}).get("description", "")
        starts_at = _format_time(a.get("startsAt", ""))
        fingerprint = a.get("fingerprint", "")
        firing = a["status"] == "firing"
        icon, color = ("🔥", "#e74c3c") if firing else ("✅", "#2ecc71")
        resolved_after = ""
        if not firing:
            resolved_after = _resolved_after(a.get("startsAt", ""), a.get("endsAt", ""))
        plain = f"{icon} [{severity}] {summary}"
        if starts_at and resolved_after:
            plain += f" (since {starts_at}, resolved after {resolved_after})"
        elif starts_at:
            plain += f" (since {starts_at})"

        escaped_severity = escape(severity)
        escaped_summary = escape(summary)
        escaped_desc = escape(desc)
        escaped_starts_at = escape(starts_at)
        escaped_href = escape(f"{external_url}/#/alerts?fingerprint={fingerprint}", quote=True)

        html = f'<b><font color="{color}">{icon} [{escaped_severity}] {escaped_summary}</font></b>'
        if desc:
            html += f"<br/><i>{escaped_desc}</i>"
        if starts_at:
            html += f"<br/>Since: {escaped_starts_at}"
        if resolved_after:
            html += f"<br/>Resolved after {resolved_after}"
        if fingerprint and external_url:
            html += f'<br/><a href="{escaped_href}">View in Alertmanager</a>'
        out.append((plain, html))
    return out
