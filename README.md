# GIT Weekly Reports

Generate Markdown reports for any GitHub repository: commits, pull requests and issues within a date range, with direct links and embedded media references.

## What it does

For a given repository and date range, the tool produces a `.md` file containing:

- **Commits** — clickable short SHA, first line of the commit message, author (plus committer when different), date
- **Pull requests opened** — number, title, author + assignees, state (open/closed, merged)
- **Issues opened** — number, title, author + assignees, state, labels

Screenshot/video links found in commit messages and in PR/issue bodies are extracted and listed as sub-bullets next to the related entry (`![img](…)` for images, `[video](…)` for videos, `[media](…)` for GitHub `user-attachments`/`assets` links without a file extension).

## What it does NOT do

- It does **not** clone the repository — everything comes from the GitHub REST API.
- It does **not** summarize or rewrite content — it lists raw data (titles, messages, links).
- It does **not** scan PR/issue **comments** for media (would require one extra API call per item; may be added on request).
- It does **not** post anything to GitHub — the tool is read-only.
- It does **not** filter commits by branch — commits are taken from the default branch only.

## Requirements

- Python 3.10+
- `requests` (install via `pip install -r requirements.txt`)
- A GitHub token (recommended — see below)

## Installation

```bash
git clone <this-repo>
cd "GIT Weekly Reports"
pip install -r requirements.txt
cp .env.example .env   # then edit .env with your token
```

## Configuration

The GitHub token is resolved in this order (first match wins):

1. `GITHUB_TOKEN` constant at the top of `github_client.py` (hardcoded fallback)
2. `.env` file in the project root: `GITHUB_TOKEN=ghp_...` (`.env` is git-ignored; `.env.example` is committed as a template)
3. `GITHUB_TOKEN` environment variable

To create a token: https://github.com/settings/tokens — read-only access is enough (`repo` scope for private repositories, or a fine-grained token with read access to the target repo).

Without a token the GitHub API allows ~60 requests/hour (and ~10 search requests/minute), which is enough for occasional reports but will fail on long `--weekly` runs. **A token is strongly recommended.**

## Usage

### Single report

```bash
python main.py https://github.com/owner/repo.git --start 2025-09-28 --end 2025-10-04 -o report.md
```

If `--start`/`--end` are omitted, the previous calendar week (Mon–Sun) is used.

### Multiple weekly reports

Generates one `.md` file per 7-day window from `--start` until today (or `--end`):

```bash
python main.py https://github.com/owner/repo.git --start 2026-10-05 --weekly
python main.py https://github.com/owner/repo.git --start 2026-10-05 --end 2026-11-12 --weekly
```

Output files are named `report_AAAA-MM-GG_AAAA-MM-GG.md`. `-o/--output` is not compatible with `--weekly`.

### Interactive mode

```bash
python main.py --interactive
```

Prompts for the repo URL, start/end dates (accepts `today`/`*` for "until today"), and whether to generate all weekly reports.

### Accepted repo URL formats

- `https://github.com/owner/repo`
- `https://github.com/owner/repo.git`
- `git@github.com:owner/repo.git`

## Output format

```markdown
# Weekly Report — [owner/repo](https://github.com/owner/repo)

**Period:** 2026-11-13 – 2026-11-19
**Generated at:** 2026-12-05 15:58 UTC

## Commits (85)

- [abc1234](https://github.com/owner/repo/commit/…) Commit message — Author, 2026-11-14 10:00 UTC
  - ![img](https://github.com/user-attachments/assets/…)
  - [video](https://example.com/clip.mp4)

## Pull Requests opened (55)

- [#123 Title](https://github.com/owner/repo/pull/123) — author, assignee, 2026-11-14 10:00 UTC (state: closed ✅ merged)

## Issues opened (121)

- [#456 Title](https://github.com/owner/repo/issues/456) — author, 2026-11-14 10:00 UTC (state: open) — labels: bug
```

## Project layout

```
main.py            CLI entry point, report formatting, media extraction
github_client.py   GitHub REST API client (commits, PR/issue search, pagination)
requirements.txt   Python dependencies
.env.example       Token template (copy to .env)
```

## Notes & limits

- **Rate limits**: each report costs ~3 API calls plus search pagination. With a token (5,000 req/h) you can generate months of weekly reports in one run; without one, long `--weekly` runs may hit the limit — the tool aborts with a clear error.
- **Dates are UTC**: commit filtering uses the exact committer timestamp; PRs/issues use the Search API `created:start..end` filter (day granularity, UTC).
- **Private repos**: require a token with `repo` scope.
- Windows, Linux and macOS are all supported (pure Python, no shell-specific code).
