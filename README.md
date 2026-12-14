# starautopsy

Look for unusual patterns in a GitHub repository's stars. It reports signals, not verdicts.

Status: early development (stage 1). Not published on PyPI yet.

## Install (from source)

```
python -m venv .venv
.venv/Scripts/python -m pip install -e .[test]     # Windows
.venv/bin/python -m pip install -e .[test]         # macOS / Linux
```

## Run

```
starautopsy owner/repo
starautopsy https://github.com/owner/repo --sample 100 --out report
```

Star events come from the public GH Archive mirror on ClickHouse
(`play.clickhouse.com`, table `github_events`, `WatchEvent`). Account details come from
the GitHub REST API (`GET /users/{login}`), using `gh auth token`, `GITHUB_TOKEN` or `GH_TOKEN`
if available (without a token GitHub allows 60 requests per hour).

If the ClickHouse mirror is unavailable, you can read raw GH Archive hourly files instead
(downloaded to the cache folder, capped at 48 hours unless `--max-hours` is raised):

```
starautopsy owner/repo --source gharchive --since 2026-11-20 --until 2026-11-21
```

Outputs: a terminal summary, `<owner>-<repo>.png` (share card), `<owner>-<repo>.html`
(single-file report) and `<owner>-<repo>.txt` in the `--out` folder.
No stargazer account names are written to any output or cache (cache keys are salted hashes).

## Tests

```
.venv/Scripts/python -m pytest
```

Tests use saved fixtures and make no network calls.

## License

MIT
