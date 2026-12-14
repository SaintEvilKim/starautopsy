"""The five signals. Each one is a measurement with a threshold, never a verdict."""
from __future__ import annotations

import datetime as dt
import math
from collections import Counter
from dataclasses import dataclass
from statistics import median

# Thresholds (stage 1 defaults; reasons are in the project notes).
BURST_MIN_DAY = 20  # a day needs at least this many stars to count as a burst
BURST_FACTOR = 8  # ... and this many times the median of the previous 28 days
BURST_SHARE = 0.30  # flagged when burst days hold this share of all stars
YOUNG_DAYS = 30
YOUNG_SHARE = 0.20
EMPTY_SHARE = 0.25
CLUSTER_MIN = 3  # accounts created on the same date
CLUSTER_SHARE = 0.10
MIN_ACCOUNTS = 10  # account signals need at least this many sampled accounts
ENGAGE_MIN_STARS = 50
ENGAGE_RATIO = 0.02


@dataclass
class Signal:
    key: str
    title: str
    flagged: bool | None  # None = not computed
    value: str
    detail: str = ""


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def _share_text(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k / n:.0%} of {n} sampled accounts (95% range {lo:.0%} to {hi:.0%})"


def _parse(ts) -> dt.datetime:
    if isinstance(ts, dt.datetime):
        return ts
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def burst(daily: dict[str, int], archive_daily: dict[str, int] | None = None) -> Signal:
    """Burst days compared with the previous 28 days.

    With archive_daily (all star events in the archive per day), the baseline is this
    repository's share of the archive, scaled to that day's archive volume. A day on which
    the archive simply collected more (or fewer) events overall then moves the baseline too.
    """
    title = "Sudden star bursts"
    total = sum(daily.values())
    if total < BURST_MIN_DAY:
        return Signal("burst", title, None, "not computed", f"only {total} star events in range")
    first = dt.date.fromisoformat(min(daily))
    days = (dt.date.fromisoformat(max(daily)) - first).days + 1
    dates = [(first + dt.timedelta(days=i)).isoformat() for i in range(days)]
    counts = [daily.get(d, 0) for d in dates]
    arch = [archive_daily.get(d, 0) for d in dates] if archive_daily else None
    spikes = []
    for i, c in enumerate(counts):
        if arch:
            shares = [counts[j] / arch[j] for j in range(max(0, i - 28), i) if arch[j]]
            base = median(shares) * arch[i] if shares else 0
        else:
            base = median(counts[max(0, i - 28):i]) if i else 0
        if c >= BURST_MIN_DAY and c >= BURST_FACTOR * max(1, base):
            spikes.append(i)
    share = sum(counts[i] for i in spikes) / total
    value = f"{len(spikes)} burst days holding {share:.0%} of {total} stars"
    detail = ", ".join(dates[i] for i in spikes[:5])
    if len(spikes) > 5:
        detail += ", ..."
    scale = "scaled to archive-wide daily volume" if arch else "raw daily counts, archive volume unavailable"
    detail = f"{scale}; {detail}" if detail else scale
    return Signal("burst", title, share >= BURST_SHARE, value, detail)


def _too_few(key, title, n) -> Signal:
    return Signal(key, title, None, "not computed", f"needs at least {MIN_ACCOUNTS} sampled accounts, got {n}")


def account_age(profiles: list[dict]) -> Signal:
    title = f"Accounts younger than {YOUNG_DAYS} days when they starred"
    n = len(profiles)
    if n < MIN_ACCOUNTS:
        return _too_few("age", title, n)
    ages = [(_parse(p["starred_at"]) - _parse(p["created_at"])).days for p in profiles]
    k = sum(a < YOUNG_DAYS for a in ages)
    return Signal("age", title, k / n >= YOUNG_SHARE, _share_text(k, n), f"median age {median(ages):.0f} days")


def empty_accounts(profiles: list[dict]) -> Signal:
    title = "Accounts with no followers, no repositories and an empty profile"
    n = len(profiles)
    if n < MIN_ACCOUNTS:
        return _too_few("empty", title, n)
    k = sum(p["followers"] == 0 and p["public_repos"] == 0 and p["empty_profile"] for p in profiles)
    return Signal("empty", title, k / n >= EMPTY_SHARE, _share_text(k, n))


def creation_clusters(profiles: list[dict]) -> Signal:
    title = f"Accounts created on the same day ({CLUSTER_MIN} or more)"
    n = len(profiles)
    if n < MIN_ACCOUNTS:
        return _too_few("cluster", title, n)
    days = Counter(_parse(p["created_at"]).date() for p in profiles)
    big = {d: c for d, c in days.items() if c >= CLUSTER_MIN}
    k = sum(big.values())
    return Signal("cluster", title, k / n >= CLUSTER_SHARE, _share_text(k, n), f"{len(big)} such days")


def engagement(repo: dict) -> Signal:
    title = "Forks and issues compared with stars"
    stars = int(repo.get("stargazers_count") or 0)
    forks = int(repo.get("forks_count") or 0)
    issues = int(repo.get("open_issues_count") or 0)
    watchers = int(repo.get("subscribers_count") or 0)
    detail = f"{forks} forks, {issues} open issues and pull requests, {watchers} watchers"
    if stars < ENGAGE_MIN_STARS:
        return Signal("engage", title, None, "not computed", f"only {stars} stars; " + detail)
    ratio = (forks + issues) / stars
    return Signal("engage", title, ratio < ENGAGE_RATIO, f"{ratio:.3f} forks+issues per star", detail)


def compute(daily: dict[str, int], profiles: list[dict], repo: dict, archive_daily: dict[str, int] | None = None) -> list[Signal]:
    return [burst(daily, archive_daily), account_age(profiles), empty_accounts(profiles), creation_clusters(profiles), engagement(repo)]
