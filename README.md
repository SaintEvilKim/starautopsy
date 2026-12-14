# StarAutopsy

English | [한국어](README.ko.md)

StarAutopsy looks at the public star history of a GitHub repository and reports five statistical signals with uncertainty ranges. It does not decide what the numbers mean.

![Terminal run and card for the synthetic repository example/demo-repo](assets/demo.gif)

*The GIF and the card below use synthetic demo data for a made-up repository, `example/demo-repo`. No real repository or account appears in them.*

## Why

A star count is a single number. It says nothing about when the stars arrived or what kind of accounts gave them. StarAutopsy puts a few of those facts side by side (daily star history, account age at the time of starring, empty profiles, accounts created on the same day, and forks and issues compared with stars) so you can look at the shape behind the number before you rely on it.

The result is a set of measurements. A raised signal has ordinary explanations too: a launch post, a conference talk or a mention in a newsletter can all bring a burst of new accounts.

## Install

StarAutopsy is installed from source for now. A PyPI package is planned (coming soon).

```
git clone https://github.com/SaintEvilKim/starautopsy
cd starautopsy
python -m venv .venv
.venv/Scripts/python -m pip install .      # Windows
.venv/bin/python -m pip install .          # macOS / Linux
```

Python 3.10 or newer. Dependencies: `requests` and `Pillow`.

## Usage

```
starautopsy owner/repo
starautopsy https://github.com/owner/repo --sample 100 --out report
```

| Option | Meaning |
|---|---|
| `--sample N` | Accounts to look up on GitHub (default 200, maximum 1000). The sample is stratified by month of the first star. |
| `--out DIR` | Output folder (default `starautopsy-report`). |
| `--cache-dir DIR` | Cache folder (default `~/.cache/starautopsy`). |
| `--source gharchive --since D --until D` | Read raw GH Archive hourly files instead of the ClickHouse mirror. Dates are UTC, `YYYY-MM-DD` or `YYYY-MM-DDTHH`. |
| `--max-hours N` | Cap on hourly files for `--source gharchive` (default 48, each file is several MB). |

Each run writes three files to the output folder and prints the same summary:

- `owner-repo.txt`: the terminal summary
- `owner-repo.png`: a 1200x630 card for sharing
- `owner-repo.html`: a single-file report with the daily chart (no external scripts or fonts)

![Card for the synthetic repository example/demo-repo](assets/demo-card.png)

*Card from synthetic demo data.*

## Data sources and limits

- **Star events** come from GH Archive, read through the public ClickHouse mirror (`play.clickhouse.com`, table `github_events`, `WatchEvent`). With `--source gharchive` they come from the raw hourly files at `data.gharchive.org`.
- **Account details** (creation date, followers, public repositories, profile fields) come from the GitHub REST API, for the sampled accounts only.

Things to keep in mind:

- **Archive delay.** The archive is not live. Every report shows two times: the newest star event in the whole archive, and the last archive record for this repository. They can differ by days or weeks.
- **Collection changes.** The number of events the archive collects per day changes a lot over time, sometimes by a factor of 100 within a week. The burst signal compares each day with the archive-wide volume for that day, so a day on which the archive simply collected more does not raise it. This assumes that gaps in collection affect all repositories alike.
- **Star removals are not recorded.** The archive records when a star is given, not when it is taken back, so the archive count and the current star count differ.
- **Renamed repositories.** Star events recorded before a repository was renamed stay under the old name and are not counted.
- **Deleted accounts** cannot be looked up. They are left out of the account signals and their number is shown as a note.
- **Sampling.** Account signals come from a sample, so each share is shown with a 95% range (Wilson interval). With fewer than 10 sampled accounts the account signals are not computed.

## The five signals

| Signal | What is measured | Raised when |
|---|---|---|
| Sudden star bursts | Days with far more first stars than the previous 28 days, scaled to the archive-wide daily volume | A day has at least 20 stars and at least 8 times the expected count, and such days hold 30% or more of all stars |
| Young accounts | Account age at the moment of starring (not today) | 20% or more of sampled accounts were under 30 days old |
| Empty accounts | No followers, no public repositories and no profile fields filled in | 25% or more of sampled accounts |
| Same-day accounts | Accounts whose creation date is shared by 3 or more sampled accounts | 10% or more of sampled accounts |
| Forks and issues per star | (forks + open issues and pull requests) / stars | Below 0.02, for repositories with at least 50 stars |

A signal that cannot be computed is shown as "not computed" with the reason, never as zero. The thresholds are starting values and may change as more repositories are measured.

## Using the results responsibly

- **No account names are kept.** The names of accounts that starred a repository are used in memory to look up their public details and are never written to any output or cache file. The cache stores salted hashes, and entries expire after 30 days.
- **Signals, not verdicts.** A raised signal is a pattern in public data. It does not say who did what or why.
- **Do not use the results against anyone.** Please do not use a report to accuse, shame or blame a maintainer, a contributor or anyone who starred a repository.

Every output ends with this sentence:

> These are statistical signals from public archive data, not a verdict about any repository or person; do not use them to accuse or blame anyone.

## Privacy and tokens

- StarAutopsy reads a GitHub token from `gh auth token` if the GitHub CLI is signed in, otherwise from the `GITHUB_TOKEN` or `GH_TOKEN` environment variable.
- The token is kept in memory only. It is not written to any file, log or output, and it is sent only to `api.github.com`.
- Without a token GitHub allows 60 requests per hour, so the sample becomes small. When the remaining rate limit is lower than the sample, the sample is reduced and the report says so.
- ClickHouse queries pass the repository name as a query parameter, not as part of the SQL text.

## Tests

```
.venv/Scripts/python -m pip install -e .[test]
.venv/Scripts/python -m pytest
```

Tests use saved fixtures and make no network calls. `python tests/fixtures/make_fixtures.py` regenerates the fixtures, and `python scripts/make_demo.py` rebuilds the demo GIF, the demo card and `assets/social-preview.png` from the synthetic data.

## License

MIT. See [LICENSE](LICENSE).
