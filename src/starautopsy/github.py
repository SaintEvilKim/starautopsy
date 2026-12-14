"""GitHub REST access: token lookup, rate limits, repository info, and stargazer account details.

The token is kept in memory only. Stargazer logins are used only to call GET /users/{login};
the on-disk cache is keyed by a salted hash and stores derived numbers, never the login.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import secrets
import subprocess
from pathlib import Path
from urllib.parse import quote

import requests

from .sources import SourceError

API = "https://api.github.com"
CACHE_DAYS = 30
RESERVE = 5  # requests kept back for the rate-limit check and retries
NO_TOKEN_NOTE = (
    "No GitHub token found: GitHub allows only 60 requests per hour without one. "
    "Run `gh auth login` or set GITHUB_TOKEN for larger samples."
)
PROFILE_FIELDS = ("name", "bio", "location", "blog", "company", "twitter_username")


def get_token() -> str | None:
    try:
        out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=15)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None


class RateLimited(Exception):
    def __init__(self, reset: str):
        super().__init__(reset)
        self.reset = reset


def _reset_text(headers) -> str:
    try:
        ts = int(headers.get("X-RateLimit-Reset", ""))
        return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%H:%M UTC")
    except ValueError:
        return "unknown"


class GitHub:
    def __init__(self, token: str | None, session):
        self.s = session
        self.headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"

    def _get(self, path: str):
        try:
            r = self.s.get(API + path, headers=self.headers, timeout=30)
        except requests.RequestException as e:
            raise SourceError(f"GitHub API could not be reached ({type(e).__name__}).") from None
        if r.status_code in (403, 429) and (
            r.headers.get("X-RateLimit-Remaining") == "0" or r.status_code == 429
        ):
            raise RateLimited(_reset_text(r.headers))
        return r

    def rate(self) -> tuple[int, str]:
        r = self._get("/rate_limit")
        if r.status_code != 200:
            return 0, "unknown"
        core = r.json()["resources"]["core"]
        reset = dt.datetime.fromtimestamp(core["reset"], dt.timezone.utc).strftime("%H:%M UTC")
        return int(core["remaining"]), reset

    def repo(self, full_name: str) -> dict:
        try:
            r = self._get(f"/repos/{full_name}")
        except RateLimited as e:
            raise SourceError(f"GitHub API rate limit reached (resets {e.reset}). No report was produced.") from None
        if r.status_code == 404:
            raise SourceError(f"Repository not found or not public: {full_name}")
        if r.status_code != 200:
            raise SourceError(f"GitHub API error for repository info (HTTP {r.status_code}).")
        return r.json()

    def user(self, login: str) -> dict | None:
        r = self._get(f"/users/{quote(login, safe='')}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise SourceError(f"GitHub API error for an account lookup (HTTP {r.status_code}).")
        return r.json()


def summarize_user(u: dict) -> dict:
    """Keep only derived values: nothing that identifies the account."""
    return {
        "created_at": u["created_at"],
        "followers": int(u.get("followers") or 0),
        "public_repos": int(u.get("public_repos") or 0),
        "empty_profile": not any((u.get(k) or "").strip() for k in PROFILE_FIELDS),
    }


class UserCache:
    """users.json: {salted_hash: {derived fields, fetched}}. salt.txt is created once per cache folder."""

    def __init__(self, folder: Path | None):
        self.folder = Path(folder) if folder else None
        self.data: dict[str, dict] = {}
        self.salt = secrets.token_hex(16)
        if self.folder:
            self.folder.mkdir(parents=True, exist_ok=True)
            salt_file = self.folder / "salt.txt"
            if salt_file.exists():
                self.salt = salt_file.read_text(encoding="ascii").strip()
            else:
                salt_file.write_text(self.salt, encoding="ascii")
            path = self.folder / "users.json"
            if path.exists():
                self.data = json.loads(path.read_text(encoding="utf-8"))

    def key(self, login: str) -> str:
        return hashlib.sha256((self.salt + login.lower()).encode()).hexdigest()

    def get(self, login: str) -> dict | None:
        item = self.data.get(self.key(login))
        if not item:
            return None
        age = dt.date.today() - dt.date.fromisoformat(item["fetched"])
        return item if age.days <= CACHE_DAYS else None

    def put(self, login: str, value: dict) -> None:
        self.data[self.key(login)] = dict(value, fetched=dt.date.today().isoformat())

    def save(self) -> None:
        if self.folder:
            (self.folder / "users.json").write_text(json.dumps(self.data), encoding="utf-8")


def collect_profiles(sample, gh: GitHub, cache: UserCache) -> tuple[list[dict], list[str], int]:
    """Return (profiles, notes, used_api_calls). Each profile: starred_at + derived account fields.

    Accounts that no longer exist are counted in notes, not treated as zero.
    """
    notes: list[str] = []
    profiles: list[dict] = []
    todo = []
    gone = calls = 0
    for login, starred in sample:
        hit = cache.get(login)
        if hit is None:
            todo.append((login, starred))
        elif hit.get("gone"):
            gone += 1
        else:
            profiles.append(dict(hit, starred_at=starred))
    if todo:
        try:
            remaining, reset = gh.rate()
        except RateLimited as e:
            remaining, reset = 0, e.reset
        allowed = max(0, remaining - RESERVE)
        if allowed < len(todo):
            notes.append(
                f"GitHub API limit: {remaining} requests left (resets {reset}). "
                f"Account details fetched for {len(profiles) + allowed} of {len(sample)} sampled accounts."
            )
            todo = todo[:allowed]
        for login, starred in todo:
            try:
                u = gh.user(login)
            except RateLimited as e:
                notes.append(f"GitHub API limit reached during lookups (resets {e.reset}); the sample was cut short.")
                break
            calls += 1
            if u is None:
                gone += 1
                cache.data[cache.key(login)] = {"gone": True, "fetched": dt.date.today().isoformat()}
                continue
            value = summarize_user(u)
            cache.put(login, value)
            profiles.append(dict(value, starred_at=starred))
        cache.save()
    if gone:
        notes.append(f"{gone} sampled accounts no longer exist and were left out.")
    return profiles, notes, calls
