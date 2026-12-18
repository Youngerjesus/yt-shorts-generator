"""Offline, deterministic Airflow provider. No external services or model calls."""

import json
import os
import re
from contextlib import contextmanager
from hashlib import sha256
from html import escape
from pathlib import Path

from ..contract import Clip, Shorts, parse
from .cards import card, preview, split_cards, verify_output
from .crawlers import CrawlerDispatcher, Source
from .store import Store
from .workers import PREPROCESS, PRODUCTION, Provider, execute


class Simple(Provider):
    def __init__(self, source: Path, folder: Path):
        self.source = source
        self.folder = folder

    @contextmanager
    def sources(self):
        content = self.source.read_text(encoding="utf-8-sig")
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
        dispatcher = CrawlerDispatcher()
        dispatcher.register(
            "local", Source("https://local.invalid/", lambda _: content)
        )
        yield dispatcher

    def process(self, stage, data, key):
        title = data["title"]
        if stage == "preprocess_stories":
            return {"title": " ".join(title.split()), "text": data["text"].strip()}
        if stage == "identify_stories":
            parts = re.split(r"(?<=[.!?。！？])\s+|[\r\n]+", data["text"])
            return {
                "title": title,
                "sentences": [s.strip() for s in parts if s.strip()],
            }
        if stage == "assess_stories":
            return {**data, "valid": bool(title and data["sentences"])}
        if stage == "finalize_stories":
            return {**data, "sentence_count": len(data["sentences"])}
        if stage == "filter_stories":
            return data if data["valid"] and data["sentence_count"] else None
        if stage == "create_scripts":
            return {"title": title, "script": data["sentences"]}
        if stage == "optimize_story":
            return {
                "title": title,
                "script": [" ".join(s.split()) for s in data["script"]],
            }
        if stage == "create_scenes":
            return {"title": title, "slides": split_cards(data["script"])}
        if stage == "create_images":
            slides = data["slides"]
            self.folder.mkdir(parents=True, exist_ok=True)
            clips = []
            for i, lines in enumerate(slides, 1):
                image = f"clip-{i:03d}"
                svg = card(title, lines, i, len(slides))
                (self.folder / f"{image}.svg").write_text(svg, encoding="utf-8")
                clips.append(Clip(tuple(lines), image))
            return json.loads(Shorts(title, tuple(clips)).to_json())
        if stage == "create_assets":
            shorts = parse(data)
            (self.folder / "shorts.json").write_text(
                shorts.to_json() + "\n", encoding="utf-8"
            )
            (self.folder / "index.html").write_text(preview(shorts), encoding="utf-8")
            verify_output(self.folder)
            return data
        raise NotImplementedError(stage)


def simple_paths(run_id):
    root = Path(os.environ.get("SHORTS_STATE_DIR", Path.home() / ".yt-shorts"))
    run = root / "simple" / sha256(run_id.encode()).hexdigest()[:24]
    return run / "state.sqlite3", run / "output"


def simple_task(ti, run_id, **context):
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
    summary = execute(
        store,
        Simple(source, folder),
        stream,
        stage,
        {"limit_page": 1, "batch_size": 1},
        expected=expected,
    )
    if summary.get("count", 1) != 1:
        raise ValueError(f"{stage} requires exactly one input story")
    if stage == "update_watermark":
        summary["clips"] = len(verify_output(folder).clips)
    return summary


RAW_STAGES = (
    "run_crawler",
    "get_high_watermark",
    "fetch_new_raw_stories",
    *PREPROCESS,
    "update_high_watermark",
)
STAGES = (*RAW_STAGES, "filter_stories", *PRODUCTION, "update_watermark")
