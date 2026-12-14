import datetime as dt

from starautopsy import signals as S


def quiet_days(n=60, per_day=2):
    start = dt.date(2026, 1, 1)
    return {(start + dt.timedelta(days=i)).isoformat(): per_day for i in range(n)}


def prof(created, starred="2026-06-01T00:00:00+00:00", followers=5, repos=3, empty=False):
    return {"created_at": created, "starred_at": starred, "followers": followers, "public_repos": repos,
            "empty_profile": empty}


def normal_profiles(n=30):
    return [prof(f"{2010 + i % 12}-{1 + i % 12:02d}-{1 + i % 27:02d}T00:00:00Z") for i in range(n)]


# 1. bursts
def test_burst_positive():
    daily = quiet_days()
    daily["2026-03-05"] = 200
    s = S.burst(daily)
    assert s.flagged is True and "2026-03-05" in s.detail


def test_burst_negative_steady_growth():
    assert S.burst(quiet_days(per_day=5)).flagged is False


def test_burst_ignores_archive_collection_swings():
    # The archive collects 20 times more events for a week; the repository's share stays the same.
    archive = {d: 1000 for d in quiet_days(90)}
    start = dt.date(2026, 1, 1)
    for i in range(60, 67):
        archive[(start + dt.timedelta(days=i)).isoformat()] = 20000
    daily = {d: a // 250 for d, a in archive.items()}  # 4 a day, 80 a day in the busy week
    assert S.burst(daily).flagged is True  # raw counts would raise it
    s = S.burst(daily, archive)
    assert s.flagged is False and "scaled to archive-wide daily volume" in s.detail


def test_burst_found_when_archive_volume_is_steady():
    archive = {d: 1000 for d in quiet_days(90)}
    daily = quiet_days(90, per_day=4)
    daily["2026-03-05"] = 200
    s = S.burst(daily, archive)
    assert s.flagged is True and "2026-03-05" in s.detail


def test_burst_not_computed_when_tiny():
    assert S.burst({"2026-01-01": 3}).flagged is None


# 2. account age at star time
def test_age_positive():
    young = [prof("2026-05-25T00:00:00Z") for _ in range(10)]
    assert S.account_age(normal_profiles(20) + young).flagged is True


def test_age_negative():
    assert S.account_age(normal_profiles(30)).flagged is False


def test_age_uses_star_time_not_today():
    # created 10 days before the star, long ago: young at star time
    old_but_young_at_star = [prof("2020-01-01T00:00:00Z", starred="2020-01-11T00:00:00+00:00") for _ in range(10)]
    assert S.account_age(old_but_young_at_star).flagged is True


# 3. empty accounts
def test_empty_positive():
    empties = [prof(f"2015-0{1 + i % 9}-01T00:00:00Z", followers=0, repos=0, empty=True) for i in range(15)]
    assert S.empty_accounts(normal_profiles(15) + empties).flagged is True


def test_empty_negative_needs_all_three_empty():
    # no followers and no repos but a filled-in profile does not count
    almost = [prof("2015-01-01T00:00:00Z", followers=0, repos=0, empty=False) for _ in range(15)]
    assert S.empty_accounts(normal_profiles(15) + almost).flagged is False


# 4. same-day account creation
def test_cluster_positive():
    same = [prof("2025-12-24T03:00:00Z") for _ in range(5)]
    assert S.creation_clusters(normal_profiles(25) + same).flagged is True


def test_cluster_negative():
    assert S.creation_clusters(normal_profiles(30)).flagged is False


def test_account_signals_not_computed_below_minimum():
    few = normal_profiles(S.MIN_ACCOUNTS - 1)
    for fn in (S.account_age, S.empty_accounts, S.creation_clusters):
        s = fn(few)
        assert s.flagged is None and s.value == "not computed"


# 5. forks and issues against stars
def test_engagement_positive():
    assert S.engagement({"stargazers_count": 5000, "forks_count": 10, "open_issues_count": 2}).flagged is True


def test_engagement_negative():
    assert S.engagement({"stargazers_count": 5000, "forks_count": 600, "open_issues_count": 40}).flagged is False


def test_engagement_not_computed_for_small_repo():
    assert S.engagement({"stargazers_count": 3}).flagged is None


def test_wilson_range_narrows_with_sample():
    lo1, hi1 = S.wilson(5, 10)
    lo2, hi2 = S.wilson(500, 1000)
    assert hi1 - lo1 > hi2 - lo2 and lo2 < 0.5 < hi2
