"""Generate Markdown reports of commits, PRs and issues for a GitHub repository.

Usage:
    python main.py <repo-url> --start YYYY-MM-DD --end YYYY-MM-DD [-o report.md]
    python main.py <repo-url> --start YYYY-MM-DD --weekly   # one report every 7 days until today
    python main.py --interactive
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime, time, timedelta, timezone

from github_client import GitHubClient, GitHubError, parse_repo_url


def parse_date(s: str) -> date:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(f"Invalid date '{s}', expected format YYYY-MM-DD")


def default_week() -> tuple[date, date]:
    """Previous week: Monday-Sunday."""
    today = date.today()
    end = today - timedelta(days=today.weekday() + 1)  # last Sunday
    start = end - timedelta(days=6)
    return start, end


def md_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def first_line(text: str, limit: int = 100) -> str:
    line = (text or "").strip().splitlines()[0] if (text or "").strip() else "(no message)"
    return line if len(line) <= limit else line[: limit - 1] + "…"


def fmt_dt(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return iso
    return dt.strftime("%Y-%m-%d %H:%M UTC")


URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
VID_EXT = {".mp4", ".mov", ".webm", ".mkv", ".avi"}


def extract_media(text: str) -> list[tuple[str, str]]:
    """Extracts (url, kind) of images/videos from a text. kind: img|video|media."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for url in URL_RE.findall(text or ""):
        url = url.rstrip(".,;:")
        if url in seen:
            continue
        path = url.split("?")[0].lower()
        ext = "." + path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else ""
        if ext in IMG_EXT:
            kind = "img"
        elif ext in VID_EXT:
            kind = "video"
        elif "user-attachments" in url or "/assets/" in url:
            kind = "media"  # GitHub attachment without extension (img or video)
        else:
            continue
        seen.add(url)
        found.append((url, kind))
    return found


def media_lines(urls_kinds: list[tuple[str, str]], indent: str = "  ") -> list[str]:
    labels = {"img": "![img]", "video": "[video]", "media": "[media]"}
    return [f"{indent}- {labels[k]}({u})" for u, k in urls_kinds]


def body_block(text: str, title: str = "Description", indent: str = "  ") -> list[str]:
    """Full text wrapped in a collapsible <details> block, lines quoted."""
    body = (text or "").strip()
    if not body:
        return []
    quoted = "\n".join(f"{indent}> {line}" if line.strip() else f"{indent}>" for line in body.splitlines())
    return [
        f"{indent}<details><summary>{title}</summary>",
        "",
        quoted,
        "",
        f"{indent}</details>",
    ]


def _commit_authors(commit: dict) -> str:
    info = commit.get("commit") or {}
    author = (info.get("author") or {}).get("name", "unknown")
    committer = (info.get("committer") or {}).get("name", "unknown")
    if author == committer:
        return author
    return f"{author} (committer: {committer})"


def _item_authors(item: dict) -> str:
    """Author + assignees of a PR or issue."""
    names = []
    user = (item.get("user") or {}).get("login")
    if user:
        names.append(user)
    for a in item.get("assignees") or []:
        login = (a or {}).get("login")
        if login and login not in names:
            names.append(login)
    return ", ".join(names) if names else "unknown"


def section_commits(commits: list[dict], html_url_base: str) -> list[str]:
    lines = [f"## Commits ({len(commits)})", ""]
    if not commits:
        lines.append("No commits in this period.")
        return lines
    for c in commits:
        sha = c["sha"]
        commit_info = c.get("commit") or {}
        msg = md_escape(first_line(commit_info.get("message", "")))
        authors = _commit_authors(c)
        url = c.get("html_url", f"{html_url_base}/commit/{sha}")
        date_str = fmt_dt((commit_info.get("committer") or {}).get("date", ""))
        lines.append(f"- [{sha[:7]}]({url}) {msg} — {authors}, {date_str}")
        lines += media_lines(extract_media(commit_info.get("message", "")))
        rest = "\n".join((commit_info.get("message") or "").strip().splitlines()[1:])
        lines += body_block(rest, "Full commit message")
    return lines


def section_pull_requests(prs: list[dict]) -> list[str]:
    lines = [f"## Pull Requests opened ({len(prs)})", ""]
    if not prs:
        lines.append("No pull requests opened in this period.")
        return lines
    for pr in prs:
        num, title = pr["number"], md_escape(first_line(pr.get("title", "")))
        state = pr.get("state", "?")
        merged = " ✅ merged" if pr.get("merged_at") else ""
        authors = _item_authors(pr)
        lines.append(
            f"- [#{num} {title}]({pr['html_url']}) — {authors}, {fmt_dt(pr['created_at'])} "
            f"(state: {state}{merged})"
        )
        lines += media_lines(extract_media(pr.get("body") or ""))
        lines += body_block(pr.get("body") or "", "PR description")
    return lines


def section_issues(issues: list[dict]) -> list[str]:
    lines = [f"## Issues opened ({len(issues)})", ""]
    if not issues:
        lines.append("No issues opened in this period.")
        return lines
    for i in issues:
        num, title = i["number"], md_escape(first_line(i.get("title", "")))
        labels = ", ".join(l["name"] for l in i.get("labels", []) if isinstance(l, dict))
        label_txt = f" — labels: {labels}" if labels else ""
        authors = _item_authors(i)
        lines.append(
            f"- [#{num} {title}]({i['html_url']}) — {authors}, {fmt_dt(i['created_at'])} "
            f"(state: {i.get('state', '?')}){label_txt}"
        )
        lines += media_lines(extract_media(i.get("body") or ""))
    return lines


def build_report(owner: str, repo: str, start: date, end: date,
                 commits: list[dict], prs: list[dict], issues: list[dict]) -> str:
    base = f"https://github.com/{owner}/{repo}"
    lines = [
        f"# Weekly Report — [{owner}/{repo}]({base})",
        "",
        f"**Period:** {start.isoformat()} – {end.isoformat()}",
        f"**Generated at:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
    ]
    lines += section_commits(commits, base) + [""]
    lines += section_pull_requests(prs) + [""]
    lines += section_issues(issues)
    return "\n".join(lines) + "\n"


def week_windows(start: date, end: date):
    """7-day windows from start to end (the last one may be shorter)."""
    cur = start
    while cur <= end:
        w_end = min(cur + timedelta(days=6), end)
        yield cur, w_end
        cur = w_end + timedelta(days=1)


def interactive() -> tuple[str, date, date, bool]:
    url = input("GitHub repository URL (e.g. https://github.com/owner/repo.git): ").strip()
    s_default, e_default = default_week()
    s_in = input(f"Start date [{s_default.isoformat()}]: ").strip()
    e_in = input(f"End date [{e_default.isoformat()}] ('today'/'*' for until today): ").strip()
    start = parse_date(s_in) if s_in else s_default
    if not e_in:
        end = e_default
    elif e_in.lower() in ("today", "*", "oggi"):
        end = date.today()
    else:
        end = parse_date(e_in)
    weekly = input("Generate all weekly reports up to the end date? (y/n) [n]: ").strip().lower() in ("y", "s", "yes")
    return url, start, end, weekly


def generate_one(client: GitHubClient, owner: str, repo: str,
                 start: date, end: date, output: str) -> tuple[int, int, int]:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end + timedelta(days=1), time.min, tzinfo=timezone.utc) - timedelta(seconds=1)

    commits = client.fetch_commits(owner, repo, start_dt, end_dt)
    prs = client.fetch_pull_requests(owner, repo, start_dt, end_dt)
    issues = client.fetch_issues(owner, repo, start_dt, end_dt)

    report = build_report(owner, repo, start, end, commits, prs, issues)
    with open(output, "w", encoding="utf-8") as f:
        f.write(report)

    print(f"Report generated: {output}")
    print(f"  commits: {len(commits)} | PRs: {len(prs)} | issues: {len(issues)}")
    return len(commits), len(prs), len(issues)


def main() -> int:
    parser = argparse.ArgumentParser(description="GitHub report (commits, PRs, issues) in Markdown.")
    parser.add_argument("repo", nargs="?", help="GitHub repository URL")
    parser.add_argument("--start", type=parse_date, help="Start date YYYY-MM-DD")
    parser.add_argument("--end", type=parse_date,
                        help="End date YYYY-MM-DD (with --weekly: up to this date, default today)")
    parser.add_argument("--weekly", "-w", action="store_true",
                        help="Generate one report every 7 days from --start until --end/today")
    parser.add_argument("-o", "--output", help="Output .md file (single report only)")
    parser.add_argument("--interactive", "-i", action="store_true", help="Interactive mode")
    args = parser.parse_args()

    try:
        if args.interactive or not args.repo:
            repo_url, start, end, weekly = interactive()
        else:
            repo_url = args.repo
            weekly = args.weekly
            if weekly:
                if not args.start:
                    parser.error("--weekly requires --start YYYY-MM-DD")
                start = args.start
                end = args.end or date.today()
            elif args.start and args.end:
                start, end = args.start, args.end
            elif args.start or args.end:
                parser.error("--start and --end must be specified together")
            else:
                start, end = default_week()

        if args.weekly and args.output:
            parser.error("-o/--output is not compatible with --weekly")

        owner, repo = parse_repo_url(repo_url)
        client = GitHubClient()

        if weekly:
            if end > date.today():
                end = date.today()
            windows = list(week_windows(start, end))
            print(f"Generating {len(windows)} weekly reports ({start} → {end})")
            for w_start, w_end in windows:
                out = f"report_{w_start.isoformat()}_{w_end.isoformat()}.md"
                generate_one(client, owner, repo, w_start, w_end, out)
            return 0

        if args.output is None:
            args.output = f"report_{end.isoformat()}.md"
        generate_one(client, owner, repo, start, end, args.output)
        return 0
    except (GitHubError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
