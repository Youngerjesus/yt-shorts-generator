"""One local input with optional model-based text stages."""

import json
import os
import re
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
from html import escape
from pathlib import Path
from time import perf_counter

from ..contract import Clip, Shorts
from .cards import preview, split_cards, verify_output
from .crawlers import CrawlerDispatcher, Source
from .language import Language
from .progress import PublicError, emit, event
from .report import record_step, write_report
from .store import Store
from .workers import PREPROCESS, PRODUCTION, Provider, execute


class Simple(Provider):
    def __init__(self, source: Path, folder: Path):
        self.source = source
        self.folder = folder
        self.collection = {}
        mode = os.environ.get("SHORTS_LLM", "off")
        if mode not in {"off", "openai"}:
            raise PublicError("지원하지 않는 모델 설정입니다.")
        self.language = Language() if mode == "openai" else None

    def accept(self, data):
        length = len("".join(data["text"].split()))
        minimum = int(os.environ.get("SHORTS_MIN_CHARS", "1"))
        self.collection.update(length=length, minimum=minimum)
        emit(f"        ↳ 본문 {length}자(공백 제외) · 최소 {minimum}자")
        if length < minimum:
            raise PublicError("본문이 설정한 최소 길이에 미달해 선별에서 제외됐습니다.")
        if self.language and not self.language.screen(data["title"]).keep:
            raise PublicError("제목 선별에서 제외되어 제작을 중단했습니다.")
        return True

    @contextmanager
    def sources(self):
        content = self.source.read_text(encoding="utf-8-sig")
        self.collection = {
            "format": self.source.suffix.lower()[1:],
            "characters": len(content),
        }
        if self.source.suffix.lower() == ".txt":
            title, _, body = content.strip().partition("\n")
            if not title.strip() or not body.strip():
                raise ValueError("A title and a body are required")
            content = (
                f'<article><a href="/item">{escape(title)}</a>'
                f'<div itemprop="articleBody">{escape(body)}</div></article>'
            )
        elif self.source.suffix.lower() != ".html":
            raise ValueError("Expected .txt or .html")
        emit(
            f"        ↳ 로컬 {self.collection['format'].upper()} 읽기 · 제목·본문 추출 및 중복 확인"
        )
        if self.source.suffix.lower() == ".html":
            from bs4 import BeautifulSoup

            if len(BeautifulSoup(content, "html.parser").select("article")) != 1:
                raise PublicError("HTML에는 게시물 한 건만 넣어 주세요.")
        dispatcher = CrawlerDispatcher(accept=self.accept)
        dispatcher.register(
            "local", Source("https://local.invalid/", lambda _: content)
        )
        yield dispatcher
        self.collection.update(asdict(dispatcher.stats))
        emit(
            f"        ↳ 게시물 {dispatcher.stats.articles}건 · 본문 요소 {dispatcher.stats.removed_elements}개 제거"
            f" · 이미지 {dispatcher.stats.images}개"
        )

    def process(self, stage, data, key):
        title = data["title"]
        if stage == "preprocess_stories":
            emit(
                "        ↳ 텍스트 전용 · 외부 이미지 다운로드 및 이미지 설명 호출 생략"
            )
            return {
                "title": " ".join(title.split()),
                "text": "\n".join(
                    " ".join(line.split())
                    for line in data["text"].splitlines()
                    if line.strip()
                ),
            }
        if stage == "identify_stories":
            parts = re.split(r"(?<=[.!?。！？])\s+|[\r\n]+", data["text"])
            result = {
                "title": title,
                "sentences": [s.strip() for s in parts if s.strip()],
            }
            emit(f"        ↳ 본문 분리 · {len(result['sentences'])}문장")
            if self.language:
                decision = self.language.classify(title, data["text"])
                if not decision.is_story:
                    raise PublicError(
                        "이야기로 분류되지 않아 평가와 제작을 중단했습니다."
                    )
                result["classification"] = decision.model_dump()
            return result
        if stage == "assess_stories":
            if self.language:
                assessment = self.language.assess(" ".join(data["sentences"]))
                emit(
                    f"        ↳ 적합도 {assessment.score}/5 · 제작 {'적합' if assessment.eligible else '부적합'}"
                )
                return {
                    **data,
                    "assessment": assessment.model_dump(),
                    "valid": assessment.eligible,
                }
            return {**data, "valid": bool(title and data["sentences"])}
        if stage == "finalize_stories":
            return {**data, "sentence_count": len(data["sentences"])}
        if stage == "filter_stories":
            return data if data["valid"] and data["sentence_count"] else None
        if stage == "create_scripts":
            if self.language:
                return self.language.script(" ".join(data["sentences"]))
            return {"title": title, "script": data["sentences"]}
        if stage == "optimize_story":
            if self.language:
                return {
                    "title": title,
                    "script": [self.language.revise(" ".join(data["script"]))],
                }
            return {
                "title": title,
                "script": [" ".join(s.split()) for s in data["script"]],
            }
        if stage == "create_scenes":
            lines = (
                self.language.clips(" ".join(data["script"]))
                if self.language
                else data["script"]
            )
            return {"title": title, "slides": split_cards(lines)}
        if stage == "create_assets":
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            shorts = Shorts(
                title, tuple(Clip(tuple(lines), None) for lines in data["slides"])
            )
            serialized = shorts.to_json()
            (self.folder / "shorts.json").write_text(
                serialized + "\n", encoding="utf-8"
            )
            (self.folder / "index.html").write_text(preview(shorts), encoding="utf-8")
            verify_output(self.folder)
            return json.loads(serialized)
        raise NotImplementedError(stage)


def simple_paths(run_id):
    root = Path(os.environ.get("SHORTS_STATE_DIR", Path.home() / ".yt-shorts"))
    run = root / "simple" / sha256(run_id.encode()).hexdigest()[:24]
    return run / "state.sqlite3", run / "output"


def simple_task(ti, run_id, **context):
    stage = ti.task_id
    if stage == "create_images":
        from airflow.exceptions import AirflowSkipException

        db, _ = simple_paths(run_id)
        reason = record_step(Store(db), stage, {}, 0, None, skipped=True)
        event(stage, "SKIP", reason)
        raise AirflowSkipException(reason)
    event(stage, "시작")
    try:
        return _execute(ti, run_id)
    except PublicError as exc:
        event(stage, "중단", str(exc))
        raise
    except Exception as exc:
        event(stage, "실패", type(exc).__name__)
        raise RuntimeError(f"{stage} failed ({type(exc).__name__})") from None


def _execute(ti, run_id):
    source = Path(
        os.environ.get(
            "SHORTS_INPUT", Path(__file__).resolve().parents[3] / "examples/story.html"
        )
    )
    db, folder = simple_paths(run_id)
    store = Store(db)
    stage = ti.task_id
    expected = None
    if stage == "fetch_new_raw_stories":
        expected = ti.xcom_pull(task_ids="get_high_watermark")["position"]
    stream = "raw" if stage in RAW_STAGES else "ready"
    provider = Simple(source, folder)
    started = perf_counter()
    summary = execute(
        store,
        provider,
        stream,
        stage,
        {"limit_page": 1, "batch_size": 1},
        expected=expected,
        production=TEXT_PRODUCTION,
    )
    if summary.get("count", 1) != 1:
        if stage == "filter_stories":
            raise PublicError("제작 대상이 없어 종료합니다.")
        raise PublicError("처리할 게시물이 정확히 한 건이어야 합니다.")
    if stage == "update_watermark":
        summary["clips"] = len(verify_output(folder).clips)
    elapsed = perf_counter() - started
    details = record_step(store, stage, summary, elapsed, provider)
    if stage == STAGES[-1]:
        write_report(store, folder, STAGES)
    event(stage, "완료", f"{details} · {perf_counter() - started:.2f}초")
    return summary


TEXT_PRODUCTION = tuple(stage for stage in PRODUCTION if stage != "create_images")
RAW_STAGES = (
    "run_crawler",
    "get_high_watermark",
    "fetch_new_raw_stories",
    *PREPROCESS,
    "update_high_watermark",
)
STAGES = (*RAW_STAGES, "filter_stories", *PRODUCTION, "update_watermark")
