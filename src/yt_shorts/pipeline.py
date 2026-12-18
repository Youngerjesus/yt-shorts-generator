"""Shared text stages for the single-post, scheduled and manual workflows."""

import json
import re
import unicodedata
from pathlib import Path

from .contract import Clip, Shorts
from .operations.cards import split_cards
from .operations.progress import PublicError, emit
from .subtitles import sentences


def clean(value):
    text = (
        unicodedata.normalize("NFC", value).replace("\u200b", "").replace("\ufeff", "")
    )
    return "\n".join(" ".join(row.split()) for row in text.splitlines() if row.strip())


class Generator:
    def __init__(self, language=None):
        self.language = language

    def preprocess_stories(self, data):
        emit("        ↳ 텍스트 전용 · 외부 이미지 다운로드 및 이미지 설명 호출 생략")
        return {
            "title": " ".join(clean(data["title"]).split()),
            "text": clean(data["text"]),
        }

    def identify_stories(self, data):
        title, text = data["title"], data["text"]
        parts = sentences(text)
        emit(f"        ↳ 본문 분리 · {len(parts)}문장")
        if self.language:
            decision = self.language.classify(title, text).model_dump()
        else:
            notice = bool(re.match(r"^\s*\[?(?:광고|공지)(?:\]|\s|:|$)", title))
            decision = {
                "is_story": bool(parts) and not notice,
                "story_type": "안내"
                if notice
                else ("대화" if re.search('[“「"]', text) else "서술"),
                "reason": "제목 표지와 본문 형식 확인",
            }
        if not decision["is_story"]:
            return None
        return {"title": title, "sentences": parts, "classification": decision}

    def assess_stories(self, data):
        parts = data["sentences"]
        if self.language:
            result = self.language.assess(" ".join(parts)).model_dump()
        else:
            valid = bool(data["title"] and any(c.isalnum() for s in parts for c in s))
            score = (
                1
                + int(valid)
                + int(len(parts) > 1)
                + int(len(set(parts)) == len(parts))
                + int(any(s.endswith((".", "!", "?")) for s in parts))
            )
            result = {
                "eligible": valid,
                "score": score,
                "reason": "제목과 본문 유무, 문장 수·중복·종결 부호 확인",
            }
        emit(
            f"        ↳ 적합도 {result['score']}/5 · 제작 {'적합' if result['eligible'] else '부적합'}"
        )
        return {**data, "assessment": result, "valid": result["eligible"]}

    def finalize_stories(self, data):
        return {**data, "sentence_count": len(data["sentences"])}

    def filter_stories(self, data):
        return data if data["valid"] and data["sentence_count"] else None

    def create_scripts(self, data):
        if self.language:
            return self.language.script(" ".join(data["sentences"]))
        return {"title": data["title"], "script": data["sentences"]}

    def optimize_story(self, data):
        if self.language:
            script = [self.language.revise(" ".join(data["script"]))]
        else:
            script = [
                re.sub(r"\s+([,!?。！？])", r"\1", clean(line))
                for line in data["script"]
            ]
        return {"title": data["title"], "script": script}

    def create_scenes(self, data):
        if self.language:
            scenes, groups = self.language.clips(" ".join(data["script"]))
        else:
            scenes = data["script"]
            groups = [[s] for s in scenes]
        slides, mapping = [], []
        for index, group in enumerate(groups):
            for clip_index, text in enumerate(group):
                cards = split_cards([text])
                slides.extend(cards)
                mapping.extend(
                    [{"scene": index + 1, "clip": clip_index + 1} for _ in cards]
                )
        return {
            "title": data["title"],
            "scenes": scenes,
            "narrations": groups,
            "slides": slides,
            "mapping": mapping,
        }

    def create_assets(self, data):
        shorts = Shorts(
            data["title"], tuple(Clip(tuple(lines), None) for lines in data["slides"])
        )
        return json.loads(shorts.to_json())

    def process(self, stage, data):
        from .operations.workers import PREPROCESS, TEXT_PRODUCTION

        if stage not in (*PREPROCESS, "filter_stories", *TEXT_PRODUCTION):
            raise ValueError("Unknown text stage")
        return getattr(self, stage)(data)

    def generate(self, source: Path) -> Shorts:
        from .operations.simple import Simple
        from .operations.workers import PREPROCESS, TEXT_PRODUCTION
        from .operations.store import Store
        from tempfile import TemporaryDirectory
        from .contract import parse

        with TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "queue.db")
            provider = Simple(source, Path(tmp), language=self.language)
            with provider.sources() as crawler:
                if crawler.collect(store, "local", 1)["count"] != 1:
                    raise ValueError("Expected one post")
            data = store.snapshot("run_crawler")
            for stage in (*PREPROCESS, "filter_stories", *TEXT_PRODUCTION):
                data = self.process(stage, data)
                if data is None:
                    raise PublicError("제작 대상에서 제외됐습니다.")
            return parse(data)


def import_assets(source: Path) -> Shorts:
    """Expose stable image names only. Addresses stay in the local source."""
    from .contract import parse

    data = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("clips"), list):
        raise ValueError("Missing clips")
    clips = []
    for i, row in enumerate(data["clips"], 1):
        if (
            not isinstance(row, dict)
            or "subtitles" not in row
            or "images_urls" not in row
        ):
            raise ValueError("Expected asset clips")
        urls = row["images_urls"]
        if not isinstance(urls, list) or not all(
            isinstance(u, str) and u.strip() for u in urls
        ):
            raise ValueError("Invalid images")
        clips.append(
            {"subtitles": row["subtitles"], "image": f"clip-{i:03d}" if urls else None}
        )
    return parse({"title": data.get("title", "쇼츠"), "clips": clips})
