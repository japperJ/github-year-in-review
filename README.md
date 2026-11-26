# GitHub Year in Review

A self-contained year-in-review dashboard for your GitHub activity: commits, pull requests, merge cadence, contribution heatmap, and where the work landed — including private repos.

![Demo dashboard](docs/demo.png)

## What it shows

- Monthly commits and PRs, on one dual-axis chart
- GitHub-style contribution calendar
- PR outcomes (merged / closed / open), median time to merge, median PR size
- When you open PRs, by weekday and local hour
- Top repos by PRs and by commits (public + private)
- Headline stats: contributions, authored commits, private/public split, repos touched, longest streak

The output is a single HTML file with inline SVG and no JavaScript, external assets, or tracking.

## Requirements

- Python 3.9+
- [GitHub CLI](https://cli.github.com/) authenticated with `gh auth login`
- `repo` scope if you want private repositories included (the default `gh auth login` scopes include it)

## Usage

```bash
python3 fetch_data.py --from 2025-11-26 --to 2026-11-26 --tz Europe/Copenhagen
python3 build_dashboard.py --data-dir data --out out/github-year.html
open out/github-year.html
```

`fetch_data.py` defaults to the last 365 days and your authenticated `gh` user. It writes:

- `data/contributions.json` — GitHub's contribution graph
- `data/prs-all.json` — PRs authored in the window
- `data/commits-all.tsv` — unique commits, with repo and public/private flag
- `data/meta.json` — user, date range, timezone

`build_dashboard.py` reads those files and writes one HTML file. The HTML uses theme CSS variables with dark fallbacks, so it works both in a theme-aware host and as a standalone page in a browser.

## Notes on the numbers

- **Authored commits** come from authenticated commit search, so they include every branch and private repo. Results are deduplicated by commit SHA.
- **GitHub's contribution graph** only reports public default-branch commits in its commit total, while private contributions are included in the calendar total without per-repo detail. That is why the two commit numbers differ.
- **Per-repo commit bars** come from the authenticated search, not the contribution graph, so private repos are included.
- **PR time to merge** is creation → merge. "Local time" uses `--tz`.
- The monthly chart shows the 12 calendar months ending at `--to`. Totals cover the full `--from` → `--to` window.

## Options

```text
fetch_data.py:
  --user LOGIN        default: authenticated gh user
  --from YYYY-MM-DD   default: one year ago
  --to YYYY-MM-DD     default: today
  --tz ZONE           IANA timezone for PR timing (default: UTC)
  --data-dir DIR      default: data
  --sleep SECONDS     pause between commit-search pages (default: 3)

build_dashboard.py:
  --data-dir DIR      default: data
  --out FILE          default: out/github-year.html
  --user LOGIN        override meta.json
  --from / --to       override meta.json
  --tz ZONE           override meta.json
  --title TEXT        default: "The shape of a year."
```

The commit search is rate-limited by GitHub. `fetch_data.py` paces requests and retries secondary-limit responses; a full year usually takes a couple of minutes.

## How it works

`fetch_data.py` uses the GitHub GraphQL API for the contribution graph and authored PRs, then walks the commit search month by month (the search API caps pagination at 1,000 results per query, so a year is split into monthly windows). `build_dashboard.py` aggregates the files and emits the SVG charts and HTML.

## License

MIT
