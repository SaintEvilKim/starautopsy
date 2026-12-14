"""Offline fakes: no test touches the network."""
import json
from pathlib import Path

import pytest
import requests

FIX = Path(__file__).parent / "fixtures"
FAKE_TOKEN = "test-token-NOT-REAL-0000SECRET1111zz"


class FakeResponse:
    def __init__(self, status=200, text="", headers=None, data=None, content=b""):
        self.status_code = status
        self.text = text if data is None else json.dumps(data)
        self.headers = headers or {}
        self._data = data
        self._content = content

    def json(self):
        return self._data if self._data is not None else json.loads(self.text)

    def iter_content(self, size):
        for i in range(0, len(self._content), size):
            yield self._content[i:i + size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSession:
    """Answers ClickHouse and GitHub calls from saved fixtures."""

    def __init__(self, ch_mode="ok", remaining=5000, limit_after=None, empty_repo=False, archive_fails=False, fix=FIX):
        self.fix = Path(fix)
        self.ch_mode = ch_mode
        self.archive_fails = archive_fails  # only the archive-wide volume query errors
        self.remaining = remaining
        self.limit_after = limit_after  # user lookups allowed before a 403 limit response
        self.empty_repo = empty_repo
        self.users = json.loads((self.fix / "users.json").read_text(encoding="utf-8"))
        self.user_calls = 0
        self.auth_headers = []
        self.headers = {}
        self.downloads = []

    def post(self, url, params=None, data=None, timeout=None):
        assert url.startswith("https://play.clickhouse.com/")
        if self.ch_mode == "timeout":
            raise requests.Timeout("read timed out")
        if self.ch_mode == "error":
            return FakeResponse(500, "Code: 159. DB::Exception: Timeout exceeded: elapsed 60 seconds. (TIMEOUT_EXCEEDED)",
                                {"X-ClickHouse-Exception-Code": "159"})
        sql = data.decode()
        if "INTERVAL 120 DAY" in sql:
            return FakeResponse(text=(self.fix / "ch_asof.tsv").read_text(encoding="utf-8"))
        if "{start:Date}" in sql:
            if self.archive_fails:
                return FakeResponse(500, "Code: 241. DB::Exception: Memory limit exceeded",
                                    {"X-ClickHouse-Exception-Code": "241"})
            return FakeResponse(text=(self.fix / "ch_archive_daily.tsv").read_text(encoding="utf-8"))
        if self.empty_repo:
            return FakeResponse(text="")
        if "max(created_at)" in sql:
            return FakeResponse(text=(self.fix / "ch_repo_last.tsv").read_text(encoding="utf-8"))
        if "row_number" in sql:
            return FakeResponse(text=(self.fix / "ch_sample.tsv").read_text(encoding="utf-8"))
        if "GROUP BY d" in sql:
            return FakeResponse(text=(self.fix / "ch_daily.tsv").read_text(encoding="utf-8"))
        raise AssertionError("unexpected query")

    def get(self, url, headers=None, timeout=None, stream=False):
        self.auth_headers.append((headers or {}).get("Authorization"))
        if url.startswith("https://data.gharchive.org/"):
            self.downloads.append(url)
            return FakeResponse(404)
        path = url.removeprefix("https://api.github.com")
        if path == "/rate_limit":
            return FakeResponse(data={"resources": {"core": {"remaining": self.remaining, "reset": 1765720800}}})
        if path.startswith("/repos/"):
            if self.empty_repo:
                return FakeResponse(data={"full_name": "owner-fixture/empty", "stargazers_count": 0,
                                          "forks_count": 0, "open_issues_count": 0, "subscribers_count": 0})
            return FakeResponse(text=(self.fix / "repo.json").read_text(encoding="utf-8"))
        if path.startswith("/users/"):
            if self.limit_after is not None and self.user_calls >= self.limit_after:
                return FakeResponse(403, "rate limit", {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1765720800"})
            self.user_calls += 1
            u = self.users.get(path.removeprefix("/users/"))
            return FakeResponse(data=u) if u else FakeResponse(404, "{}")
        raise AssertionError("unexpected URL")


@pytest.fixture
def fake_token(monkeypatch):
    monkeypatch.setattr("starautopsy.cli.get_token", lambda: FAKE_TOKEN)
    return FAKE_TOKEN


def fixture_logins():
    data = json.loads((FIX / "users.json").read_text(encoding="utf-8"))
    return list(data) + ["zzfixtureother", "zzfixturepusher"]
