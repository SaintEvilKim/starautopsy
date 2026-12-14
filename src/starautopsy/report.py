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
    "These are statistical signals, not a verdict. "
    "Do not use this result to accuse or blame anyone."
)
ARCHIVE_NOTE = (
    "Archive coverage varies over time and star removals are not recorded, "
    "so archive counts differ from the current star count."
)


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
        f"Data as of: {as_of}" + (f" | range: {r.period}" if r.period else ""),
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
    for n in [*r.notes, ARCHIVE_NOTE]:
        out.append(f"Note: {n}")
    out.append(f"Generated {r.generated}")
    out.append(DISCLAIMER)
    return "\n".join(out)


def _font(size: int, bold: bool = False):
    for name in (("arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("arial.ttf", "DejaVuSans.ttf")):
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


def write_png(r: Result, path: Path) -> None:
    w, h = 1200, 630
    img = Image.new("RGB", (w, h), (250, 250, 250))
    d = ImageDraw.Draw(img)
    d.text((48, 36), _fit(d, f"StarAutopsy: {r.repo}", _font(44, True), w - 96), fill=(20, 20, 20), font=_font(44, True))
    big = f"{r.flagged} of {r.computed} computed signals raised"
    d.text((48, 104), big, fill=(180, 60, 30) if r.flagged else (40, 110, 60), font=_font(34, True))
    y = 162
    small = _font(20)
    for line in header_lines(r):
        d.text((48, y), _fit(d, line, small, w - 96), fill=(60, 60, 60), font=small)
        y += 28
    y += 8
    for s in r.signals:
        d.text((48, y), _fit(d, f"{_mark(s)} {s.title}: {s.value}", small, w - 96), fill=(30, 30, 30), font=small)
        y += 28
    # daily stars sparkline
    if r.daily:
        top, bottom, left, right = y + 10, h - 60, 48, w - 48
        vals = _filled(r.daily)
        peak = max(vals) or 1
        step = (right - left) / max(1, len(vals) - 1)
        pts = [(left + i * step, bottom - (v / peak) * (bottom - top)) for i, v in enumerate(vals)]
        if len(pts) == 1:
            pts.append((right, pts[0][1]))
        d.line(pts, fill=(70, 110, 200), width=2)
    d.text((48, h - 40), _fit(d, DISCLAIMER, _font(18), w - 96), fill=(90, 90, 90), font=_font(18))
    img.save(path, "PNG")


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
    notes = "".join(f"<li>{e(n)}</li>" for n in [*r.notes, ARCHIVE_NOTE])
    head = "".join(f"<li>{e(x)}</li>" for x in header_lines(r))
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>StarAutopsy: {e(r.repo)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#222}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #ddd;padding:6px;text-align:left;vertical-align:top}}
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
