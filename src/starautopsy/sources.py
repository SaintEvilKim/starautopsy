"""Star-event sources.

clickhouse (default): public GH Archive mirror at play.clickhouse.com, table github_events.
gharchive (fallback, explicit only): raw hourly files from data.gharchive.org.

Stargazer logins live only in memory here. They are never written to disk by this module
(the gharchive cache holds the public raw files exactly as downloaded, nothing derived).
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import requests

CLICKHOUSE_URL = "https://play.clickhouse.com/"
CLICKHOUSE_TIMEOUT = 75  # server max_execution_time is 60 s
GHARCHIVE_URL = "https://data.gharchive.org/{day}-{hour}.json.gz"
DEFAULT_MAX_HOURS = 48

SOURCE_LABELS = {
    "clickhouse": "ClickHouse public GH Archive mirror (play.clickhouse.com, github_events WatchEvent)",
    "gharchive": "GH Archive raw hourly files (data.gharchive.org, WatchEvent)",
}

FALLBACK_HINT = (
    "No report was produced. Try again later, or read raw GH Archive files instead:\n"
    "  starautopsy {repo} --source gharchive --since YYYY-MM-DD --until YYYY-MM-DD"
)


class SourceError(RuntimeError):
    """A data source failed. The message is safe to show (no tokens, no stargazer logins)."""


@dataclass
class StarData:
    source: str
    as_of: str | None  # newest event time covered by the archive, UTC
    total: int  # accounts with at least one WatchEvent for the repo in the covered range
    daily: dict[str, int]  # 'YYYY-MM-DD' -> first-star count (all accounts, not sampled)
    sample: list[tuple[str, dt.datetime]] = field(repr=False, default_factory=list)
    period: str = ""
    notes: list[str] = field(default_factory=list)
    repo_last: str | None = None  # newest star event for this repository in the archive, UTC
    archive_daily: dict[str, int] | None = None  # 'YYYY-MM-DD' -> star events across the whole archive


def _utc(text: str) -> dt.datetime:
    text = text.strip().replace("T", " ").rstrip("Z")
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)


# ---------------------------------------------------------------- ClickHouse

_FIRST_STARS = (
    "SELECT actor_login, min(created_at) AS t FROM github_events "
    "WHERE event_type = 'WatchEvent' AND repo_name = {repo:String} GROUP BY actor_login"
)
Q_AS_OF = (
    "SELECT toString(max(created_at)) FROM github_events "
    "WHERE event_type = 'WatchEvent' AND created_at > now() - INTERVAL 120 DAY"
)
Q_DAILY = f"SELECT toString(toDate(t)) AS d, count() FROM ({_FIRST_STARS}) GROUP BY d ORDER BY d"
Q_REPO_LAST = (
    "SELECT toString(max(created_at)) FROM github_events "
    "WHERE event_type = 'WatchEvent' AND repo_name = {repo:String}"
)
# All star events in the archive per day: how much the archive collected that day.
Q_ARCHIVE_DAILY = (
    "SELECT toString(toDate(created_at)) AS d, count() FROM github_events "
    "WHERE event_type = 'WatchEvent' AND created_at >= {start:Date} AND created_at < {end:Date} + 1 "
    "GROUP BY d ORDER BY d"
)
ARCHIVE_DAILY_MISSING = "Archive-wide daily volume was unavailable, so the burst check used raw daily counts."
# Stratified by month, proportional allocation, deterministic order by hash.
Q_SAMPLE = (
    "SELECT actor_login, toString(t) FROM ("
    "SELECT actor_login, t,"
    " row_number() OVER (PARTITION BY toStartOfMonth(t) ORDER BY cityHash64(actor_login)) AS rn,"
    " count() OVER (PARTITION BY toStartOfMonth(t)) AS mc"
    f" FROM ({_FIRST_STARS})) WHERE rn <= round({{n:UInt32}} * mc / {{total:UInt64}})"
)


def _clickhouse(session, target: str, sql: str, **params) -> list[list[str]]:
    query = {"user": "play", "default_format": "TSV"}
    query.update({f"param_{k}": str(v) for k, v in params.items()})
    try:
        r = session.post(CLICKHOUSE_URL, params=query, data=sql.encode(), timeout=CLICKHOUSE_TIMEOUT)
    except requests.Timeout:
        raise SourceError(
            f"ClickHouse public archive timed out after {CLICKHOUSE_TIMEOUT} s.\n" + FALLBACK_HINT.format(repo=target)
        ) from None
    except requests.RequestException as e:
        raise SourceError(
            f"ClickHouse public archive could not be reached ({type(e).__name__}).\n" + FALLBACK_HINT.format(repo=target)
        ) from None
    body = r.text or ""
    if r.status_code != 200 or r.headers.get("X-ClickHouse-Exception-Code") or "DB::Exception" in body[-2000:]:
        first = next((ln for ln in body.splitlines() if ln.strip()), "empty response")
        first = re.sub(r"\s+", " ", first)[:200]
        raise SourceError(
            f"ClickHouse public archive returned an error (HTTP {r.status_code}): {first}\n"
            + FALLBACK_HINT.format(repo=target)
        )
    return [ln.split("\t") for ln in body.splitlines() if ln]


def _one_time(rows) -> str | None:
    """A single toString(max(...)) cell; ClickHouse answers 1970-01-01 for an empty set."""
    return rows[0][0] if rows and rows[0][0] and not rows[0][0].startswith("1970") else None


def fetch_clickhouse(repo: str, sample_size: int, session) -> StarData:
    as_of = _one_time(_clickhouse(session, repo, Q_AS_OF))
    daily = {d: int(c) for d, c in _clickhouse(session, repo, Q_DAILY, repo=repo)}
    total = sum(daily.values())
    repo_last = _one_time(_clickhouse(session, repo, Q_REPO_LAST, repo=repo)) if total else None
    sample: list[tuple[str, dt.datetime]] = []
    if total and sample_size > 0:
        for login, t in _clickhouse(session, repo, Q_SAMPLE, repo=repo, n=sample_size, total=total):
            sample.append((login, _utc(t)))
    period = f"{min(daily)} to {max(daily)}" if daily else ""
    notes, archive_daily = [], None
    if daily:
        try:
            rows = _clickhouse(session, repo, Q_ARCHIVE_DAILY, start=min(daily), end=max(daily))
            archive_daily = {d: int(c) for d, c in rows}
        except SourceError:
            notes.append(ARCHIVE_DAILY_MISSING)
    return StarData("clickhouse", as_of, total, daily, sample, period, notes, repo_last, archive_daily)


# ---------------------------------------------------------------- GH Archive raw files


def _parse_point(text: str, end: bool) -> dt.datetime:
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:T(\d{1,2}))?", text.strip())
    if not m:
        raise SourceError(f"Bad date '{text}': use YYYY-MM-DD or YYYY-MM-DDTHH (UTC).")
    day = dt.datetime.strptime(m[1], "%Y-%m-%d")
    if m[2] is not None:
        return day.replace(hour=int(m[2]))
    return day.replace(hour=23) if end else day


def gharchive_hours(since: str, until: str, max_hours: int) -> list[dt.datetime]:
    start, stop = _parse_point(since, False), _parse_point(until, True)
    if stop < start:
        raise SourceError("--until is before --since.")
    count = int((stop - start).total_seconds() // 3600) + 1
    if count > max_hours:
        raise SourceError(
            f"That range needs {count} hourly files, each a separate download. The limit is {max_hours}; "
            "narrow the range or raise --max-hours on purpose."
        )
    return [start + dt.timedelta(hours=i) for i in range(count)]


def _download(session, url: str, path: Path) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    try:
        with session.get(url, stream=True, timeout=120) as r:
            if r.status_code == 404:
                return False
            if r.status_code != 200:
                raise SourceError(f"GH Archive download failed (HTTP {r.status_code}) for {url}")
            with open(part, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
    except requests.RequestException as e:
        part.unlink(missing_ok=True)
        raise SourceError(f"GH Archive download failed ({type(e).__name__}) for {url}") from None
    part.replace(path)
    return True


def _hash_order(login: str) -> str:
    return hashlib.sha256(login.encode()).hexdigest()


def stratified_sample(first: dict[str, dt.datetime], n: int) -> list[tuple[str, dt.datetime]]:
    """Proportional allocation per day, deterministic order inside each day."""
    total = len(first)
    if not total or n <= 0:
        return []
    by_day: dict[dt.date, list[str]] = {}
    for login, t in first.items():
        by_day.setdefault(t.date(), []).append(login)
    out = []
    for day in sorted(by_day):
        logins = sorted(by_day[day], key=_hash_order)
        k = round(n * len(logins) / total)
        out.extend((login, first[login]) for login in logins[:k])
    return out


def fetch_gharchive(repo, since, until, cache_dir: Path, session, max_hours=DEFAULT_MAX_HOURS, sample_size=200) -> StarData:
    hours = gharchive_hours(since, until, max_hours)
    raw_dir = Path(cache_dir) / "gharchive"
    first: dict[str, dt.datetime] = {}
    missing = 0
    newest = repo_last = None
    archive_daily: Counter = Counter()
    target = repo.lower()
    for h in hours:
        name = f"{h:%Y-%m-%d}-{h.hour}.json.gz"
        path = raw_dir / name
        if not path.exists() and not _download(session, GHARCHIVE_URL.format(day=f"{h:%Y-%m-%d}", hour=h.hour), path):
            missing += 1
            continue
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    if '"WatchEvent"' not in line:
                        continue
                    ev = json.loads(line)
                    if ev.get("type") != "WatchEvent":
                        continue
                    t = _utc(ev["created_at"])
                    newest = t if newest is None or t > newest else newest
                    archive_daily[f"{t:%Y-%m-%d}"] += 1
                    if (ev.get("repo") or {}).get("name", "").lower() != target:
                        continue
                    repo_last = t if repo_last is None or t > repo_last else repo_last
                    login = (ev.get("actor") or {}).get("login")
                    if login and (login not in first or t < first[login]):
                        first[login] = t
        except (OSError, EOFError, ValueError, KeyError) as e:
            raise SourceError(f"Could not read GH Archive file {name} ({type(e).__name__}).") from None
    daily = Counter(f"{t:%Y-%m-%d}" for t in first.values())
    notes = []
    if missing:
        notes.append(f"{missing} of {len(hours)} hourly files were not available from GH Archive.")
    period = f"{hours[0]:%Y-%m-%d %H}:00 to {hours[-1]:%Y-%m-%d %H}:59 UTC"
    as_of = f"{newest:%Y-%m-%d %H:%M:%S}" if newest else None
    last = f"{repo_last:%Y-%m-%d %H:%M:%S}" if repo_last else None
    return StarData("gharchive", as_of, len(first), dict(sorted(daily.items())),
                    stratified_sample(first, sample_size), period, notes, last,
                    dict(sorted(archive_daily.items())) or None)
