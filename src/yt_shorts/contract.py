"""Validate the public handoff. Never serialize arbitrary source metadata."""

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Clip:
    subtitles: tuple[str, ...]
    image: str | None


@dataclass(frozen=True)
class Shorts:
    title: str
    clips: tuple[Clip, ...]

    def to_json(self) -> str:
        data = json.dumps(asdict(self), ensure_ascii=False, indent=2)
        parse(json.loads(data))
        return data


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _clip(row: object) -> Clip:
    if not isinstance(row, dict) or row.keys() != {"subtitles", "image"}:
        raise ValueError("각 클립에는 subtitles와 image만 필요합니다.")
    lines = row["subtitles"]
    if not isinstance(lines, list) or not lines or not all(map(_text, lines)):
        raise ValueError("subtitles에는 빈 값이 없는 문자열 배열이 필요합니다.")
    image = row["image"]
    if image is not None and not (
        isinstance(image, str) and re.fullmatch(r"[A-Za-z0-9_-]+", image)
    ):
        raise ValueError("image에는 이미지 이름 또는 null을 사용하세요.")
    return Clip(tuple(lines), image)


def parse(data: object) -> Shorts:
    if not isinstance(data, dict) or data.keys() != {"title", "clips"}:
        raise ValueError("작업 파일에는 title과 clips만 필요합니다.")
    if not _text(data["title"]):
        raise ValueError("제목이 필요합니다.")
    rows = data["clips"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("클립이 한 개 이상 필요합니다.")
    return Shorts(data["title"], tuple(_clip(row) for row in rows))


def read(path: Path) -> Shorts:
    return parse(json.loads(path.read_text(encoding="utf-8-sig")))
