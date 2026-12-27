"""Formatter for Gitea and Forgejo webhooks.

Payload schema: https://docs.gitea.com/usage/webhooks / https://forgejo.org/docs/latest/user/webhooks/
"""

from html import escape
from typing import Any

_MAX_COMMITS = 5
_MAX_SNIPPET_LEN = 200
_ZERO_SHAS = {"0" * 40, "0" * 64}


def _first_line(text: str, max_len: int = _MAX_SNIPPET_LEN) -> str:
    line = text.strip().splitlines()[0].strip() if text and text.strip() else ""
    if len(line) > max_len:
        return line[: max_len - 1].rstrip() + "…"
    return line


def _safe_url(value: Any) -> str:
    if isinstance(value, str) and value.startswith(("http://", "https://")):
        return value
    return ""


def _html_link(url: str, label: str) -> str:
    escaped_label = escape(label)
    if url:
        return f'<a href="{escape(url, quote=True)}">{escaped_label}</a>'
    return escaped_label


def _user_name(user: Any) -> str:
    if not isinstance(user, dict):
        return ""
    for key in ("login", "username", "full_name", "name"):
        val = user.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _repo_info(data: dict[str, Any]) -> tuple[str, str]:
    repo = data.get("repository")
    if not isinstance(repo, dict):
        return "?", ""
    name = repo.get("full_name") or repo.get("name") or "?"
    url = _safe_url(repo.get("html_url") or repo.get("url"))
    return str(name), url


def _format_ref_change(
    repo: str, repo_url: str, actor: str, verb: str, ref_kind: str, ref_name: str
) -> tuple[str, str]:
    icon = "🗑️" if verb == "deleted" else "🌱"
    plain = f"{icon} [{repo}] {actor} {verb} {ref_kind} {ref_name}"
    html = (
        f"{icon} <b>[{_html_link(repo_url, repo)}]</b> {escape(actor)} "
        f"{verb} {escape(ref_kind)} <code>{escape(ref_name)}</code>"
    )
    return plain, html


def _format_create_delete(data: dict[str, Any], repo: str, repo_url: str) -> tuple[str, str]:
    # The two payloads carry no action; only the delete event has a pusher_type.
    verb = "deleted" if "pusher_type" in data else "created"
    actor = _user_name(data.get("sender")) or "someone"
    ref_kind = str(data.get("ref_type") or "ref")
    return _format_ref_change(repo, repo_url, actor, verb, ref_kind, str(data.get("ref") or "?"))


def _format_push(data: dict[str, Any], repo: str, repo_url: str) -> tuple[str, str]:
    raw_ref = str(data.get("ref") or "")
    if raw_ref.startswith("refs/heads/"):
        ref_kind, ref_name = "branch", raw_ref.removeprefix("refs/heads/")
    elif raw_ref.startswith("refs/tags/"):
        ref_kind, ref_name = "tag", raw_ref.removeprefix("refs/tags/")
    else:
        ref_kind, ref_name = "ref", raw_ref or "?"

    actor = _user_name(data.get("pusher")) or _user_name(data.get("sender")) or "someone"
    raw_commits = data.get("commits")
    commits: list[Any] = raw_commits if isinstance(raw_commits, list) else []
    total_commits = data.get("total_commits")
    if (
        isinstance(total_commits, bool)
        or not isinstance(total_commits, int)
        or total_commits < len(commits)
    ):
        total_commits = len(commits)

    after = str(data.get("after") or "")
    compare_url = _safe_url(data.get("compare_url"))
    if not compare_url and len(commits) == 1 and isinstance(commits[0], dict):
        compare_url = _safe_url(commits[0].get("url"))

    if after in _ZERO_SHAS and not commits:
        return _format_ref_change(repo, repo_url, actor, "deleted", ref_kind, ref_name)
    # Tag pushes never list commits, so a commit count would always read "0 commits".
    if str(data.get("before") or "") in _ZERO_SHAS and not commits:
        return _format_ref_change(repo, repo_url, actor, "created", ref_kind, ref_name)

    commit_word = "commit" if total_commits == 1 else "commits"
    plain_lines = [f"🔨 [{repo}] {actor} pushed {total_commits} {commit_word} to {ref_name}"]
    html_parts = [
        f"🔨 <b>[{_html_link(repo_url, repo)}]</b> {escape(actor)} pushed "
        f"{_html_link(compare_url, f'{total_commits} {commit_word}')} "
        f"to <code>{escape(ref_name)}</code>"
    ]

    shown = [c for c in commits[:_MAX_COMMITS] if isinstance(c, dict)]
    if shown:
        items_html: list[str] = []
        for commit in shown:
            sha = str(commit.get("id") or "")[:7]
            msg = _first_line(str(commit.get("message") or "")) or "(no message)"
            c_url = _safe_url(commit.get("url"))
            plain_lines.append(f"- {sha} {msg}" if sha else f"- {msg}")
            sha_html = (
                f"<code>{_html_link(c_url, sha)}</code> "
                if sha and c_url
                else (f"<code>{escape(sha)}</code> " if sha else "")
            )
            items_html.append(f"<li>{sha_html}{escape(msg)}</li>")

        remaining = total_commits - len(shown)
        if remaining > 0:
            plain_lines.append(f"... and {remaining} more")
            items_html.append(f"<li><i>… and {remaining} more</i></li>")
        html_parts.append("<ul>" + "".join(items_html) + "</ul>")

    return "\n".join(plain_lines), "".join(html_parts)


def _format_pull_request(data: dict[str, Any], repo: str, repo_url: str) -> tuple[str, str]:
    pr = data["pull_request"]
    action = str(data.get("action") or "updated")
    merged = bool(pr.get("merged"))
    if action == "closed" and merged:
        action = "merged"

    icon_map = {
        "opened": ("🟢", "#2ecc71"),
        "reopened": ("🟢", "#2ecc71"),
        "merged": ("🟣", "#8e44ad"),
        "closed": ("🔴", "#e74c3c"),
    }
    icon, color = icon_map.get(action, ("🔀", "#3498db"))

    number = data.get("number") or pr.get("number")
    ref_text = f"PR #{number}" if number is not None else "PR"
    title = _first_line(str(pr.get("title") or "")) or "(untitled)"
    pr_url = _safe_url(pr.get("html_url") or pr.get("url"))
    actor = _user_name(data.get("sender")) or _user_name(pr.get("user")) or "someone"

    head_ref = pr.get("head", {}).get("ref", "") if isinstance(pr.get("head"), dict) else ""
    base_ref = pr.get("base", {}).get("ref", "") if isinstance(pr.get("base"), dict) else ""
    branch_plain = f" ({head_ref} -> {base_ref})" if head_ref and base_ref else ""
    branch_html = (
        f" (<code>{escape(str(head_ref))}</code> → <code>{escape(str(base_ref))}</code>)"
        if head_ref and base_ref
        else ""
    )

    plain = f"{icon} [{repo}] {ref_text} {action} by {actor}: {title}{branch_plain}"
    html = (
        f'<b><font color="{color}">{icon} [{_html_link(repo_url, repo)}]</font></b> '
        f"{_html_link(pr_url, ref_text)} {escape(action)} by {escape(actor)}: "
        f"<b>{escape(title)}</b>{branch_html}"
    )
    return plain, html


def _format_issue(data: dict[str, Any], repo: str, repo_url: str) -> tuple[str, str]:
    issue = data["issue"]
    action = str(data.get("action") or "updated")
    number = issue.get("number") or data.get("number")
    num_label = f"#{number}" if number is not None else ""
    title = _first_line(str(issue.get("title") or "")) or "(untitled)"
    issue_url = _safe_url(issue.get("html_url") or issue.get("url"))
    actor = _user_name(data.get("sender")) or _user_name(issue.get("user")) or "someone"

    comment = data.get("comment")
    if isinstance(comment, dict):
        is_pr = bool(issue.get("pull_request") or data.get("is_pull"))
        kind = "PR" if is_pr else "Issue"
        c_actor = (
            _user_name(data.get("sender"))
            or _user_name(comment.get("user"))
            or _user_name(issue.get("user"))
            or "someone"
        )
        c_url = _safe_url(comment.get("html_url") or comment.get("url")) or issue_url
        comment_action = str(data.get("action") or "created")
        verb = {
            "created": "commented on",
            "edited": "edited a comment on",
            "deleted": "deleted a comment on",
        }.get(comment_action, f"{comment_action} comment on")
        snippet = "" if comment_action == "deleted" else _first_line(str(comment.get("body") or ""))
        ref_text = f"{kind} {num_label}".strip()
        plain = f"💬 [{repo}] {c_actor} {verb} {ref_text}: {title}"
        if snippet:
            plain += f"\n{snippet}"
        html = (
            f"💬 <b>[{_html_link(repo_url, repo)}]</b> {escape(c_actor)} {escape(verb)} "
            f"{_html_link(c_url, ref_text)}: <b>{escape(title)}</b>"
        )
        if snippet:
            html += f"<br/><i>{escape(snippet)}</i>"
        return plain, html

    icon_map = {
        "opened": ("🟢", "#2ecc71"),
        "reopened": ("🟢", "#2ecc71"),
        "closed": ("✅", "#8e44ad"),
    }
    icon, color = icon_map.get(action, ("📌", "#3498db"))
    ref_text = f"Issue {num_label}".strip()

    plain = f"{icon} [{repo}] {ref_text} {action} by {actor}: {title}"
    html = (
        f'<b><font color="{color}">{icon} [{_html_link(repo_url, repo)}]</font></b> '
        f"{_html_link(issue_url, ref_text)} {escape(action)} by {escape(actor)}: "
        f"<b>{escape(title)}</b>"
    )
    return plain, html


def _format_release(data: dict[str, Any], repo: str, repo_url: str) -> tuple[str, str]:
    release = data["release"]
    action = str(data.get("action") or "published")
    tag = str(release.get("tag_name") or "")
    name = _first_line(str(release.get("name") or "")) or tag or "(untitled)"
    rel_url = _safe_url(release.get("html_url") or release.get("url"))
    actor = _user_name(data.get("sender")) or _user_name(release.get("author")) or "someone"
    body = _first_line(str(release.get("body") or ""))

    flags: list[str] = []
    if release.get("draft"):
        flags.append("draft")
    if release.get("prerelease"):
        flags.append("pre-release")
    flag_suffix = f" ({', '.join(flags)})" if flags else ""

    tag_label = f" {tag}" if tag and tag != name else ""
    plain = f"🚀 [{repo}] Release {name}{tag_label} {action}{flag_suffix} by {actor}"
    if body:
        plain += f"\n{body}"

    html = f"🚀 <b>[{_html_link(repo_url, repo)}]</b> Release <b>{_html_link(rel_url, name)}</b>"
    if tag and tag != name:
        html += f" <code>{escape(tag)}</code>"
    html += f" {escape(action)}{escape(flag_suffix)} by {escape(actor)}"
    if body:
        html += f"<br/><i>{escape(body)}</i>"
    return plain, html


def format_gitea(data: dict[str, Any]) -> list[tuple[str, str]]:
    """Format a Gitea or Forgejo webhook payload to a Matrix message."""
    repo, repo_url = _repo_info(data)

    # Comments on a PR carry both `issue` and `pull_request`, so check for them first.
    if isinstance(data.get("issue"), dict) and isinstance(data.get("comment"), dict):
        return [_format_issue(data, repo, repo_url)]
    if isinstance(data.get("pull_request"), dict):
        return [_format_pull_request(data, repo, repo_url)]
    if isinstance(data.get("issue"), dict):
        return [_format_issue(data, repo, repo_url)]
    if isinstance(data.get("release"), dict):
        return [_format_release(data, repo, repo_url)]
    if "ref" in data and (
        "commits" in data or "head_commit" in data or "before" in data or "after" in data
    ):
        return [_format_push(data, repo, repo_url)]
    if "ref" in data and "ref_type" in data:
        return [_format_create_delete(data, repo, repo_url)]

    actor = _user_name(data.get("sender")) or _user_name(data.get("pusher"))
    action = str(data.get("action") or "").strip()
    summary = f"{action} event" if action else "webhook event"
    by_actor = f" by {actor}" if actor else ""
    plain = f"🔔 [{repo}] Gitea/Forgejo {summary}{by_actor}"
    html = (
        f"🔔 <b>[{_html_link(repo_url, repo)}]</b> Gitea/Forgejo "
        f"{escape(summary)}{escape(by_actor)}"
    )
    return [(plain, html)]
