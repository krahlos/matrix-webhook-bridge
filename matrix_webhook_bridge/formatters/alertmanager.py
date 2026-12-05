"""Formatter for Prometheus Alertmanager's webhook receiver.

Payload schema: https://prometheus.io/docs/alerting/latest/notifications/#webhook
"""

from datetime import UTC, datetime
from html import escape
from urllib.parse import quote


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
    """Format an Alertmanager webhook payload to Matrix messages.

    One payload is one Alertmanager group: its firing alerts become one message,
    its resolved alerts another. A single alert keeps the per-alert layout.
    """
    out = []
    external_url = data.get("externalURL", "")
    alerts = data.get("alerts", [])
    firing = [a for a in alerts if a["status"] == "firing"]
    resolved = [a for a in alerts if a["status"] != "firing"]
    for part in (firing, resolved):
        if len(part) == 1:
            out.append(_format_alert(part[0], external_url))
        elif part:
            out.append(_format_group(part, external_url))
    return out


def _format_alert(a: dict, external_url: str) -> tuple[str, str]:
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
    return plain, html


def _format_group(alerts: list[dict], external_url: str) -> tuple[str, str]:
    firing = alerts[0]["status"] == "firing"
    icon, color = ("🔥", "#e74c3c") if firing else ("✅", "#2ecc71")
    names = {a["labels"].get("alertname", "?") for a in alerts}
    title = f"{names.pop()} ({len(alerts)})" if len(names) == 1 else f"{len(alerts)} alerts"
    severity = "/".join(dict.fromkeys(a["labels"].get("severity", "").upper() for a in alerts))
    summaries = [
        a.get("annotations", {}).get("summary", a["labels"].get("alertname", "?")) for a in alerts
    ]
    descs = {a.get("annotations", {}).get("description", "") for a in alerts}
    desc = descs.pop() if len(descs) == 1 else ""

    def _key(ts: str) -> datetime:
        return _parse_time(ts) or datetime.max.replace(tzinfo=UTC)

    first_start = min((a.get("startsAt", "") for a in alerts), key=_key)
    starts_at = _format_time(first_start)
    resolved_after = ""
    if not firing:
        last_end = max((a.get("endsAt", "") for a in alerts), key=_key)
        resolved_after = _resolved_after(first_start, last_end)

    plain = f"{icon} [{severity}] {title}"
    plain += "".join(f"\n- {s}" for s in summaries)
    if starts_at and resolved_after:
        plain += f"\n(since {starts_at}, resolved after {resolved_after})"
    elif starts_at:
        plain += f"\n(since {starts_at})"

    html = f'<b><font color="{color}">{icon} [{escape(severity)}] {escape(title)}</font></b>'
    html += "<ul>" + "".join(f"<li>{escape(s)}</li>" for s in summaries) + "</ul>"
    if desc:
        html += f"<i>{escape(desc)}</i><br/>"
    if starts_at:
        html += f"Since: {escape(starts_at)}"
    if resolved_after:
        html += f"<br/>Resolved after {resolved_after}"
    if external_url:
        href = f"{external_url}/#/alerts"
        if len({a["labels"].get("alertname") for a in alerts}) == 1:
            href += "?filter=" + quote(f'{{alertname="{alerts[0]["labels"].get("alertname")}"}}')
        html += f'<br/><a href="{escape(href, quote=True)}">View in Alertmanager</a>'
    return plain, html
