import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from yt_shorts.cli import main
from yt_shorts.operations.progress import PublicError
from yt_shorts.synthesis.curation import Seed, curate
from yt_shorts.synthesis.workflow import Frame, Run

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class SynthesisTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "work"
        self.out = self.root / "export"
        self.seeds = EXAMPLES / "scenes.json"
        self.http = self.enterContext(
            patch(
                "yt_shorts.operations.language.httpx.post",
                side_effect=AssertionError("network"),
            )
        )

    def cli(self, *args, code=0):
        log = io.StringIO()
        with redirect_stderr(log), redirect_stdout(log):
            status = main(["synthesis", *map(str, args)])
        self.assertEqual(status, code, log.getvalue())
        self.assertIn("SKIP", log.getvalue())
        return log.getvalue()

    def test_local_inputs_resume_and_protect_run(self):
        for name, size in [("story.html", 3), ("shorts.json", 2)]:
            work = self.root / name
            source = EXAMPLES / name
            self.cli("prepare", source, work)
            self.assertEqual(len(Run(work).candidates), size)
            self.assertIn("0건", self.cli("prepare", source, work))
            self.cli("prepare", source, work, "--variants", "2", code=2)
            self.assertEqual(len(Run(work).candidates), size)
        self.http.assert_not_called()

    def test_split_before_generation_and_one_approved_example_per_scene(self):
        self.cli("prepare", self.seeds, self.work, "--variants", 2)
        run = Run(self.work)
        self.assertEqual(len(run.candidates), 8)
        held = [s.scene for s in run.plan.scenes if s.split == "test"]
        self.assertEqual(len(held), 1)
        self.assertFalse(any(r.item.scene in held for r in run.candidates.values()))
        for i, row in enumerate(run.candidates.values()):
            self.cli("review", self.work, row.id, "accept", "--image-id", f"img-{i}")
        self.cli("export", self.work, self.out)
        report = json.loads((self.out / "report.json").read_text())
        self.assertEqual(report["exported"], {"train": 3, "validation": 1})
        self.assertEqual(len(report["excluded"]), 4)
        self.assertEqual(
            [r["scene"] for r in read_lines(self.out / "test.jsonl")], held
        )
        for record in read_lines(self.out / "lineage.jsonl"):
            source = run.candidates[record["id"]]
            output = read_lines(self.out / (record["split"] + ".jsonl"))[
                record["line"] - 1
            ]
            self.assertEqual(
                output,
                {
                    "messages": [
                        {"role": "user", "content": source.item.scene},
                        {"role": "assistant", "content": source.prompt},
                    ]
                },
            )
        self.cli("export", self.work, self.out, code=2)

    def test_only_reviewed_revision_can_be_exported(self):
        self.cli("prepare", EXAMPLES / "story.html", self.work)
        first, second, _ = Run(self.work).candidates.values()
        self.cli(
            "review",
            self.work,
            first.id,
            "revise",
            "--image-id",
            "sample-1",
            "--feedback",
            "피드백 전용",
            "--replacement",
            "물 위에 비친 흰 구름을 내려다본다.",
        )
        self.cli("review", self.work, second.id, "reject", "--image-id", "sample-2")
        self.cli("refine", self.work)
        self.assertIn("0건", self.cli("refine", self.work))
        self.cli("export", self.work, self.out, code=2)
        self.assertFalse(self.out.exists())
        revised = list(Run(self.work).candidates.values())[-1]
        self.assertEqual(revised.parent, first.id)
        self.assertNotEqual(revised.id, first.id)
        self.cli("review", self.work, revised.id, "accept", "--image-id", "sample-3")
        self.cli("export", self.work, self.out)
        self.assertEqual(
            read_lines(self.out / "train.jsonl"),
            [
                {
                    "messages": [
                        {"role": "user", "content": first.item.scene},
                        {
                            "role": "assistant",
                            "content": "물 위에 비친 흰 구름을 내려다본다.",
                        },
                    ]
                }
            ],
        )
        self.assertEqual(
            json.loads((self.out / "report.json").read_text())["pending"], 1
        )

    def test_manual_edit_without_newline_and_reused_image(self):
        self.cli("prepare", EXAMPLES / "shorts.json", self.work)
        first, second = Run(self.work).candidates.values()
        path = self.work / "reviews.jsonl"
        path.write_text(
            json.dumps(
                {
                    "id": first.id,
                    "decision": "revise",
                    "image_id": "first",
                    "feedback": "구도가 멀다",
                    "replacement": "신발과 웅덩이를 가까이서 담는다.",
                }
            )
        )
        self.cli("refine", self.work)
        revised = list(Run(self.work).candidates.values())[-1]
        self.cli(
            "review", self.work, revised.id, "accept", "--image-id", "first", code=2
        )
        self.cli("review", self.work, revised.id, "accept", "--image-id", "new")
        self.assertEqual(len(Run(self.work).reviews), 2)
        with path.open("a") as out:
            out.write(
                json.dumps({"id": second.id, "decision": "accept", "image_id": "new"})
            )
        self.cli("export", self.work, self.out, code=2)
        self.assertFalse(self.out.exists())

    def test_group_transitive_duplicates_and_keep_related_variants(self):
        text = "가게 문을 닫던 주인이 유리창에 비친 골목 끝의 파란 자전거와 바구니에 담긴 장미 한 송이를 바라본다."
        seeds = [
            Seed(story_id="a", scene=text),
            Seed(story_id="b", scene=text.replace("문을", "문을  ")),
            Seed(story_id="b", scene="별개 장면", embedding=[1, 0]),
            Seed(story_id="c", scene="연관 장면", embedding=[3, 0.1]),
            Seed(story_id="d", scene=text + "!"),
            Seed(story_id="e", scene="비행기가 하늘을 난다."),
            Seed(story_id="f", scene="모닥불 앞에서 잠든 강아지"),
        ]
        plan = curate(seeds, 1, "off")
        self.assertEqual(plan, curate(seeds[::-1], 1, "off"))
        self.assertEqual(
            plan.counts,
            dict(inputs=7, groups=3, exact=1, fuzzy_pairs=1, semantic_pairs=1),
        )
        related = [r for r in plan.scenes if r.story_id in "abcd"]
        self.assertEqual(len(related), 4)
        self.assertEqual(len({r.split for r in related}), 1)
        self.assertEqual(len({r.group for r in related}), 1)

    def test_invalid_input_or_review_fails_closed(self):
        source = self.root / "data.jsonl"
        for text in [
            "",
            "{}",
            '{"story_id":"a","scene":"https://never-echo.invalid"}',
            '{"story_id":"a","scene":"never-echo","embedding":[0]}',
        ]:
            source.write_text(text)
            self.assertNotIn(
                "never-echo", self.cli("prepare", source, self.work, code=2)
            )
            self.assertFalse(self.work.exists())
        source.write_text('{"story_id":"a","scene":"작은 새가 난다."}\n')
        self.cli("prepare", source, self.work)
        row = next(iter(Run(self.work).candidates.values()))
        for key, action, image in [
            ("unknown", "accept", "one"),
            (row.id, "revise", "one"),
            (row.id, "accept", "../invalid"),
        ]:
            self.cli("review", self.work, key, action, "--image-id", image, code=2)
        self.cli("review", self.work, row.id, "accept", "--image-id", "one")
        self.cli("review", self.work, row.id, "reject", "--image-id", "two", code=2)
        path = self.work / "candidates.jsonl"
        path.write_text(path.read_text().replace(row.prompt, "never-echo"))
        self.assertNotIn("never-echo", self.cli("export", self.work, self.out, code=2))
        self.assertFalse(self.out.exists())

    def test_explicit_teacher_interruption_resume_and_feedback(self):
        frame = Frame(
            composition="세로 화면.",
            pose="무릎을 굽힌다.",
            relation="손이 땅에 닿는다.",
        )
        with patch(
            "yt_shorts.synthesis.workflow.Language.ask",
            side_effect=[frame, PublicError("중단")],
        ) as ask:
            self.cli("prepare", self.seeds, self.work, "--llm", "openai", code=2)
            first = next(iter(Run(self.work).candidates.values()))
            self.assertEqual(ask.call_count, 2)
        with patch(
            "yt_shorts.synthesis.workflow.Language.ask", return_value=frame
        ) as ask:
            self.cli("prepare", self.seeds, self.work, "--llm", "openai")
            sent = [call.args[2]["scene"] for call in ask.call_args_list]
            self.assertEqual(len(sent), 3)
            self.assertNotIn(first.item.scene, sent)
            self.assertTrue(
                all(
                    s.scene not in sent
                    for s in Run(self.work).plan.scenes
                    if s.split == "test"
                )
            )
            self.cli(
                "review",
                self.work,
                first.id,
                "revise",
                "--image-id",
                "a1",
                "--feedback",
                "시선이 빠졌다.",
            )
            self.cli("refine", self.work, code=2)
            self.assertEqual(ask.call_count, 3)
            ask.return_value = Frame(
                composition="가까이서.",
                pose="고개를 숙인다.",
                relation="바닥을 바라본다.",
            )
            self.cli("refine", self.work, "--llm", "openai")
            self.assertEqual(ask.call_args.args[2]["feedback"], "시선이 빠졌다.")
            self.assertEqual(ask.call_args.args[2]["previous"], first.prompt)
            self.assertEqual(len(Run(self.work).candidates), 5)

    def test_duplicate_responses_across_splits_do_not_leak(self):
        with patch(
            "yt_shorts.synthesis.workflow.Language.ask",
            return_value=Frame(
                composition="세로 화면.", pose="손을 든다.", relation="나무 옆."
            ),
        ):
            self.cli("prepare", self.seeds, self.work, "--llm", "openai")
        for i, row in enumerate(Run(self.work).candidates.values()):
            self.cli("review", self.work, row.id, "accept", "--image-id", f"image-{i}")
        self.assertIn("0입니다", self.cli("export", self.work, self.out, code=2))
        self.assertFalse(self.out.exists())
