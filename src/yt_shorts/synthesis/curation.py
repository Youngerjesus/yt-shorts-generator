"""Group related source stories before drawing any training examples."""

import math
import re
import unicodedata
from collections import Counter, defaultdict, deque
from hashlib import blake2b, sha256
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter, model_validator

from ..contract import read
from ..operations.language import Output
from ..operations.progress import PublicError
from ..pipeline import Generator, clean


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def digest(text):
    return sha256(text.encode()).hexdigest()[:24]


class Visual(Output):
    single_frame: bool
    consistent: bool
    subject: str
    action: str
    space: str
    checks: list[str]

    def key(self):
        return (
            normalize(self.subject),
            normalize(self.action),
            normalize(self.space),
            tuple(sorted({normalize(x) for x in self.checks})),
        )

    def difficulty(self):
        n = len(self.key()[-1])
        return "simple" if n == 1 else "medium" if n == 2 else "complex"


class Seed(Output):
    story_id: str
    scene: str
    category: str = "기타"
    details: str | None = None
    visual: Visual | None = None
    embedding: list[float] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def check(self):
        self.scene = " ".join(clean(self.scene).split())
        if not any(c.isalnum() for c in self.scene) or re.search(
            r"https?://", self.scene, re.I
        ):
            raise ValueError("invalid scene")
        if self.embedding is not None:
            norm = math.hypot(*self.embedding)
            if not math.isfinite(norm) or norm == 0:
                raise ValueError("invalid vector")
            if not math.isclose(norm, 1.0, rel_tol=1e-14):
                self.embedding = [x / norm for x in self.embedding]
        return self


class Scene(Output):
    story_id: str
    scene: str
    category: str
    details: str | None
    group: str
    split: Literal["train", "validation", "test"]


class Plan(Output):
    scenes: list[Scene] = Field(min_length=1)
    counts: dict[str, int]
    checks: dict[str, list[str]] = Field(default_factory=dict)
    difficulty: dict[str, str] = Field(default_factory=dict)
    excluded: list[dict[str, str]] = Field(default_factory=list)
    limit: int | None = Field(default=None, ge=1)
    variants: int = Field(ge=1, le=3)
    llm: Literal["off", "openai"]


def load_seeds(source: Path):
    suffix = source.suffix.lower()
    if suffix in {".html", ".txt"}:
        shorts = Generator().generate(source)
    elif suffix == ".jsonl":
        return [
            Seed.model_validate_json(line)
            for line in source.read_text(encoding="utf-8-sig").splitlines()
        ]
    elif suffix == ".json":
        body = source.read_text(encoding="utf-8-sig")
        if body.lstrip().startswith("["):
            return TypeAdapter(list[Seed]).validate_json(body)
        shorts = read(source)
    else:
        raise PublicError(
            "장면 JSON·JSONL, 쇼츠 JSON 또는 게시물 TXT·HTML을 지정하세요."
        )
    return [Seed(story_id="single", scene=" ".join(c.subtitles)) for c in shorts.clips]


class SimilarityIndex:
    """MinHash LSH proposes pairs. Only actual character trigram overlap confirms them."""

    def __init__(self):
        self.buckets = defaultdict(list)
        self.grams = {}

    def add(self, key, text, *, only_unique=False):
        grams = {text[i : i + 3] for i in range(max(1, len(text) - 2))}
        values = [
            int.from_bytes(blake2b(g.encode(), digest_size=8).digest()) for g in grams
        ]
        candidates = set()
        buckets = []
        for band, salts in enumerate(SALTS):
            signature = tuple(min(x ^ salt for x in values) for salt in salts)
            bucket = self.buckets[band, signature]
            candidates.update(bucket)
            buckets.append(bucket)
        matches = {
            other
            for other in candidates
            if len(grams & self.grams[other]) / len(grams | self.grams[other]) >= 0.85
        }
        if not matches or not only_unique:
            self.grams[key] = grams
            for bucket in buckets:
                bucket.append(key)
        return matches


SALTS = [[int(digest(f"{band}/{i}")[:16], 16) for i in range(4)] for band in range(16)]


def shortlist(seeds, strict, excluded):
    """Rank qualified scenes in rounds across action categories and difficulty."""
    buckets = defaultdict(deque)
    for seed in sorted(seeds, key=lambda s: (s.details is None, s.model_dump_json())):
        visual = seed.visual
        reason = None
        if not visual:
            if strict:
                reason = "missing_visual"
        elif not visual.single_frame:
            reason = "multiple_moments"
        elif not visual.consistent:
            reason = "conflict"
        elif not visual.checks or any(
            not any(c.isalnum() for c in x) for x in visual.checks
        ):
            reason = "no_evidence"
        if reason:
            excluded.append(
                {"story_id": seed.story_id, "scene": seed.scene, "reason": reason}
            )
            continue
        level = visual.difficulty() if visual else "unrated"
        buckets[seed.category, level].append(seed)
    # Prefer scarce categories, then interleave the remaining candidates.
    keys = sorted(buckets, key=lambda k: (len(buckets[k]), k))
    while keys:
        for key in keys:
            yield buckets[key].popleft()
        keys = [k for k in keys if buckets[k]]


def curate(seeds, variants, llm, limit=None):
    if not seeds:
        raise PublicError("합성할 장면이 없습니다.")
    excluded = []
    strict = llm == "openai" or any(s.visual for s in seeds)
    ranked = shortlist(seeds, strict, excluded)
    parent = {}
    aliases = {}

    def root(key):
        while key != parent[key]:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def join(a, b):
        a, b = root(a), root(b)
        parent[max(a, b)] = min(a, b)

    counts = Counter(inputs=len(seeds), exact=0, fuzzy_pairs=0, semantic_pairs=0)
    index = SimilarityIndex()
    unique = {}
    vectors = []
    retained = {}
    for seed in ranked:

        def exclude(reason):
            excluded.append(
                {"story_id": seed.story_id, "scene": seed.scene, "reason": reason}
            )

        parent.setdefault(seed.story_id, seed.story_id)
        join(seed.story_id, aliases.setdefault(normalize(seed.story_id), seed.story_id))
        key = normalize(seed.scene)
        matches = set()
        duplicate = key in unique
        if duplicate:
            join(seed.story_id, unique[key].story_id)
            counts["exact"] += 1
            exclude("exact")
        else:
            unique[key] = seed
            matches = index.add(key, key)
            for other in matches:
                join(seed.story_id, unique[other].story_id)
                counts["fuzzy_pairs"] += 1
        if seed.embedding:
            if vectors and len(vectors[0][2]) != len(seed.embedding):
                raise PublicError("임베딩 차원을 통일하세요.")
            for other, story_id, vector in vectors:
                if (
                    sum(x * y for x, y in zip(seed.embedding, vector, strict=True))
                    >= 0.95
                ):
                    matches.add(other)
                    join(story_id, seed.story_id)
                    counts["semantic_pairs"] += 1
            vectors.append((key, seed.story_id, seed.embedding))
        if duplicate:
            continue
        if seed.visual and any(
            other in retained and retained[other].visual.key() == seed.visual.key()
            for other in matches
        ):
            exclude("same_visual")
            continue
        # A later alias can still connect two retained stories across the budget.
        if limit is not None and len(retained) >= limit:
            exclude("budget")
            continue
        retained[key] = seed

    if not retained:
        raise PublicError(
            "선별을 통과한 장면이 없습니다. visual의 단일 장면 여부와 관찰 조건을 확인하세요."
        )
    groups = sorted({root(s.story_id) for s in retained.values()}, key=digest)
    counts["groups"] = len(groups)
    n = max(1, len(groups) // 10)
    splits = dict.fromkeys(groups, "train")
    if len(groups) >= 2:
        splits.update(dict.fromkeys(groups[:n], "validation"))
    if len(groups) >= 3:
        splits.update(dict.fromkeys(groups[n : 2 * n], "test"))
    scenes = []
    checks = {}
    difficulty = {}
    for seed in retained.values():
        if seed.visual:
            checks[seed.scene] = seed.visual.checks
            difficulty[seed.scene] = seed.visual.difficulty()
        group = root(seed.story_id)
        scenes.append(
            Scene(
                **seed.model_dump(exclude={"embedding", "visual"}),
                group=group,
                split=splits[group],
            )
        )
    return Plan(
        scenes=scenes,
        counts=dict(counts),
        variants=variants,
        llm=llm,
        limit=limit,
        checks=checks,
        difficulty=difficulty,
        excluded=excluded,
    )
