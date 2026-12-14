import re
import shutil
from pathlib import Path

import pytest

from starautopsy import cli
from starautopsy.cli import main, parse_repo
from starautopsy.sources import SourceError, gharchive_hours

from conftest import FAKE_TOKEN, FIX, FakeSession, fixture_logins

FORBIDDEN = re.compile(r"\bfake\b|fraud|\bbots?\b|scam|manipulat|가짜|조작|사기", re.I)


def run(tmp_path, session, *extra):
    out, cache = tmp_path / "out", tmp_path / "cache"
    code = main(["octo-fixture/widget", "--out", str(out), "--cache-dir", str(cache), *extra], session=session)
    return code, out, cache


def all_text(*folders):
    """Every file under the folders, decoded loosely (PNG included as bytes)."""
    blobs = []
    for folder in folders:
        for p in Path(folder).rglob("*"):
            if p.is_file():
                blobs.append(p.read_bytes().decode("latin-1"))
    return "\n".join(blobs)


def test_parse_repo_forms():
    assert parse_repo("example/demo-repo") == "example/demo-repo"
    assert parse_repo("https://github.com/example/demo-repo/") == "example/demo-repo"
    assert parse_repo("https://github.com/octo-fixture/widget.git") == "octo-fixture/widget"
    with pytest.raises(Exception):
        parse_repo("not a repo")


def test_clickhouse_end_to_end(tmp_path, capsys, fake_token):
    session = FakeSession()
    code, out, cache = run(tmp_path, session, "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0
    files = sorted(p.name for p in out.iterdir())
    assert files == ["octo-fixture-widget.html", "octo-fixture-widget.png", "octo-fixture-widget.txt"]
    html = (out / "octo-fixture-widget.html").read_text(encoding="utf-8")
    for text in (stdout, html):
        assert "ClickHouse public GH Archive mirror" in text  # source name
        assert "Data as of: 2026-11-23 13:36:41 UTC" in text  # archive as-of time
        assert "Stars: 130 in archive vs 120 on GitHub now" in text  # archive count vs stars
        assert "Sample: 40 accounts checked (drawn 40" in text  # sample size
        assert "Suspicious signals: 5 of 5" in text or "5 of 5 computed signals raised" in text
        assert "not a verdict" in text
    assert (out / "octo-fixture-widget.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert session.auth_headers and all(h == f"Bearer {FAKE_TOKEN}" for h in session.auth_headers)


def test_no_login_or_token_in_any_output_or_cache(tmp_path, capsys, fake_token):
    code, out, cache = run(tmp_path, FakeSession(), "--sample", "40")
    captured = capsys.readouterr()
    assert code == 0
    assert (cache / "users.json").exists()  # the cache was really written
    everything = all_text(out, cache) + captured.out + captured.err
    leaked = [x for x in fixture_logins() if x.lower() in everything.lower()]
    assert leaked == []
    assert "zzfixture" not in everything.lower()
    assert "avatars.example" not in everything
    assert FAKE_TOKEN not in everything


def test_no_verdict_words(tmp_path, capsys, fake_token):
    run(tmp_path, FakeSession(), "--sample", "40")
    captured = capsys.readouterr()
    out = tmp_path / "out"
    text = captured.out + "".join(p.read_text(encoding="utf-8") for p in out.glob("*.txt")) + \
        "".join(p.read_text(encoding="utf-8") for p in out.glob("*.html"))
    assert FORBIDDEN.search(text) is None


@pytest.mark.parametrize("mode,why", [("error", "returned an error (HTTP 500)"), ("timeout", "timed out")])
def test_clickhouse_failure_is_loud_and_writes_nothing(tmp_path, capsys, fake_token, mode, why):
    code, out, cache = run(tmp_path, FakeSession(ch_mode=mode))
    err = capsys.readouterr().err
    assert code == 2
    assert why in err
    assert "--source gharchive --since YYYY-MM-DD --until YYYY-MM-DD" in err
    assert not out.exists()  # no report at all, never a silent zero


def test_no_star_records(tmp_path, capsys, fake_token):
    out, cache = tmp_path / "out", tmp_path / "cache"
    code = main(["owner-fixture/empty", "--out", str(out), "--cache-dir", str(cache)], session=FakeSession(empty_repo=True))
    stdout = capsys.readouterr().out
    assert code == 0
    assert "No star records found" in stdout
    assert "Stars: 0 in archive vs 0 on GitHub now" in stdout
    assert "Suspicious signals: 0 of 0 computed" in stdout
    assert len(list(out.iterdir())) == 3


def test_rate_limit_shrinks_sample_and_says_so(tmp_path, capsys, fake_token):
    code, out, _ = run(tmp_path, FakeSession(remaining=20), "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0
    assert "GitHub API limit: 20 requests left" in stdout
    assert "Sample: 15 accounts checked (drawn 40" in stdout


def test_rate_limit_exhausted_marks_signals_not_computed(tmp_path, capsys, fake_token):
    code, out, _ = run(tmp_path, FakeSession(remaining=0), "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0
    assert "GitHub API limit: 0 requests left" in stdout
    assert "Sample: 0 accounts checked" in stdout
    assert stdout.count("[-]") == 3  # account signals: not computed, never 0%
    assert "sampled accounts (95% range" not in stdout


def test_rate_limit_hit_mid_lookup(tmp_path, capsys, fake_token):
    code, out, _ = run(tmp_path, FakeSession(limit_after=12), "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0
    assert "limit reached during lookups" in stdout
    assert "Sample: 12 accounts checked" in stdout


def test_cache_reused_without_new_calls(tmp_path, capsys, fake_token):
    run(tmp_path, FakeSession(), "--sample", "40")
    second = FakeSession()
    code, _, _ = run(tmp_path, second, "--sample", "40")
    assert code == 0 and second.user_calls == 0


GITHUB_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")


def test_demo_fixture_has_no_real_login_shapes(tmp_path, capsys, fake_token):
    import json
    demo = FIX / "demo"
    users = json.loads((demo / "users.json").read_text(encoding="utf-8"))
    sampled = [ln.split("\t")[0] for ln in (demo / "ch_sample.tsv").read_text(encoding="utf-8").splitlines()]
    logins = list(users) + [u["login"] for u in users.values()] + sampled
    assert len(sampled) == 120
    # every login is impossible on GitHub (underscore), so it cannot be a real account
    assert [x for x in logins if GITHUB_LOGIN.fullmatch(x)] == []
    assert GITHUB_LOGIN.fullmatch("octo-fixture")  # the pattern itself accepts a normal login
    out, cache = tmp_path / "out", tmp_path / "cache"
    code = main(["example/demo-repo", "--sample", "120", "--out", str(out), "--cache-dir", str(cache)],
                session=FakeSession(fix=demo))
    captured = capsys.readouterr()
    assert code == 0
    assert "synthetic_user" not in (all_text(out, cache) + captured.out).lower()


def test_cache_entries_expire_after_30_days(tmp_path):
    import datetime as dt
    from starautopsy.github import UserCache
    cache = UserCache(tmp_path)
    cache.put("zzfixturelogin001", {"followers": 1})
    cache.put("zzfixturelogin002", {"followers": 2})
    today = dt.date.today()
    cache.data[cache.key("zzfixturelogin001")]["fetched"] = (today - dt.timedelta(days=30)).isoformat()
    cache.data[cache.key("zzfixturelogin002")]["fetched"] = (today - dt.timedelta(days=31)).isoformat()
    cache.save()
    again = UserCache(tmp_path)  # read back from disk
    assert again.get("zzfixturelogin001")["followers"] == 1
    assert again.get("zzfixturelogin002") is None


def test_no_token_note(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "get_token", lambda: None)
    session = FakeSession()
    run(tmp_path, session, "--sample", "40")
    assert "60 requests per hour" in capsys.readouterr().out
    assert all(h is None for h in session.auth_headers)


def test_gharchive_source_from_saved_hour(tmp_path, capsys, fake_token):
    cache = tmp_path / "cache"
    (cache / "gharchive").mkdir(parents=True)
    shutil.copy(FIX / "gharchive" / "2026-11-20-10.json.gz", cache / "gharchive")
    session = FakeSession()
    code, out, _ = run(tmp_path, session, "--source", "gharchive", "--since", "2026-11-20T10",
                       "--until", "2026-11-20T10", "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0 and session.downloads == []
    assert "GH Archive raw hourly files" in stdout
    assert "Data as of: 2026-11-20 10:40:00 UTC" in stdout
    assert "Stars: 12 in archive vs 120 on GitHub now" in stdout  # one account starred twice
    assert "Sample: 12 accounts checked (drawn 12" in stdout
    # the raw public hour file is the only thing in the cache that may hold logins
    derived = all_text(out) + (cache / "users.json").read_text(encoding="utf-8") + stdout
    assert "zzfixture" not in derived.lower()


def test_repo_last_record_shown_apart_from_archive_date(tmp_path, capsys, fake_token):
    code, out, _ = run(tmp_path, FakeSession(), "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0
    html = (out / "octo-fixture-widget.html").read_text(encoding="utf-8")
    txt = (out / "octo-fixture-widget.txt").read_text(encoding="utf-8")
    for text in (stdout, html, txt):
        assert "Data as of: 2026-11-23 13:36:41 UTC (newest star event in the whole archive)" in text
        assert "Last archive record for this repository: 2026-10-05 12:00:00 UTC" in text
        assert "renamed" in text  # rename limitation note
        assert "scaled to archive-wide daily volume" in text


def test_archive_volume_failure_falls_back_with_note(tmp_path, capsys, fake_token):
    code, _, _ = run(tmp_path, FakeSession(archive_fails=True), "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0
    assert "Archive-wide daily volume was unavailable" in stdout
    assert "raw daily counts" in stdout


def test_gharchive_repo_last_record(tmp_path, capsys, fake_token):
    cache = tmp_path / "cache"
    (cache / "gharchive").mkdir(parents=True)
    shutil.copy(FIX / "gharchive" / "2026-11-20-10.json.gz", cache / "gharchive")
    code, _, _ = run(tmp_path, FakeSession(), "--source", "gharchive", "--since", "2026-11-20T10",
                     "--until", "2026-11-20T10", "--sample", "40")
    stdout = capsys.readouterr().out
    assert code == 0
    assert "Data as of: 2026-11-20 10:40:00 UTC" in stdout  # another repository's event
    assert "Last archive record for this repository: 2026-11-20 10:30:00 UTC" in stdout


def test_gharchive_missing_hour_is_reported(tmp_path, capsys, fake_token):
    session = FakeSession()
    code, out, _ = run(tmp_path, session, "--source", "gharchive", "--since", "2026-11-20T11",
                       "--until", "2026-11-20T11")
    stdout = capsys.readouterr().out
    assert code == 0 and len(session.downloads) == 1
    assert "1 of 1 hourly files were not available" in stdout
    assert "No star records found" in stdout


def test_gharchive_hour_cap_blocks_big_ranges(tmp_path, capsys, fake_token):
    session = FakeSession()
    code, out, _ = run(tmp_path, session, "--source", "gharchive", "--since", "2026-11-01", "--until", "2026-11-30")
    err = capsys.readouterr().err
    assert code == 2 and "needs 720 hourly files" in err and "limit is 48" in err
    assert session.downloads == [] and not out.exists()


def test_gharchive_needs_dates(tmp_path, capsys, fake_token):
    with pytest.raises(SystemExit):
        run(tmp_path, FakeSession(), "--source", "gharchive")
    assert "needs --since and --until" in capsys.readouterr().err


def test_gharchive_hours_inclusive_day():
    assert len(gharchive_hours("2026-11-20", "2026-11-20", 48)) == 24
    with pytest.raises(SourceError):
        gharchive_hours("2026-11-21", "2026-11-20", 48)
