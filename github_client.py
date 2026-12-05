"""GitHub REST API client: fetches commits, PRs and issues within a date range."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

API = "https://api.github.com"
PER_PAGE = 100

# Paste your GitHub token here (https://github.com/settings/tokens)
# Or use the GITHUB_TOKEN environment variable or a .env file
GITHUB_TOKEN = ""


def _load_dotenv() -> str | None:
    """Reads GITHUB_TOKEN from a .env file in the project folder."""
    env_file = Path(__file__).parent / ".env"
    if not env_file.exists():
        return None
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("GITHUB_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


class GitHubError(Exception):
    pass


def parse_repo_url(url: str) -> tuple[str, str]:
    """Extracts (owner, repo) from a GitHub URL (https or ssh git@), with or without .git."""
    url = url.strip().removesuffix(".git").rstrip("/")
    # SSH form: git@github.com:owner/repo
    if ":" in url.split("/", 1)[0] and "@" in url.split("/", 1)[0]:
        url = url.replace(":", "/", 1)
    parts = url.split("/")
    if len(parts) < 2:
        raise ValueError(f"Invalid repository URL: {url}")
    owner, repo = parts[-2], parts[-1]
    if not owner or not repo:
        raise ValueError(f"Invalid repository URL: {url}")
    return owner, repo


class GitHubClient:
    def __init__(self, token: str | None = None):
        self.token = token or GITHUB_TOKEN or _load_dotenv() or os.environ.get("GITHUB_TOKEN")
        self.session = requests.Session()
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "github-weekly-report",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        self.session.headers.update(headers)

    def _get(self, path: str, params: dict | None = None) -> Any:
        resp = self.session.get(f"{API}{path}", params=params, timeout=30)
        if resp.status_code == 403 and "rate limit" in resp.text.lower():
            raise GitHubError("GitHub rate limit exceeded. Set GITHUB_TOKEN to increase the limit.")
        if resp.status_code == 404:
            raise GitHubError("Repository not found (or private without a token).")
        if not resp.ok:
            raise GitHubError(f"GitHub API error ({resp.status_code}): {resp.text[:300]}")
        return resp.json()

    def _paginate(self, path: str, params: dict) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            data = self._get(path, {**params, "per_page": PER_PAGE, "page": page})
            items.extend(data)
            if len(data) < PER_PAGE:
                break
            page += 1
        return items

    @staticmethod
    def _in_range(iso_date: str, start: datetime, end: datetime) -> bool:
        try:
            dt = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
        except ValueError:
            return False
        return start <= dt <= end

    def fetch_commits(self, owner: str, repo: str, start: datetime, end: datetime) -> list[dict]:
        """Commits whose committer date falls within [start, end] (UTC)."""
        raw = self._paginate(
            f"/repos/{owner}/{repo}/commits",
            {
                "since": (start - timedelta(days=1)).isoformat(),
                "until": (end + timedelta(days=1)).isoformat(),
            },
        )
        commits = []
        for c in raw:
            date = (c.get("commit") or {}).get("committer", {}).get("date", "")
            if self._in_range(date, start, end):
                commits.append(c)
        commits.sort(key=lambda c: c["commit"]["committer"]["date"])
        return commits

    def _search(self, query: str) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            data = self._get(
                "/search/issues",
                {"q": query, "per_page": PER_PAGE, "page": page},
            )
            items.extend(data.get("items", []))
            if len(items) >= data.get("total_count", 0) or not data.get("items"):
                break
            page += 1
        return items

    def fetch_pull_requests(self, owner: str, repo: str, start: datetime, end: datetime) -> list[dict]:
        """PRs opened (created) within the range."""
        q = (
            f"repo:{owner}/{repo} is:pr "
            f"created:{start.date().isoformat()}..{end.date().isoformat()}"
        )
        items = self._search(q)
        items.sort(key=lambda i: i["created_at"])
        return items

    def fetch_issues(self, owner: str, repo: str, start: datetime, end: datetime) -> list[dict]:
        """Issues opened (created) within the range."""
        q = (
            f"repo:{owner}/{repo} is:issue "
            f"created:{start.date().isoformat()}..{end.date().isoformat()}"
        )
        items = self._search(q)
        items.sort(key=lambda i: i["created_at"])
        return items
