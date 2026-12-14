"""Terminal summary, PNG card and single-file HTML report.

Nothing here receives stargazer logins: only counts, shares and the signals.
"""
from __future__ import annotations

import datetime as dt
import html
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .signals import Signal
from .sources import SOURCE_LABELS

DISCLAIMER = (
    "These are statistical signals from public archive data, not a verdict about any repository or person; "
    "do not use them to accuse or blame anyone."
)
ARCHIVE_NOTE = (
    "Archive coverage varies over time and star removals are not recorded, "
    "so archive counts differ from the current star count."
)
RENAME_NOTE = "Star events recorded before a repository was renamed stay under the old name and are not counted here."
NOTES = [ARCHIVE_NOTE, RENAME_NOTE]


@dataclass
class Result:
    repo: str
    source: str
    as_of: str | None
    archive_total: int
    current_stars: int
    sample_drawn: int
    sample_used: int
    period: str
    daily: dict[str, int]
    signals: list[Signal]
    notes: list[str] = field(default_factory=list)
    repo_last: str | None = None
    generated: str = field(default_factory=lambda: dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))

    @property
    def flagged(self) -> int:
        return sum(s.flagged is True for s in self.signals)

    @property
    def computed(self) -> int:
        return sum(s.flagged is not None for s in self.signals)


def header_lines(r: Result) -> list[str]:
    as_of = f"{r.as_of} UTC" if r.as_of else "no events found"
    lines = [
        f"Data source: {SOURCE_LABELS[r.source]}",
        f"Data as of: {as_of} (newest star event in the whole archive)",
        f"Last archive record for this repository: {r.repo_last} UTC" if r.repo_last
        else "Last archive record for this repository: none",
    ]
    if r.period:
        lines.append(f"Range covered: {r.period}")
    lines += [
        f"Stars: {r.archive_total:,} in archive vs {r.current_stars:,} on GitHub now",
        f"Sample: {r.sample_used:,} accounts checked (drawn {r.sample_drawn:,}, stratified by period)",
    ]
    if r.archive_total == 0:
        lines.append("No star records found for this repository in the archive.")
    return lines


def _mark(s: Signal) -> str:
    return {True: "[!]", False: "[ ]", None: "[-]"}[s.flagged]


def render_text(r: Result) -> str:
    out = [f"StarAutopsy: {r.repo}", *header_lines(r), ""]
    out.append(f"Suspicious signals: {r.flagged} of {r.computed} computed (5 checked)")
    for s in r.signals:
        out.append(f"  {_mark(s)} {s.title}: {s.value}" + (f" ({s.detail})" if s.detail else ""))
    out.append("")
    for n in [*r.notes, *NOTES]:
        out.append(f"Note: {n}")
    out.append(f"Generated {r.generated}")
    out.append(DISCLAIMER)
    return "\n".join(out)


def _font(size: int, bold: bool = False):
    # System fonts only: Segoe UI (Windows), Arial, then DejaVu (common on Linux).
    names = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _fit(draw, text: str, font, width: int) -> str:
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "...", font=font) > width:
        text = text[:-1]
    return text + "..."


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and draw.textlength(trial, font=font) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur] if cur else lines


# Card palette: neutral greys and one slate blue. No status colour implies a judgement.
INK, MUTED, FAINT, RULE, PAPER, ACCENT = (31, 35, 40), (96, 102, 112), (160, 166, 175), (222, 225, 230), (248, 248, 246), (61, 79, 107)
CARD_TITLES = {
    "burst": "Sudden star bursts",
    "age": "Accounts under 30 days old",
    "empty": "Empty accounts",
    "cluster": "Accounts created the same day",
    "engage": "Forks and issues per star",
}
STATUS_WORDS = {True: "raised", False: "not raised", None: "not computed"}


def _bars(daily: dict[str, int], n: int) -> list[int]:
    """Daily counts summed into at most n equal buckets."""
    vals = _filled(daily)
    size = max(1, -(-len(vals) // n))
    return [sum(vals[i:i + size]) for i in range(0, len(vals), size)]


def draw_card(r: Result) -> Image.Image:
    w, h, m = 1200, 630, 56
    img = Image.new("RGB", (w, h), PAPER)
    d = ImageDraw.Draw(img)
    d.text((m, 40), "StarAutopsy", fill=MUTED, font=_font(22, True))
    d.text((m, 70), _fit(d, r.repo, _font(40, True), w - 2 * m), fill=INK, font=_font(40, True))
    d.line([(m, 136), (w - m, 136)], fill=RULE, width=2)

    # left column: the big number and the daily chart
    big = _font(120, True)
    num = str(r.flagged)
    d.text((m, 150), num, fill=INK, font=big)
    nx = m + d.textlength(num, font=big) + 10
    d.text((nx, 205), "/ 5", fill=MUTED, font=_font(48, True))
    d.text((m, 300), "signals raised", fill=INK, font=_font(24, True))
    d.text((m, 332), f"{r.computed} of 5 could be computed", fill=MUTED, font=_font(18))
    left, right, top, bottom = m, 420, 392, 466
    d.text((left, 370), "Stars per day in the archive", fill=MUTED, font=_font(15))
    if r.daily:
        vals = _bars(r.daily, 90)
        peak = max(vals) or 1
        bw = (right - left) / len(vals)
        for i, v in enumerate(vals):
            if v:
                x0 = left + i * bw
                d.rectangle([x0, bottom - max(1, v / peak * (bottom - top)), x0 + max(1, bw - 1), bottom], fill=ACCENT)
    d.line([(left, bottom + 1), (right, bottom + 1)], fill=RULE, width=1)
    d.text((left, bottom + 6), _fit(d, r.period, _font(14), right - left), fill=FAINT, font=_font(14))

    # right column: five signal rows
    x, y, row = 470, 156, 62
    label, small = _font(21, True), _font(16)
    for s in r.signals:
        cx, cy, rad = x + 11, y + 14, 9
        if s.flagged is True:
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=ACCENT)
        elif s.flagged is False:
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=FAINT, width=2)
        else:
            d.line([(cx - rad, cy), (cx + rad, cy)], fill=FAINT, width=3)
        status = STATUS_WORDS[s.flagged]
        sw = d.textlength(status, font=small)
        d.text((w - m - sw, y + 4), status, fill=ACCENT if s.flagged else MUTED, font=small)
        d.text((x + 34, y), _fit(d, CARD_TITLES.get(s.key, s.title), label, w - m - sw - x - 50), fill=INK, font=label)
        value = s.value.replace(" sampled accounts", " sampled")
        d.text((x + 34, y + 30), _fit(d, value, small, w - m - x - 34), fill=MUTED, font=small)
        y += row

    # facts and the limitation sentence
    d.line([(m, 488), (w - m, 488)], fill=RULE, width=2)
    facts = _font(15)
    src = "ClickHouse GH Archive mirror" if r.source == "clickhouse" else "GH Archive raw files"
    as_of = r.as_of[:10] if r.as_of else "none"
    last = r.repo_last[:10] if r.repo_last else "none"
    line1 = f"Source: {src}   Archive data as of {as_of}   Last record for this repository {last}"
    line2 = (f"Sample: {r.sample_used:,} accounts checked of {r.archive_total:,} in the archive"
             f" ({r.current_stars:,} stars on GitHub now)   Generated {r.generated}")
    d.text((m, 500), _fit(d, line1, facts, w - 2 * m), fill=MUTED, font=facts)
    d.text((m, 522), _fit(d, line2, facts, w - 2 * m), fill=MUTED, font=facts)
    foot = _font(16)
    for i, ln in enumerate(_wrap(d, DISCLAIMER, foot, w - 2 * m)[:2]):
        d.text((m, 562 + i * 24), ln, fill=INK, font=foot)
    return img


def write_png(r: Result, path: Path) -> None:
    draw_card(r).save(path, "PNG")


def _filled(daily: dict[str, int]) -> list[int]:
    """Daily counts from the first to the last day, with zero for quiet days."""
    first = dt.date.fromisoformat(min(daily))
    days = (dt.date.fromisoformat(max(daily)) - first).days + 1
    return [daily.get((first + dt.timedelta(days=i)).isoformat(), 0) for i in range(days)]


def _svg_bars(daily: dict[str, int]) -> str:
    if not daily:
        return "<p>No daily star data.</p>"
    first = dt.date.fromisoformat(min(daily))
    vals = _filled(daily)
    peak = max(vals) or 1
    w, h = 1000, 200
    bw = w / len(vals)
    bars = "".join(
        f'<rect x="{i * bw:.2f}" y="{h - v / peak * h:.2f}" width="{max(bw, 1):.2f}" height="{v / peak * h:.2f}"/>'
        for i, v in enumerate(vals) if v
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Stars per day">'
        f'<g fill="#4670c8">{bars}</g></svg>'
        f"<p class=small>{html.escape(first.isoformat())} to {html.escape(max(daily))}, peak {peak} per day</p>"
    )


def write_html(r: Result, path: Path) -> None:
    e = html.escape
    rows = "".join(
        f"<tr><td>{_mark(s)}</td><td>{e(s.title)}</td><td>{e(s.value)}</td><td>{e(s.detail)}</td></tr>"
        for s in r.signals
    )
    notes = "".join(f"<li>{e(n)}</li>" for n in [*r.notes, *NOTES])
    head = "".join(f"<li>{e(x)}</li>" for x in header_lines(r))
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>StarAutopsy: {e(r.repo)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#222}}
table{{border-collapse:collapse;width:100%}}td,th{{border:solid #ddd;border-width:0 0 1px;padding:6px;text-align:left;vertical-align:top}}
.small{{color:#666;font-size:.9em}}footer{{margin-top:2em;color:#555}}</style></head><body>
<h1>StarAutopsy: {e(r.repo)}</h1>
<h2>{r.flagged} of {r.computed} computed signals raised (5 checked)</h2>
<ul>{head}</ul>
<table><tr><th></th><th>Signal</th><th>Value</th><th>Detail</th></tr>{rows}</table>
<h3>Stars per day (archive, all accounts)</h3>{_svg_bars(r.daily)}
<h3>Notes</h3><ul>{notes}</ul>
<p class=small>Generated {e(r.generated)}</p>
<footer>{e(DISCLAIMER)}</footer>
</body></html>
"""
    path.write_text(doc, encoding="utf-8")


def write_outputs(r: Result, out_dir: Path) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = r.repo.replace("/", "-")
    txt, png, htm = out_dir / f"{stem}.txt", out_dir / f"{stem}.png", out_dir / f"{stem}.html"
    txt.write_text(render_text(r) + "\n", encoding="utf-8")
    write_png(r, png)
    write_html(r, htm)
    return [txt, png, htm]
