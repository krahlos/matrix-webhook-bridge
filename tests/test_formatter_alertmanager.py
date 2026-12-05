import re

from matrix_webhook_bridge.formatters.alertmanager import format_alertmanager


def test_format_alertmanager_preserves_plain_text_message():
    payload = {
        "externalURL": "https://alerts.example",
        "alerts": [
            {
                "status": "firing",
                "labels": {"alertname": "DiskFull", "severity": "critical"},
                "annotations": {"summary": "Disk nearly full", "description": "Only 5% left"},
                "startsAt": "2026-05-02T00:00:00Z",
                "fingerprint": "abc123",
            }
        ],
    }

    [(plain, html)] = format_alertmanager(payload)

    assert plain == "🔥 [CRITICAL] Disk nearly full (since 2026-05-02 00:00 UTC)"
    assert "Disk nearly full" in html
    assert "Only 5% left" in html
    assert 'href="https://alerts.example/#/alerts?fingerprint=abc123"' in html


def test_format_alertmanager_escapes_html_and_href_values():
    payload = {
        "externalURL": 'https://alerts.example/?q=" onclick="alert(1)',
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "Fallback",
                    "severity": 'critical"><script>alert(1)</script>',
                },
                "annotations": {
                    "summary": '<img src=x onerror="alert(1)">',
                    "description": '<b onclick="alert(2)">details</b>',
                },
                "startsAt": '<time onmouseover="alert(3)">now</time>',
                "fingerprint": 'abc" onclick="alert(4)',
            }
        ],
    }

    [(plain, html)] = format_alertmanager(payload)

    assert '<img src=x onerror="alert(1)">' in plain
    assert '<img src=x onerror="alert(1)">' not in html
    assert '<b onclick="alert(2)">details</b>' not in html
    assert '<time onmouseover="alert(3)">now</time>' not in html
    assert 'onclick="alert' not in html
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in html
    assert "&lt;b onclick=&quot;alert(2)&quot;&gt;details&lt;/b&gt;" in html
    assert "&lt;time onmouseover=&quot;alert(3)&quot;&gt;now&lt;/time&gt;" in html
    href_match = re.search(r'<a href="([^"]*)">', html)
    assert href_match is not None
    assert href_match.group(1) == (
        "https://alerts.example/?q=&quot; onclick=&quot;alert(1)"
        "/#/alerts?fingerprint=abc&quot; onclick=&quot;alert(4)"
    )


def _alert(**overrides):
    alert = {
        "status": "firing",
        "labels": {"alertname": "DiskFull", "severity": "warning"},
        "annotations": {"summary": "Disk nearly full"},
        "startsAt": "2026-05-02T03:29:16.601234567Z",
        "endsAt": "0001-01-01T00:00:00Z",
        "fingerprint": "abc123",
    }
    alert.update(overrides)
    return alert


def test_format_alertmanager_shortens_since_and_converts_to_utc():
    alert = _alert(startsAt="2026-05-02T05:29:16+02:00")

    [(plain, html)] = format_alertmanager({"alerts": [alert]})

    assert plain.endswith("(since 2026-05-02 03:29 UTC)")
    assert "Since: 2026-05-02 03:29 UTC" in html


def test_format_alertmanager_keeps_unparseable_since_as_is():
    [(plain, _)] = format_alertmanager({"alerts": [_alert(startsAt="yesterday")]})

    assert plain.endswith("(since yesterday)")


def test_format_alertmanager_shows_duration_on_resolved():
    resolved = _alert(status="resolved", endsAt="2026-05-03T04:41:00Z")

    [(plain, html)] = format_alertmanager({"alerts": [resolved]})

    assert plain.endswith("(since 2026-05-02 03:29 UTC, resolved after 1d 1h 11m)")
    assert "Resolved after 1d 1h 11m" in html


def test_format_alertmanager_resolved_under_a_minute():
    resolved = _alert(status="resolved", endsAt="2026-05-02T03:29:50Z")

    [(plain, _)] = format_alertmanager({"alerts": [resolved]})

    assert plain.endswith("resolved after <1m)")


def test_format_alertmanager_firing_has_no_duration():
    [(plain, html)] = format_alertmanager({"alerts": [_alert()]})

    assert "resolved" not in plain
    assert "Resolved" not in html


def _probe(host, **overrides):
    return _alert(
        labels={"alertname": "ProbeFailed", "severity": "critical", "instance": host},
        annotations={"summary": f"Probe for {host} fails", "description": "Two probes failed"},
        fingerprint=host,
        **overrides,
    )


def test_format_alertmanager_one_message_per_group():
    payload = {
        "externalURL": "https://alerts.example",
        "alerts": [_probe("a.example.com"), _probe("b.example.com"), _probe("c.example.com")],
    }

    [(plain, html)] = format_alertmanager(payload)

    assert plain == (
        "🔥 [CRITICAL] ProbeFailed (3)\n"
        "- Probe for a.example.com fails\n"
        "- Probe for b.example.com fails\n"
        "- Probe for c.example.com fails\n"
        "(since 2026-05-02 03:29 UTC)"
    )
    assert html.count("<li>") == 3
    assert html.count("Two probes failed") == 1
    assert html.count("View in Alertmanager") == 1
    href = "https://alerts.example/#/alerts?filter=%7Balertname%3D%22ProbeFailed%22%7D"
    assert f'href="{href}"' in html


def test_format_alertmanager_splits_firing_and_resolved():
    payload = {
        "alerts": [
            _probe("a.example.com"),
            _probe("b.example.com", status="resolved", endsAt="2026-05-02T03:45:00Z"),
            _probe("c.example.com", status="resolved", endsAt="2026-05-02T03:59:00Z"),
        ]
    }

    [(firing_plain, _), (resolved_plain, resolved_html)] = format_alertmanager(payload)

    assert firing_plain.startswith("🔥 [CRITICAL] Probe for a.example.com fails")
    assert resolved_plain.startswith("✅ [CRITICAL] ProbeFailed (2)")
    assert "Resolved after 29m" in resolved_html


def test_format_alertmanager_group_with_mixed_alerts():
    other = _alert(
        labels={"alertname": "DiskFull", "severity": "warning"},
        annotations={"summary": "Disk nearly full", "description": "5% left"},
    )
    payload = {"externalURL": "https://alerts.example", "alerts": [_probe("a.example.com"), other]}

    [(plain, html)] = format_alertmanager(payload)

    assert plain.startswith("🔥 [CRITICAL/WARNING] 2 alerts\n")
    assert "Two probes failed" not in html
    assert "5% left" not in html
    assert 'href="https://alerts.example/#/alerts"' in html


def test_format_alertmanager_group_escapes_html():
    evil = _probe("a.example.com")
    evil["annotations"]["summary"] = '<img src=x onerror="alert(1)">'
    payload = {"alerts": [evil, _probe("b.example.com")]}

    [(_, html)] = format_alertmanager(payload)

    assert "<img" not in html
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in html
