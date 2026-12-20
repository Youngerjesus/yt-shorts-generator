"""Persist completed text calls and bind each image verdict to one candidate."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from ..operations.language import Language, Output
from ..operations.progress import PublicError
from .curation import (
    Plan,
    Scene,
    Seed,
    Visual,
    SimilarityIndex,
    curate,
    digest,
    load_seeds,
    normalize,
)


class Annotation(Output):
    category: str
    visual: Visual


class Frame(Output):
    composition: str
    pose: str
    relation: str


class Draft(Output):
    item: Scene
    variant: int = Field(ge=1, le=3)
    parent: str | None
    writer: Literal["off", "openai", "manual", "simulation"]
    prompt: str

    def fingerprint(self):
        return digest(self.model_dump_json(exclude={"id"}))


class Candidate(Draft):
    id: str

    @model_validator(mode="after")
    def check(self):
        if self.item.split == "test" or self.id != self.fingerprint():
            raise ValueError("invalid candidate")
        return self


class Review(Output):
    id: str
    method: Literal["manual", "openai", "simulation"] = "manual"
    decision: Literal["accept", "reject", "revise"]
    image_id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    visible: list[bool] | None = None
    feedback: str | None = None
    replacement: str | None = None

    @model_validator(mode="after")
    def check(self):
        if self.decision == "revise" and not self.feedback:
            raise PublicError("수정 요청에는 --feedback이 필요합니다.")
        if self.decision != "revise" and self.replacement:
            raise PublicError("수정 요청에만 --replacement를 사용할 수 있습니다.")
        return self


def append(path, row):
    with path.open("a+b") as out:
        if out.tell():
            out.seek(-1, 2)
            if out.read(1) != b"\n":
                out.write(b"\n")
        out.write((row.model_dump_json() + "\n").encode())


def rows(path, schema):
    with path.open(encoding="utf-8") as data:
        for number, line in enumerate(data, 1):
            try:
                yield schema.model_validate_json(line)
            except ValueError:
                raise PublicError(
                    f"{path.name} {number}행의 형식 또는 후보 ID를 확인하세요."
                ) from None


def assess(source, output):
    """Annotate scenes independently. Resume only against the same source prefix."""
    if output.suffix.lower() != ".jsonl" or source.resolve() == output.resolve():
        raise PublicError("입력과 다른 JSONL 파일을 지정하세요.")
    seeds = load_seeds(source)
    if not seeds:
        raise PublicError("평가할 장면이 없습니다.")
    saved = list(rows(output, Seed)) if output.exists() else []
    if len(saved) > len(seeds):
        raise PublicError("기존 장면 평가 파일을 확인하세요.")
    for old, seed in zip(saved, seeds):
        if (
            not old.visual
            or old.model_dump(exclude={"category", "visual", "embedding"})
            != seed.model_dump(exclude={"category", "visual", "embedding"})
            or (seed.category != "기타" and seed.category != old.category)
            or (seed.visual and old != seed)
            or old.embedding != seed.embedding
        ):
            raise PublicError("기존 장면 평가와 입력이 다릅니다. 새 파일을 지정하세요.")
    output.parent.mkdir(parents=True, exist_ok=True)
    language = Language()
    for seed in seeds[len(saved) :]:
        if not seed.visual:
            result = language.ask(
                "장면 선별",
                "한 컷에 동시에 보일 수 있는지와 모순 여부를 판정하세요. single_frame은 한 컷에 표현 가능할 때, consistent는 모순이 없을 때 참입니다. 주체, 동작, 위치와 필수 시각 조건을 중복 없이 각각 기록하세요. 원문만으로 확인 가능한 조건이 없으면 checks를 비우세요. 유형은 정지, 동작, 접촉, 시선, 상호작용 중에서 고르세요.",
                {"scene": seed.scene, "details": seed.details},
                Annotation,
            )
            seed.visual = result.visual
            if seed.category == "기타":
                seed.category = result.category
        append(output, seed)
    return len(seeds) - len(saved)


class Run:
    def __init__(self, folder: Path):
        self.folder = folder
        self.plan = Plan.model_validate_json((folder / "plan.json").read_bytes())
        self.candidates = {}
        self.originals = set()
        self.children = set()
        self.reviews = {}
        self.images = set()
        self.simulated = False
        for review in rows(folder / "reviews.jsonl", Review):
            self.register(review)
        items = {item.scene: item for item in self.plan.scenes}
        for row in rows(folder / "candidates.jsonl", Candidate):
            if row.id in self.candidates or items.get(row.item.scene) != row.item:
                raise PublicError("합성 계획과 후보 목록이 일치하지 않습니다.")
            if row.parent:
                parent = self.candidates.get(row.parent)
                review = self.reviews.get(row.parent)
                if (
                    not parent
                    or parent.item != row.item
                    or parent.variant != row.variant
                    or not review
                    or review.decision != "revise"
                    or row.parent in self.children
                ):
                    raise PublicError("수정 후보의 원본과 검토 기록을 확인하세요.")
                self.children.add(row.parent)
            else:
                key = (row.item.scene, row.variant)
                if (
                    key in self.originals
                    or row.variant > self.plan.variants
                    or row.writer != self.plan.llm
                ):
                    raise PublicError("초기 후보가 중복되거나 합성 계획과 다릅니다.")
                self.originals.add(key)
            if row.parent and (row.writer == "simulation") != self.simulated:
                raise PublicError("모의 수정본과 실제 작업을 분리하세요.")
            self.candidates[row.id] = row
        if self.reviews.keys() - self.candidates.keys():
            raise PublicError("검토 기록에 알 수 없는 후보 ID가 있습니다.")
        for review in self.reviews.values():
            self.check_evidence(review)

    def check_evidence(self, review):
        if review.method != "manual":
            scene = self.candidates[review.id].item.scene
            if (
                not review.visible
                or len(review.visible) != len(self.plan.checks.get(scene, []))
                or (review.decision == "accept" and not all(review.visible))
            ):
                raise PublicError("그림의 관찰 조건별 판정 기록을 확인하세요.")

    def register(self, review):
        if review.id in self.reviews:
            raise PublicError("한 후보에 검토 결과를 두 번 등록할 수 없습니다.")

        if review.image_id in self.images:
            raise PublicError("다른 후보가 이미 사용한 이미지 식별자입니다.")
        simulated = review.method == "simulation"
        if self.reviews and simulated != self.simulated:
            raise PublicError("모의 판정은 별도 작업 폴더에서 실행하세요.")
        self.simulated = simulated
        self.images.add(review.image_id)
        self.reviews[review.id] = review

    def review(self, decision):
        if decision.id not in self.candidates:
            raise PublicError("후보 ID를 확인하세요.")
        self.check_evidence(decision)
        self.register(decision)
        append(self.folder / "reviews.jsonl", decision)

    def generate(self, item, variant, language, previous=None):
        framing = (
            "눈높이에서 본 중간 거리",
            "옆에서 본 근접 구도",
            "비스듬히 위에서 본 넓은 구도",
        )[variant - 1]
        data = {"scene": item.scene, "details": item.details, "composition": framing}
        if item.scene in self.plan.checks:
            data["checks"] = self.plan.checks[item.scene]
        parent = previous.id if previous else None
        review = self.reviews.get(parent)
        if review and review.replacement:
            writer = "simulation" if review.method == "simulation" else "manual"
            text = review.replacement
        elif language:
            if not self.plan.checks.get(item.scene):
                raise PublicError(
                    "유료 요청 전 assess로 장면을 평가해 새 작업을 만드세요."
                )
            if previous:
                data.update(previous=previous.prompt, feedback=review.feedback)
            frame = language.ask(
                "장면 묘사",
                "장면을 세로 삽화 한 컷으로 묘사하세요. 구도, 보이는 자세, 대상 사이의 위치나 접촉을 각각 한 문장으로 쓰세요. 이전 결과와 의견이 있으면 문제를 고쳐 최종 묘사만 쓰세요.",
                data,
                Frame,
            )
            writer = "openai"
            text = f"{frame.composition} {frame.pose} {frame.relation}"
        else:
            writer = "off"
            text = f"세로 화면, {framing}. {item.scene}"
            if item.details:
                text += " " + item.details
        if not any(c.isalnum() for c in text) or re.search(r"https?://", text, re.I):
            raise PublicError("묘사에 내용이 없거나 링크가 포함돼 있습니다.")
        if previous and normalize(text) == normalize(previous.prompt):
            raise PublicError(
                "수정문이 이전과 같습니다. 검토 파일의 replacement를 확인하세요."
            )
        draft = Draft(
            item=item, variant=variant, parent=parent, writer=writer, prompt=text
        )
        row = Candidate(**draft.model_dump(), id=draft.fingerprint())
        append(self.folder / "candidates.jsonl", row)
        self.candidates[row.id] = row
        if parent:
            self.children.add(parent)
        else:
            self.originals.add((item.scene, variant))

        return row

    def refine(self, llm):
        requests = [
            r
            for r in self.reviews.values()
            if r.method == "manual"
            and r.decision == "revise"
            and r.id not in self.children
        ]
        if not requests:
            return 0
        if llm == "off" and any(not r.replacement for r in requests):
            raise PublicError(
                "오프라인 수정에는 reviews.jsonl의 replacement에 새 묘사를 입력하세요."
            )
        language = Language() if llm == "openai" else None
        for review in requests:
            previous = self.candidates[review.id]
            self.generate(previous.item, previous.variant, language, previous)
        return len(requests)


def prepare(source, folder, variants, llm, limit=None):
    plan = curate(load_seeds(source), variants, llm, limit)
    if not folder.exists():
        folder.mkdir(mode=0o700, parents=True)
        (folder / "plan.json").write_text(
            plan.model_dump_json(indent=2), encoding="utf-8"
        )
        (folder / "reviews.jsonl").touch()
        (folder / "candidates.jsonl").touch()
    run = Run(folder)
    if plan != run.plan:
        raise PublicError(
            "기존 계획과 입력 또는 옵션이 다릅니다. 새 작업 폴더를 지정하세요."
        )
    language = Language() if llm == "openai" else None
    count = 0
    for item in plan.scenes:
        if item.split == "test":
            continue
        for variant in range(1, variants + 1):
            if (item.scene, variant) not in run.originals:
                run.generate(item, variant, language)
                count += 1
    return count


def write_rows(path, data):
    with path.open("x", encoding="utf-8") as stream:
        for row in data:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def export(run, out):
    if out.exists():
        raise PublicError("내보내기에는 새 폴더를 지정하세요.")
    splits = {"train": [], "validation": []}
    lineage = []
    excluded = []
    accepted = [
        run.candidates[r.id] for r in run.reviews.values() if r.decision == "accept"
    ]
    if not accepted:
        raise PublicError("이미지 일치를 확인해 채택한 후보가 없습니다.")
    seen = set()
    index = SimilarityIndex()
    prompts = set()
    for row in sorted(
        accepted, key=lambda r: (r.item.split != "validation", r.variant, r.id)
    ):
        item = row.item
        if item.scene in seen:
            excluded.append({"id": row.id, "reason": "same_scene"})
            continue
        key = normalize(row.prompt)
        if key in prompts or index.add(row.id, key, only_unique=True):
            excluded.append({"id": row.id, "reason": "similar_prompt"})
            continue
        prompts.add(key)
        seen.add(item.scene)
        target = splits[item.split]
        target.append(
            {
                "messages": [
                    {"role": "user", "content": item.scene},
                    {"role": "assistant", "content": row.prompt},
                ]
            }
        )
        lineage.append(
            {
                "id": row.id,
                "split": item.split,
                "line": len(target),
                "group": item.group,
                "category": item.category,
                "image_id": run.reviews[row.id].image_id,
                "method": run.reviews[row.id].method,
            }
        )
    if not splits["train"]:
        raise PublicError(
            "중복 제거 후 학습용 채택 건수가 0입니다. train 장면을 검토하세요."
        )
    test = [
        {"group": s.group, "scene": s.scene}
        for s in run.plan.scenes
        if s.split == "test"
    ]
    report = {
        **run.plan.counts,
        "scenes": Counter(s.split for s in run.plan.scenes),
        "categories": Counter(s.category for s in run.plan.scenes),
        "scene_exclusions": Counter(row["reason"] for row in run.plan.excluded),
        "eligible_by_difficulty": Counter(
            run.plan.difficulty.get(s.scene, "unrated")
            for s in run.plan.scenes
            if s.split != "test"
        ),
        "exported_by_difficulty": Counter(
            run.plan.difficulty.get(run.candidates[r["id"]].item.scene, "unrated")
            for r in lineage
        ),
        "simulation": run.simulated,
        "candidates": len(run.candidates),
        "pending": len(run.candidates) - len(run.reviews),
        "decisions": Counter(r.decision for r in run.reviews.values()),
        "excluded": excluded,
        "exported": {key: len(rows) for key, rows in splits.items()},
        "exported_categories": Counter(r["category"] for r in lineage),
    }
    out.mkdir(mode=0o700, parents=True)
    for name, data in {**splits, "test": test, "lineage": lineage}.items():
        prefix = "preview-" if run.simulated else ""
        write_rows(out / f"{prefix}{name}.jsonl", data)
    (out / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return report
