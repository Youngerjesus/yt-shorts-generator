"""Text previews and verification of earlier SVG card runs."""

from html import escape
from pathlib import Path
from ..subtitles import split_narration_to_subtitles
from xml.etree import ElementTree

from ..contract import Shorts, read

# Sky, distant hills, foreground, sun, reflection.
PALETTES = (
    ("#a2d5e3", "#528e97", "#123f48", "#fff1ad", "#a1dddd"),
    ("#ffceb0", "#cd796f", "#552942", "#fff0bc", "#ffaf84"),
    ("#b4b9ec", "#757bc0", "#252950", "#fff5ce", "#92afe9"),
)


def card(title: str, lines: list[str], index: int, total: int) -> str:
    sky, ridge, hill, sun, water = PALETTES[(index - 1) % len(PALETTES)]
    center = (320, 540, 760)[(index - 1) % 3]
    captions = "".join(
        f'<text x="86" y="{1330 + 110 * i}">{escape(line)}</text>'
        for i, line in enumerate(lines)
    )
    header = title if len(title) <= 18 else title[:17] + "…"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1920"
 viewBox="0 0 1080 1920" font-family="system-ui, sans-serif">
 <title>{escape(title)} · {index}/{total}</title>
 <defs>
  <linearGradient id="sky" x2="0" y2="1">
   <stop stop-color="{sky}"/><stop offset="1" stop-color="{sun}"/>
  </linearGradient>
 </defs>
 <path fill="{hill}" d="M0 0h1080v1920H0z"/>
 <path fill="url(#sky)" d="M0 0h1080v1030H0z"/>
 <circle cx="{center}" cy="596" r="174" fill="{sun}"/>
 <g fill="none" stroke="{hill}" stroke-width="8" stroke-linecap="round">
  <path d="M550 378q34 -6 51 20q14 -35 51 -38M690 328q20 -4 34 12q8 -19 32 -24"/>
 </g>
 <path fill="{ridge}" d="M0 606Q132 562 382 784T792 725Q950 585 1080 715V1040H0Z"/>
 <path fill="{water}" d="M0 898h1080v240H0z"/>
 <path fill="{hill}" d="M0 765Q120 776 205 850T498 919Q305 946 0 945Z
 M1080 774Q994 870 726 931Q978 963 1080 961Z
 M0 961Q205 950 455 1011T1080 966V1160H0Z"/>
 <path fill="none" stroke="{sun}" stroke-linecap="round" stroke-width="9"
 d="M530 928h144m-218 24h110m34 0h60m-169 25h196"/>
 <g fill="{hill}" font-size="40" font-weight="650">
  <text x="86" y="135">{escape(header)}</text>
 </g>
 <rect x="86" y="1175" width="78" height="12" rx="6" fill="{sky}"/>
 <g fill="#fffdf5" font-size="78" font-weight="750">{captions}</g>
 <g fill="{sky}" font-size="38" font-weight="600">
  <text x="86" y="1750">{index:02d} / {total:02d}</text>
 </g>
 <rect x="340" y="1730" width="650" height="7" rx="3" fill="{sky}" opacity=".28"/>
 <rect x="340" y="1730" width="{650 * index / total:.2f}" height="7" rx="3" fill="{sky}"/>
</svg>"""


def split_cards(sentences: list[str]) -> list[list[str]]:
    slides = []
    for text in sentences:
        lines = split_narration_to_subtitles(text)
        slides.extend(lines[n : n + 3] for n in range(0, len(lines), 3))
    if not slides:
        raise ValueError("Empty story")
    return slides


def preview(shorts: Shorts) -> str:
    if all(clip.image is None for clip in shorts.clips):
        title = escape(shorts.title)
        rows = "".join(
            f"<li><span>{index:02d}</span><div>{'<br>'.join(map(escape, clip.subtitles))}</div></li>"
            for index, clip in enumerate(shorts.clips, 1)
        )
        return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
body{{margin:4rem auto;padding:0 5vw 8vh;max-width:820px;background:#f6f6f1;color:#183735;font:16px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}}
a,span{{color:#096d61}}h1{{letter-spacing:-.045em;line-height:1.25}}
ol{{padding:0;border-radius:14px;background:#fff;border:1px solid #d6e2da}}
li{{list-style:none;display:flex;gap:2rem;padding:20px 24px;font-size:1.2rem}}
li+li{{border-top:1px solid #d6e2da}}span{{font-weight:650;font-variant-numeric:tabular-nums}}
</style>
<nav><a href="process.html">제작 과정</a>　<a href="shorts.json">JSON 보기</a></nav>
<h1>{title}</h1><p>자막 클립 {len(shorts.clips)}개 · 이미지 생성 SKIP</p>
<ol>{rows}</ol></html>"""
    images = "".join(
        f'<img src="{clip.image}.svg" alt="{escape(" ".join(clip.subtitles))}">'
        for clip in shorts.clips
    )
    title = escape(shorts.title)
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
body{{font:16px system-ui,sans-serif;color:#193438;background:#f8f7f1;margin:5vw auto;padding:0 5vw;max-width:1180px}}
header{{display:flex;flex-wrap:wrap;align-items:baseline;margin-bottom:1em;justify-content:space-between;gap:1em}}
h1{{font-size:clamp(24px,4vw,42px);letter-spacing:-.045em;overflow-wrap:anywhere}}
a{{color:inherit;white-space:nowrap}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr));gap:24px}}
img{{display:block;width:100%;max-width:460px;border-radius:12px}}
</style><header><h1>{title}</h1><nav><a href="process.html">제작 과정</a>　<a href="shorts.json">JSON 보기</a></nav></header>
<main>{images}</main></html>"""


def verify_output(folder: Path) -> Shorts:
    shorts = read(folder / "shorts.json")
    if (folder / "index.html").read_text(encoding="utf-8") != preview(shorts):
        raise ValueError("Preview does not match the story")
    if all(clip.image is None for clip in shorts.clips):
        if any(folder.glob("*.svg")):
            raise ValueError("Unexpected image in text-only output")
        return shorts
    for i, clip in enumerate(shorts.clips, 1):
        if clip.image != f"clip-{i:03d}":
            raise ValueError("Missing or unordered image reference")
        svg = (folder / f"{clip.image}.svg").read_text(encoding="utf-8")
        ElementTree.fromstring(svg)
        if svg != card(shorts.title, list(clip.subtitles), i, len(shorts.clips)):
            raise ValueError("Card does not match the story")
    return shorts
