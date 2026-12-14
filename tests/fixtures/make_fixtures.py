"""Regenerate the saved fixtures (fake data only). Run: python tests/fixtures/make_fixtures.py

Every login here is invented and starts with "zzfixture" so tests can grep for it.
"""
import datetime as dt
import gzip
import json
from pathlib import Path

HERE = Path(__file__).parent
REPO = "octo-fixture/widget"


def login(i: int) -> str:
    return f"zzfixturelogin{i:03d}"


def main() -> None:
    (HERE / "ch_asof.tsv").write_text("2026-11-23 13:36:41\n", encoding="utf-8")

    # 60 quiet days with 1 star, then one day with 70 stars (a burst).
    start = dt.date(2026, 8, 1)
    daily = {start + dt.timedelta(days=i): 1 for i in range(60)}
    daily[dt.date(2026, 10, 5)] = 70
    (HERE / "ch_daily.tsv").write_text(
        "".join(f"{d.isoformat()}\t{c}\n" for d, c in sorted(daily.items())), encoding="utf-8"
    )
    # Archive-wide volume: a steady 1000 star events a day over the same range.
    span = (max(daily) - start).days + 1
    (HERE / "ch_archive_daily.tsv").write_text(
        "".join(f"{(start + dt.timedelta(days=i)).isoformat()}\t1000\n" for i in range(span)), encoding="utf-8"
    )
    (HERE / "ch_repo_last.tsv").write_text("2026-10-05 12:00:00\n", encoding="utf-8")

    # 40 sampled accounts: 0-19 young, empty, created the same day; 20-39 older, filled-in profiles.
    sample, users = [], {}
    for i in range(40):
        if i < 20:
            starred = "2026-10-05 12:00:00"
            users[login(i)] = {"login": login(i), "created_at": "2026-10-01T08:00:00Z", "followers": 0,
                               "public_repos": 0, "name": None, "bio": None, "location": None, "blog": "",
                               "company": None, "twitter_username": None,
                               "avatar_url": f"https://avatars.example/{login(i)}"}
        else:
            starred = f"2026-08-{(i % 28) + 1:02d} 09:00:00"
            users[login(i)] = {"login": login(i), "created_at": f"{2012 + i % 10}-0{1 + i % 9}-1{i % 10}T00:00:00Z",
                               "followers": 3 + i, "public_repos": 2 + i % 5, "name": f"Person {login(i)}",
                               "bio": "dev", "location": "Earth", "blog": "", "company": None,
                               "twitter_username": None, "avatar_url": f"https://avatars.example/{login(i)}"}
        sample.append(f"{login(i)}\t{starred}\n")
    (HERE / "ch_sample.tsv").write_text("".join(sample), encoding="utf-8")
    (HERE / "users.json").write_text(json.dumps(users, indent=1), encoding="utf-8")
    (HERE / "repo.json").write_text(json.dumps({
        "full_name": REPO, "stargazers_count": 120, "forks_count": 1,
        "open_issues_count": 0, "subscribers_count": 1}, indent=1), encoding="utf-8")

    # One GH Archive hour: 12 WatchEvents for the repo (one account twice), noise around it.
    lines = []
    for i in range(12):
        lines.append({"type": "WatchEvent", "created_at": f"2026-11-20T10:{i:02d}:00Z",
                      "actor": {"login": login(i)}, "repo": {"name": REPO}, "payload": {"action": "started"}})
    lines.append({"type": "WatchEvent", "created_at": "2026-11-20T10:30:00Z",
                  "actor": {"login": login(0)}, "repo": {"name": REPO}, "payload": {"action": "started"}})
    lines.append({"type": "WatchEvent", "created_at": "2026-11-20T10:40:00Z",
                  "actor": {"login": "zzfixtureother"}, "repo": {"name": "someone/else"}, "payload": {}})
    lines.append({"type": "PushEvent", "created_at": "2026-11-20T10:50:00Z",
                  "actor": {"login": "zzfixturepusher"}, "repo": {"name": REPO}, "payload": {}})
    gz_dir = HERE / "gharchive"
    gz_dir.mkdir(exist_ok=True)
    raw = "".join(json.dumps(x) + "\n" for x in lines).encode()
    with open(gz_dir / "2026-11-20-10.json.gz", "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:
        g.write(raw)


DEMO_REPO = "example/demo-repo"


def demo_login(i: int) -> str:
    # The underscore makes these impossible as GitHub logins, so no real account can match.
    return f"synthetic_user_{i:04d}"


def make_demo() -> None:
    """Synthetic demo data for example/demo-repo (README GIF and card). Nothing here is real."""
    out = HERE / "demo"
    out.mkdir(exist_ok=True)
    (out / "ch_asof.tsv").write_text("2026-10-02 05:00:00\n", encoding="utf-8")
    (out / "ch_repo_last.tsv").write_text("2026-09-28 21:14:00\n", encoding="utf-8")
    start = dt.date(2026, 6, 1)
    daily, archive = {}, {}
    for i in range(120):
        d = start + dt.timedelta(days=i)
        daily[d] = 6 + (i * 7) % 9  # 6 to 14 a day
        archive[d] = 5000
    for i in range(30, 35):  # the archive collected ten times more for five days
        d = start + dt.timedelta(days=i)
        daily[d] *= 10
        archive[d] *= 10
    for d, c in ((dt.date(2026, 8, 14), 400), (dt.date(2026, 8, 15), 320), (dt.date(2026, 8, 16), 180)):
        daily[d] = c
    (out / "ch_daily.tsv").write_text("".join(f"{d}\t{c}\n" for d, c in sorted(daily.items())), encoding="utf-8")
    (out / "ch_archive_daily.tsv").write_text("".join(f"{d}\t{c}\n" for d, c in sorted(archive.items())), encoding="utf-8")

    # 120 sampled accounts: 30 young (distinct creation days), 8 empty, the rest established.
    sample, users = [], {}
    for i in range(120):
        star_day = start + dt.timedelta(days=(i * 37) % 120)
        if i < 30:
            created = star_day - dt.timedelta(days=3 + i % 25)
        else:
            created = dt.date(2011 + i % 14, 1 + i % 12, 1 + (i * 3) % 28)
        empty = 30 <= i < 38
        users[demo_login(i)] = {
            "login": demo_login(i), "created_at": f"{created}T06:00:00Z",
            "followers": 0 if empty else 1 + i % 40, "public_repos": 0 if empty else 1 + i % 9,
            "name": None if empty else f"Synthetic person {i}", "bio": None, "location": None, "blog": "",
            "company": None, "twitter_username": None, "avatar_url": "https://avatars.invalid/synthetic",
        }
        sample.append(f"{demo_login(i)}\t{star_day} 12:00:00\n")
    (out / "ch_sample.tsv").write_text("".join(sample), encoding="utf-8")
    (out / "users.json").write_text(json.dumps(users, indent=1), encoding="utf-8")
    total = sum(daily.values())
    (out / "repo.json").write_text(json.dumps({
        "full_name": DEMO_REPO, "stargazers_count": total - 40, "forks_count": 180,
        "open_issues_count": 41, "subscribers_count": 37}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
    make_demo()
