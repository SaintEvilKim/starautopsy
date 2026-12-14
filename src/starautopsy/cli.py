"""Command line entry: starautopsy owner/repo"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import requests

from . import __version__
from .github import NO_TOKEN_NOTE, GitHub, UserCache, collect_profiles, get_token
from .report import Result, render_text, write_outputs
from .signals import compute
from .sources import DEFAULT_MAX_HOURS, SourceError, fetch_clickhouse, fetch_gharchive

DEFAULT_SAMPLE = 200
MAX_SAMPLE = 1000


def parse_repo(text: str) -> str:
    s = text.strip().rstrip("/")
    s = s[:-4] if s.endswith(".git") else s
    m = re.fullmatch(r"(?:https?://(?:www\.)?github\.com/)?([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)", s)
    if not m:
        raise argparse.ArgumentTypeError("expected owner/repo or https://github.com/owner/repo")
    return f"{m[1]}/{m[2]}"


def _sample_size(text: str) -> int:
    n = int(text)
    if not 0 <= n <= MAX_SAMPLE:
        raise argparse.ArgumentTypeError(f"sample must be between 0 and {MAX_SAMPLE}")
    return n


def main(argv=None, session=None) -> int:
    p = argparse.ArgumentParser(prog="starautopsy", description="Signals about a GitHub repository's stars (not verdicts).")
    p.add_argument("repo", type=parse_repo, help="owner/repo or https://github.com/owner/repo")
    p.add_argument("--source", choices=["clickhouse", "gharchive"], default="clickhouse")
    p.add_argument("--since", help="gharchive only: YYYY-MM-DD or YYYY-MM-DDTHH (UTC)")
    p.add_argument("--until", help="gharchive only: YYYY-MM-DD or YYYY-MM-DDTHH (UTC), inclusive")
    p.add_argument("--max-hours", type=int, default=DEFAULT_MAX_HOURS, help="gharchive only: cap on hourly files")
    p.add_argument("--sample", type=_sample_size, default=DEFAULT_SAMPLE, help="accounts to look up (default 200)")
    p.add_argument("--out", default="starautopsy-report", help="output folder")
    p.add_argument("--cache-dir", default=str(Path.home() / ".cache" / "starautopsy"))
    p.add_argument("--version", action="version", version=f"starautopsy {__version__}")
    a = p.parse_args(argv)
    if a.source == "gharchive" and not (a.since and a.until):
        p.error("--source gharchive needs --since and --until")

    if session is None:
        session = requests.Session()
        session.headers["User-Agent"] = f"starautopsy/{__version__}"
    token = get_token()
    gh = GitHub(token, session)
    notes = [] if token else [NO_TOKEN_NOTE]
    cache_dir = Path(a.cache_dir)
    try:
        repo = gh.repo(a.repo)
        name = repo.get("full_name") or a.repo
        if a.source == "clickhouse":
            stars = fetch_clickhouse(name, a.sample, session)
        else:
            stars = fetch_gharchive(name, a.since, a.until, cache_dir, session, a.max_hours, a.sample)
        profiles, more, _ = collect_profiles(stars.sample, gh, UserCache(cache_dir))
    except SourceError as e:
        print(f"starautopsy: {e}", file=sys.stderr)
        return 2
    sample_drawn = len(stars.sample)
    del token
    stars.sample.clear()  # logins are not needed past this point
    result = Result(
        repo=name, source=stars.source, as_of=stars.as_of, archive_total=stars.total,
        current_stars=int(repo.get("stargazers_count") or 0), sample_drawn=sample_drawn,
        sample_used=len(profiles), period=stars.period, daily=stars.daily,
        signals=compute(stars.daily, profiles, repo, stars.archive_daily), notes=notes + stars.notes + more,
        repo_last=stars.repo_last,
    )
    paths = write_outputs(result, Path(a.out))
    print(render_text(result))
    print("\nWrote: " + ", ".join(str(x) for x in paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
