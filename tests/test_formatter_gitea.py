"""Tests for the Gitea/Forgejo webhook formatter."""

from matrix_webhook_bridge.formatters import SERVICES
from matrix_webhook_bridge.formatters.gitea import format_gitea

_REPO = {
    "full_name": "acme/webapp",
    "html_url": "https://git.example.org/acme/webapp",
}


def test_registered_under_gitea_and_forgejo():
    assert SERVICES["gitea"] is format_gitea
    assert SERVICES["forgejo"] is format_gitea


def test_format_push_with_commits():
    payload = {
        "ref": "refs/heads/main",
        "before": "1111111111111111111111111111111111111111",
        "after": "abcdef1234567890abcdef1234567890abcdef12",  # pragma: allowlist secret
        "compare_url": "https://git.example.org/acme/webapp/compare/1111111...abcdef1",
        "repository": _REPO,
        "pusher": {"login": "alice"},
        "commits": [
            {
                "id": "abcdef1234567890",  # pragma: allowlist secret
                "message": "fix: handle empty body\n\nDetailed body line",
                "url": "https://git.example.org/acme/webapp/commit/abcdef1234567890",
            },
            {
                "id": "9876543210fedcba",  # pragma: allowlist secret
                "message": "test: add regression case",
                "url": "https://git.example.org/acme/webapp/commit/9876543210fedcba",
            },
        ],
    }

    [(plain, html)] = format_gitea(payload)

    assert "🔨 [acme/webapp] alice pushed 2 commits to main" in plain
    assert "- abcdef1 fix: handle empty body" in plain
    assert "Detailed body line" not in plain
    assert "- 9876543 test: add regression case" in plain
    assert 'href="https://git.example.org/acme/webapp/compare/1111111...abcdef1"' in html
    assert "<code>main</code>" in html
    assert 'href="https://git.example.org/acme/webapp/commit/abcdef1234567890"' in html


def test_format_push_truncates_commits_and_uses_total_commits():
    commits = [
        {
            "id": f"{i:07d}abcdef",
            "message": f"commit {i}",
            "url": f"https://git.example.org/acme/webapp/commit/{i}",
        }
        for i in range(7)
    ]
    payload = {
        "ref": "refs/heads/release",
        "total_commits": 9,
        "commits": commits,
        "repository": _REPO,
        "pusher": {"username": "bob"},
    }

    [(plain, html)] = format_gitea(payload)

    assert "bob pushed 9 commits to release" in plain
    assert "commit 4" in plain
    assert "commit 5" not in plain
    assert "... and 4 more" in plain
    assert "and 4 more" in html


def test_format_push_branch_deletion():
    payload = {
        "ref": "refs/heads/old-feature",
        "before": "abcdef1234567890abcdef1234567890abcdef12",  # pragma: allowlist secret
        "after": "0" * 40,
        "commits": [],
        "repository": _REPO,
        "sender": {"login": "carol"},
    }

    [(plain, html)] = format_gitea(payload)

    assert plain == "🗑️ [acme/webapp] carol deleted branch old-feature"
    assert "deleted branch <code>old-feature</code>" in html


def test_format_pull_request_opened_and_merged():
    base_payload = {
        "action": "opened",
        "number": 42,
        "repository": _REPO,
        "sender": {"login": "alice"},
        "pull_request": {
            "number": 42,
            "title": "Add Forgejo support",
            "html_url": "https://git.example.org/acme/webapp/pulls/42",
            "merged": False,
            "head": {"ref": "feat/forgejo"},
            "base": {"ref": "main"},
        },
    }

    [(plain_open, html_open)] = format_gitea(base_payload)
    assert plain_open == (
        "🟢 [acme/webapp] PR #42 opened by alice: Add Forgejo support (feat/forgejo -> main)"
    )
    assert 'href="https://git.example.org/acme/webapp/pulls/42"' in html_open
    assert "<code>feat/forgejo</code> → <code>main</code>" in html_open

    merged_payload = {
        **base_payload,
        "action": "closed",
        "pull_request": {**base_payload["pull_request"], "merged": True},
    }
    [(plain_merged, html_merged)] = format_gitea(merged_payload)
    assert plain_merged.startswith("🟣 [acme/webapp] PR #42 merged by alice:")
    assert "merged" in html_merged


def test_format_pull_request_closed_without_merge():
    payload = {
        "action": "closed",
        "number": 12,
        "repository": _REPO,
        "sender": {"login": "dave"},
        "pull_request": {
            "number": 12,
            "title": "Experimental change",
            "merged": False,
        },
    }

    [(plain, html)] = format_gitea(payload)
    assert plain.startswith("🔴 [acme/webapp] PR #12 closed by dave: Experimental change")
    assert "#e74c3c" in html


def test_format_issue_opened_and_closed():
    payload = {
        "action": "opened",
        "repository": _REPO,
        "sender": {"login": "erin"},
        "issue": {
            "number": 7,
            "title": "Crash on empty config",
            "html_url": "https://git.example.org/acme/webapp/issues/7",
        },
    }

    [(plain, html)] = format_gitea(payload)
    assert plain == "🟢 [acme/webapp] Issue #7 opened by erin: Crash on empty config"
    assert 'href="https://git.example.org/acme/webapp/issues/7"' in html

    closed = {**payload, "action": "closed"}
    [(plain_closed, _)] = format_gitea(closed)
    assert plain_closed.startswith("✅ [acme/webapp] Issue #7 closed by erin:")


def test_format_issue_and_pr_comment():
    issue_comment = {
        "action": "created",
        "repository": _REPO,
        "sender": {"login": "frank"},
        "issue": {
            "number": 7,
            "title": "Crash on empty config",
            "html_url": "https://git.example.org/acme/webapp/issues/7",
        },
        "comment": {
            "body": "Looks fixed in v1.2.\nMore context",
            "html_url": "https://git.example.org/acme/webapp/issues/7#issuecomment-99",
            "user": {"login": "frank"},
        },
    }

    [(plain, html)] = format_gitea(issue_comment)
    assert "💬 [acme/webapp] frank commented on Issue #7: Crash on empty config" in plain
    assert "Looks fixed in v1.2." in plain
    assert 'href="https://git.example.org/acme/webapp/issues/7#issuecomment-99"' in html

    pr_comment = {
        **issue_comment,
        "is_pull": True,
    }
    [(pr_plain, _)] = format_gitea(pr_comment)
    assert "commented on PR #7" in pr_plain


def test_format_release_published_and_prerelease():
    payload = {
        "action": "published",
        "repository": _REPO,
        "sender": {"login": "grace"},
        "release": {
            "tag_name": "v2.0.0-rc1",
            "name": "Version 2.0 RC1",
            "body": "Highlights: faster startup\n\nFull changelog...",
            "html_url": "https://git.example.org/acme/webapp/releases/tag/v2.0.0-rc1",
            "prerelease": True,
            "draft": False,
        },
    }

    [(plain, html)] = format_gitea(payload)
    assert (
        "🚀 [acme/webapp] Release Version 2.0 RC1 v2.0.0-rc1 published (pre-release) by grace"
        in plain
    )
    assert "Highlights: faster startup" in plain
    assert 'href="https://git.example.org/acme/webapp/releases/tag/v2.0.0-rc1"' in html
    assert "<code>v2.0.0-rc1</code>" in html


def test_format_unknown_or_minimal_payload_does_not_crash():
    [(plain, html)] = format_gitea(
        {"repository": _REPO, "action": "created", "sender": {"login": "zoe"}}
    )
    assert plain == "🔔 [acme/webapp] Gitea/Forgejo created event by zoe"
    assert "Gitea/Forgejo created event by zoe" in html

    [(empty_plain, empty_html)] = format_gitea({})
    assert empty_plain == "🔔 [?] Gitea/Forgejo webhook event"
    assert "webhook event" in empty_html


def test_format_gitea_escapes_html_and_rejects_non_http_urls():
    payload = {
        "action": "opened",
        "repository": {
            "full_name": 'org/<script>alert("r")</script>',
            "html_url": "javascript:alert(1)",
        },
        "sender": {"login": '<img src=x onerror="alert(2)">'},
        "issue": {
            "number": 99,
            "title": '<b>XSS</b> "quoted"',
            "html_url": 'https://git.example.org/i/99" onclick="alert(3)',
        },
    }

    [(plain, html)] = format_gitea(payload)

    assert '<script>alert("r")</script>' in plain
    assert "<script>" not in html
    assert "<img" not in html
    assert 'onclick="alert' not in html
    assert "javascript:" not in html
    assert "&lt;b&gt;XSS&lt;/b&gt;" in html


def test_format_gitea_handles_explicit_null_and_bool_fields():
    [(push_plain, push_html)] = format_gitea(
        {
            "ref": None,
            "after": None,
            "total_commits": True,
            "commits": [{"id": None, "message": None}],
            "repository": _REPO,
            "pusher": {"login": "alice"},
        }
    )
    assert "pushed 1 commit to ?" in push_plain
    assert "- (no message)" in push_plain
    assert "None" not in push_plain
    assert "True" not in push_plain
    assert "None" not in push_html
    assert "True" not in push_html

    [(pr_plain, pr_html)] = format_gitea(
        {
            "action": "opened",
            "number": None,
            "repository": _REPO,
            "sender": {"login": "alice"},
            "pull_request": {"number": None, "title": None},
        }
    )
    assert "] PR opened by alice: (untitled)" in pr_plain
    assert "PR PR" not in pr_plain
    assert "PR PR" not in pr_html
    assert "None" not in pr_plain
    assert "None" not in pr_html

    [(comment_plain, comment_html)] = format_gitea(
        {
            "action": "created",
            "repository": _REPO,
            "sender": {"login": "alice"},
            "issue": {"number": 5, "title": None},
            "comment": {"body": None, "user": {"login": "alice"}},
        }
    )
    assert "(untitled)" in comment_plain
    assert "None" not in comment_plain
    assert "None" not in comment_html

    [(rel_plain, rel_html)] = format_gitea(
        {
            "action": None,
            "repository": _REPO,
            "sender": {"login": "alice"},
            "release": {"tag_name": None, "name": None, "body": None},
        }
    )
    assert "Release (untitled) published by alice" in rel_plain
    assert "None" not in rel_plain
    assert "None" not in rel_html


def test_format_issue_comment_edited_and_deleted_uses_sender():
    base = {
        "repository": _REPO,
        "sender": {"login": "moderator"},
        "issue": {
            "number": 7,
            "title": "Crash on empty config",
            "html_url": "https://git.example.org/acme/webapp/issues/7",
        },
        "comment": {
            "body": "Original text",
            "html_url": "https://git.example.org/acme/webapp/issues/7#issuecomment-99",
            "user": {"login": "frank"},
        },
    }

    [(edited_plain, edited_html)] = format_gitea({**base, "action": "edited"})
    assert "moderator edited a comment on Issue #7: Crash on empty config" in edited_plain
    assert "Original text" in edited_plain
    assert "moderator edited a comment on" in edited_html

    [(deleted_plain, deleted_html)] = format_gitea({**base, "action": "deleted"})
    assert deleted_plain == (
        "💬 [acme/webapp] moderator deleted a comment on Issue #7: Crash on empty config"
    )
    assert "Original text" not in deleted_plain
    assert "Original text" not in deleted_html


def test_format_push_tag_deletion_and_single_commit_link_fallback():
    [(tag_plain, tag_html)] = format_gitea(
        {
            "ref": "refs/tags/v1.0.0",
            "before": "1" * 64,
            "after": "0" * 64,
            "commits": [],
            "repository": _REPO,
            "sender": {"login": "carol"},
        }
    )
    assert tag_plain == "🗑️ [acme/webapp] carol deleted tag v1.0.0"
    assert "deleted tag <code>v1.0.0</code>" in tag_html

    [(single_plain, single_html)] = format_gitea(
        {
            "ref": "refs/tags/v1.0.1",
            "repository": _REPO,
            "pusher": {"login": "alice"},
            "commits": [
                {
                    "id": "11111112222222",
                    "message": "chore: tag v1.0.1",
                    "url": "https://git.example.org/acme/webapp/commit/1111111",
                }
            ],
        }
    )
    assert "alice pushed 1 commit to v1.0.1" in single_plain
    assert 'href="https://git.example.org/acme/webapp/commit/1111111">1 commit</a>' in single_html


def test_format_pr_comment_with_pull_request_field():
    payload = {
        "action": "created",
        "repository": _REPO,
        "sender": {"login": "frank"},
        "is_pull": True,
        "issue": {"number": 42, "title": "Add Forgejo support"},
        "pull_request": {"number": 42, "title": "Add Forgejo support"},
        "comment": {
            "body": "Nice work",
            "html_url": "https://git.example.org/acme/webapp/pulls/42#issuecomment-5",
        },
    }

    [(plain, html)] = format_gitea(payload)

    assert plain == "💬 [acme/webapp] frank commented on PR #42: Add Forgejo support\nNice work"
    assert 'href="https://git.example.org/acme/webapp/pulls/42#issuecomment-5"' in html


def test_format_create_and_delete_events():
    created = {
        "sha": "1" * 40,
        "ref": "feat/<x>",
        "ref_type": "branch",
        "repository": _REPO,
        "sender": {"login": "carol"},
    }
    [(plain, html)] = format_gitea(created)
    assert plain == "🌱 [acme/webapp] carol created branch feat/<x>"
    assert "created branch <code>feat/&lt;x&gt;</code>" in html

    deleted = {
        "ref": "v1.0.0",
        "ref_type": "tag",
        "pusher_type": "user",
        "repository": _REPO,
        "sender": {"login": "carol"},
    }
    [(plain, _)] = format_gitea(deleted)
    assert plain == "🗑️ [acme/webapp] carol deleted tag v1.0.0"


def test_format_push_new_tag_has_no_commit_count():
    [(plain, html)] = format_gitea(
        {
            "ref": "refs/tags/v1.0.0",
            "before": "0" * 40,
            "after": "1" * 40,
            "commits": [],
            "total_commits": 0,
            "head_commit": None,
            "repository": _REPO,
            "pusher": {"login": "alice"},
        }
    )
    assert plain == "🌱 [acme/webapp] alice created tag v1.0.0"
    assert "created tag <code>v1.0.0</code>" in html
