#!/usr/bin/env python3
"""Fetch the GitHub data behind the year-in-review dashboard.

Requires the GitHub CLI (`gh`) and an authenticated session. The `repo` scope
lets the commit search include private repositories.

Examples:
  python3 fetch_data.py --from 2025-11-26 --to 2026-11-26 --tz Europe/Copenhagen
  python3 fetch_data.py --user octocat --from 2025-01-01 --to 2025-12-31
"""
import argparse
import datetime
import json
import subprocess
import sys
import time
from pathlib import Path

ISO = "%Y-%m-%d"


def run_gh(args, retries=4, wait=60):
    for attempt in range(retries):
        proc = subprocess.run(["gh"] + args, capture_output=True, text=True)
        if proc.returncode == 0:
            return proc.stdout
        msg = (proc.stderr or proc.stdout).strip()
        low = msg.lower()
        if attempt + 1 < retries and ("rate limit" in low or "http 5" in low or "timeout" in low):
            print(f"  retrying in {wait}s: {msg[:180]}", file=sys.stderr, flush=True)
            time.sleep(wait)
            continue
        raise RuntimeError(msg)
    raise RuntimeError("gh failed after retries")


def gh_json(args, **kwargs):
    return json.loads(run_gh(args, **kwargs))


def graphql(query, variables):
    cmd = ["api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        if value is not None:
            cmd += ["-f", f"{key}={value}"]
    payload = gh_json(cmd)
    if payload.get("errors"):
        raise RuntimeError(json.dumps(payload["errors"])[:500])
    return payload


CONTRIBUTIONS_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount weekday } }
      }
      commitContributionsByRepository(maxRepositories: 100) {
        repository { nameWithOwner isPrivate }
        contributions { totalCount }
      }
      pullRequestContributionsByRepository(maxRepositories: 100) {
        repository { nameWithOwner isPrivate }
        contributions { totalCount }
      }
    }
  }
}
"""

PR_QUERY = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 100, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number title url createdAt mergedAt closedAt state isDraft
        additions deletions changedFiles
        repository { nameWithOwner }
        comments { totalCount }
      }
    }
  }
}
"""


def month_ranges(start, end):
    cursor = start.replace(day=1)
    while cursor <= end:
        nxt = datetime.date(cursor.year + 1, 1, 1) if cursor.month == 12 else datetime.date(cursor.year, cursor.month + 1, 1)
        first = max(cursor, start)
        last = min(nxt - datetime.timedelta(days=1), end)
        if first <= last:
            yield first, last
        cursor = nxt


def fetch_contributions(user, date_from, date_to, data_dir):
    print("→ contribution graph", file=sys.stderr)
    payload = graphql(CONTRIBUTIONS_QUERY, {
        "login": user,
        "from": f"{date_from.isoformat()}T00:00:00Z",
        "to": f"{date_to.isoformat()}T23:59:59Z",
    })
    (data_dir / "contributions.json").write_text(json.dumps(payload, indent=2))
    collection = payload["data"]["user"]["contributionsCollection"]
    print(
        f"  {collection['contributionCalendar']['totalContributions']:,} contributions · "
        f"{collection['totalCommitContributions']:,} counted commits",
        file=sys.stderr,
    )


def fetch_prs(user, date_from, date_to, data_dir):
    print("→ pull requests", file=sys.stderr)
    query = f"author:{user} type:pr created:{date_from.isoformat()}..{date_to.isoformat()}"
    nodes, cursor = [], None
    while True:
        payload = graphql(PR_QUERY, {"q": query, "after": cursor})
        search = payload["data"]["search"]
        nodes.extend(search["nodes"])
        print(f"  {len(nodes):,} / {search['issueCount']:,}", file=sys.stderr, flush=True)
        if not search["pageInfo"]["hasNextPage"]:
            break
        cursor = search["pageInfo"]["endCursor"]
        if len(nodes) >= 1000:
            print("  warning: GitHub search caps at 1,000 results", file=sys.stderr)
            break
        time.sleep(1)
    (data_dir / "prs-all.json").write_text(json.dumps(nodes, indent=2))


def fetch_commits(user, date_from, date_to, data_dir, sleep_s):
    print("→ commits (all branches, private repos included)", file=sys.stderr)
    tmp = data_dir / "commits-all.tsv.tmp"
    out = tmp.open("w")
    seen = set()
    written = 0
    try:
        for first, last in month_ranges(date_from, date_to):
            q = f"author:{user} author-date:{first.isoformat()}..{last.isoformat()}"
            page = 1
            total = None
            while True:
                payload = gh_json([
                    "api", "-X", "GET", "search/commits",
                    "-f", f"q={q}", "-f", "per_page=100", "-f", f"page={page}",
                ])
                items = payload.get("items", [])
                total = payload.get("total_count", 0)
                for item in items:
                    sha = item["sha"]
                    if sha in seen:
                        continue
                    seen.add(sha)
                    repo = item["repository"]
                    out.write(
                        f"{sha}\t{repo['full_name']}\t{str(repo.get('private', False)).lower()}\t"
                        f"{item['commit']['author']['date']}\n"
                    )
                    written += 1
                out.flush()
                print(
                    f"  {first.isoformat()} p{page}: {len(items)} / {total} (unique {written:,})",
                    file=sys.stderr, flush=True,
                )
                if len(items) < 100 or page * 100 >= total:
                    break
                page += 1
                time.sleep(sleep_s)
            time.sleep(min(sleep_s, 2))
    finally:
        out.close()
    tmp.replace(data_dir / "commits-all.tsv")
    print(f"  {written:,} unique commits", file=sys.stderr)
    return written


def main():
    today = datetime.date.today()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", help="GitHub login (default: the authenticated gh user)")
    parser.add_argument("--from", dest="date_from", default=(today - datetime.timedelta(days=365)).isoformat(),
                        help="start date YYYY-MM-DD (default: one year ago)")
    parser.add_argument("--to", dest="date_to", default=today.isoformat(),
                        help="end date YYYY-MM-DD (default: today)")
    parser.add_argument("--tz", default="UTC", help="IANA timezone for PR timing (default: UTC)")
    parser.add_argument("--data-dir", default="data", help="directory for the fetched files")
    parser.add_argument("--sleep", type=float, default=3.0, help="seconds between commit-search pages")
    args = parser.parse_args()

    date_from = datetime.date.fromisoformat(args.date_from)
    date_to = datetime.date.fromisoformat(args.date_to)
    if date_from > date_to:
        parser.error("--from must be before --to")

    user = args.user or run_gh(["api", "user", "--jq", ".login"]).strip()
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    print(f"Fetching {user} · {date_from} → {date_to} · {args.tz}", file=sys.stderr)

    fetch_contributions(user, date_from, date_to, data_dir)
    fetch_prs(user, date_from, date_to, data_dir)
    fetch_commits(user, date_from, date_to, data_dir, args.sleep)

    meta = {
        "user": user,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "tz": args.tz,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    (data_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"Done. Run: python3 build_dashboard.py --data-dir {data_dir}", file=sys.stderr)


if __name__ == "__main__":
    main()
