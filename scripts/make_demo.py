"""Build the README demo GIF, the demo card and the social preview from synthetic data.

Run from the repository root:  python scripts/make_demo.py
Everything shown comes from tests/fixtures/demo (synthetic repository example/demo-repo).
No network access, no token, no real accounts.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from conftest import FIX, FakeSession  # noqa: E402
from starautopsy import cli, report  # noqa: E402

ASSETS = ROOT / "assets"
WORK = ROOT / "tmp" / "demo_build"
LABEL = "synthetic demo data"
COMMAND = "starautopsy example/demo-repo --sample 120"


def run_demo() -> tuple[str, Path]:
    """Run the real CLI against the synthetic fixtures; return its terminal text and card path."""
    WORK.mkdir(parents=True, exist_ok=True)  # reruns overwrite the same files
    cli.get_token = lambda: "demo-placeholder-not-a-key"
    buf = io.StringIO()
    old = os.getcwd()
    os.chdir(WORK)  # relative paths keep local folders out of the printed text
    try:
        with contextlib.redirect_stdout(buf):
            code = cli.main(["example/demo-repo", "--sample", "120", "--out", "starautopsy-report",
                             "--cache-dir", "cache"], session=FakeSession(fix=FIX / "demo"))
    finally:
        os.chdir(old)
    if code != 0:
        raise SystemExit(f"demo run failed with exit code {code}")
    return buf.getvalue(), WORK / "starautopsy-report" / "example-demo-repo.png"


def mono(size: int):
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "cour.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


W, H = 1200, 675
BG, FG, DIM, BAR = (30, 33, 38), (222, 225, 230), (140, 147, 158), (48, 52, 59)


def terminal_frame(lines: list[str], font) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 34], fill=BAR)
    for i, c in enumerate(((120, 124, 132), (100, 104, 112), (80, 84, 92))):
        d.ellipse([16 + i * 22, 11, 28 + i * 22, 23], fill=c)
    d.text((W - 20 - d.textlength(LABEL, font=report._font(15)), 8), LABEL, fill=DIM, font=report._font(15))
    y = 48
    for ln in lines:
        d.text((20, y), ln, fill=FG if not ln.startswith("  ") else (200, 204, 210), font=font)
        y += 20
    return img


def card_frame(card: Path) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    c = Image.open(card).convert("RGB")
    img.paste(c, ((W - c.width) // 2, 8))
    d = ImageDraw.Draw(img)
    f = report._font(16)
    text = f"Card written by the run above ({LABEL})"
    d.text(((W - d.textlength(text, font=f)) // 2, H - 30), text, fill=DIM, font=f)
    return img


def make_gif(output: str, card: Path) -> Path:
    font = mono(16)
    body: list[str] = []
    for ln in output.rstrip().splitlines():
        body += textwrap.wrap(ln, 118, subsequent_indent="      ") or [""]
    frames, durations = [], []
    prompt = "$ "
    for i in range(0, len(COMMAND) + 1, 3):
        frames.append(terminal_frame([prompt + COMMAND[:i] + "_"], font))
        durations.append(70)
    frames.append(terminal_frame([prompt + COMMAND], font))
    durations.append(500)
    shown = [prompt + COMMAND]
    for ln in body[:30]:
        shown.append(ln)
        frames.append(terminal_frame(shown, font))
        durations.append(110)
    durations[-1] = 3200
    frames.append(card_frame(card))
    durations.append(4000)
    path = ASSETS / "demo.gif"
    pal = [f.convert("P", palette=Image.ADAPTIVE, colors=64) for f in frames]
    pal[0].save(path, save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True)
    return path


def make_social_preview(card: Path) -> Path:
    w, h = 1280, 640
    img = Image.new("RGB", (w, h), report.PAPER)
    d = ImageDraw.Draw(img)
    d.text((80, 96), "StarAutopsy", fill=report.INK, font=report._font(84, True))
    d.text((84, 212), "Five statistical signals about a GitHub repository's stars.", fill=report.MUTED,
           font=report._font(32))
    d.text((84, 258), "Signals, not verdicts. No account names are stored.", fill=report.MUTED, font=report._font(32))
    d.line([(84, 330), (w - 84, 330)], fill=report.RULE, width=2)
    y = 360
    for key in ("burst", "age", "empty", "cluster", "engage"):
        d.ellipse([84, y + 8, 100, y + 24], outline=report.ACCENT, width=3)
        d.text((118, y), report.CARD_TITLES[key], fill=report.INK, font=report._font(26))
        y += 44
    c = Image.open(card).convert("RGB")
    tw, th, tx, ty = 480, 252, w - 84 - 480, 352
    thumb = c.resize((tw, th), Image.LANCZOS)
    d.rectangle([tx - 2, ty - 2, tx + tw + 1, ty + th + 1], outline=report.RULE, width=2)
    img.paste(thumb, (tx, ty))
    d.text((tx, ty + th + 10), f"Card from {LABEL}", fill=report.FAINT, font=report._font(18))
    path = ASSETS / "social-preview.png"
    img.save(path, "PNG", optimize=True)
    return path


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    output, card = run_demo()
    shutil.copy(card, ASSETS / "demo-card.png")
    (WORK / "terminal.txt").write_text(output, encoding="utf-8")
    for p in (make_gif(output, card), ASSETS / "demo-card.png", make_social_preview(card)):
        print(f"{p.relative_to(ROOT)}  {p.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
