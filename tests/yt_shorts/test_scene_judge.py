import io
import json
import os
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from yt_shorts.cli import main
from yt_shorts.operations.progress import PublicError
from yt_shorts.synthesis.curation import Seed, Visual, curate
from yt_shorts.synthesis.judge import Verdict
from yt_shorts.synthesis.workflow import Annotation, Frame, Run

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
DOG = Visual(
    single_frame=True,
    consistent=True,
    subject="개",
    action="원반 물기",
    space="공중",
    checks=["입에 원반", "네 발이 공중에 있다"],
)


def seed(story_id, scene, visual=DOG, **kwargs):
    return Seed(story_id=story_id, scene=scene, visual=visual, **kwargs)


class SceneJudgeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / "run"
        self.out = self.root / "out"
        self.source = self.root / "source.jsonl"
        self.images = self.root / "images"
        self.images.mkdir()
        self.http = self.enterContext(
            patch(
                "yt_shorts.operations.language.httpx.post",
                side_effect=AssertionError("network"),
            )
        )
        self.source.write_text(
            seed("park", "강아지가 공중에서 원반을 문다.").model_dump_json() + "\n"
        )

    def cli(self, *args, code=0):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            status = main(["synthesis", *map(str, args)])
        self.assertEqual(status, code, buf.getvalue())
        return buf.getvalue()

    def test_selection_rejects_ineligible_before_similarity_and_prompt(self):
        samples = [
            seed(
                "bad",
                "두 순간",
                DOG.model_copy(update={"single_frame": False}),
                embedding=[1, 2, 3],
            ),
            seed("bad", "모순", DOG.model_copy(update={"consistent": False})),
            seed("bad", "회상", DOG.model_copy(update={"checks": []})),
            seed("dog", "개가 물었다.", embedding=[1, 0]),
            seed("copy", "개가  물었다.", embedding=[1, 0]),
            seed("similar", "강아지가 잡았다.", embedding=[1, 0]),
            seed(
                "contrast",
                "강아지가 기다린다.",
                DOG.model_copy(
                    update={
                        "space": "지면",
                        "action": "기다리기",
                        "checks": ["네 발이 잔디에 닿는다"],
                    }
                ),
                embedding=[1, 0],
            ),
        ]
        self.source.write_text("".join(r.model_dump_json() + "\n" for r in samples))
        with patch(
            "yt_shorts.synthesis.workflow.Language.ask",
            return_value=Frame(composition="세로", pose="자세", relation="관계"),
        ) as ask:
            self.cli("prepare", self.source, self.work, "--llm", "openai")
        run = Run(self.work)
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(
            {r["reason"] for r in run.plan.excluded},
            {"multiple_moments", "conflict", "no_evidence", "exact", "same_visual"},
        )
        self.assertEqual(
            {r.item.scene for r in run.candidates.values()},
            {"개가 물었다.", "강아지가 기다린다."},
        )
        self.assertEqual(len({r.item.group for r in run.candidates.values()}), 1)
        self.assertTrue(all(c.args[2]["checks"] for c in ask.call_args_list))

    def test_balance_refill_and_lexical_duplicate(self):
        scene = "정원에서 강아지가 두 뒷발을 높이 들어 활짝 핀 빨간 장미 사이를 뛰어넘으며 날아오는 원반을 문다."
        samples = [
            seed("a", scene),
            seed("b", scene + "!"),
            seed("c", "원반을 물고 풀밭을 뛴다."),
            seed("d", "다른 자세를 취한다."),
        ]
        plan = curate(samples, 1, "off", limit=2)
        self.assertEqual(plan.counts["fuzzy_pairs"], 1)
        self.assertEqual(
            [r["reason"] for r in plan.excluded], ["same_visual", "budget"]
        )
        self.assertEqual(len(plan.scenes), 2)
        samples.append(
            seed(
                "other",
                "상자가 놓여 있다.",
                DOG.model_copy(update={"checks": ["상자가 보인다"]}),
                category="정지",
            )
        )
        plan = curate(samples, 1, "off", limit=2)
        self.assertEqual(set(plan.difficulty.values()), {"simple", "medium"})
        self.assertEqual(plan, curate(list(reversed(samples)), 1, "off", limit=2))

    def test_alias_after_limit_still_links_retained_stories(self):
        samples = [
            seed("a", "물개 얼굴"),
            seed("b", "등대 아래"),
            seed("b", "물개 얼굴"),
        ]
        plan = curate(samples, 1, "off", limit=2)
        self.assertEqual(len(plan.scenes), 2)
        self.assertEqual({s.group for s in plan.scenes}, {"a"})
        self.assertEqual({s.split for s in plan.scenes}, {"train"})

    def test_unrated_offline_input_cannot_trigger_paid_judgment_or_rewrite(self):
        self.cli("prepare", EXAMPLES / "shorts.json", self.work)
        row = next(iter(Run(self.work).candidates.values()))
        (self.images / f"{row.id}.png").write_bytes(b"\x89PNG\r\n\x1a\nartificial")
        self.cli("judge", self.work, "--openai-images", self.images, code=2)
        self.cli(
            "review",
            self.work,
            row.id,
            "revise",
            "--image-id",
            "img",
            "--feedback",
            "시선",
        )
        self.cli("refine", self.work, "--llm", "openai", code=2)
        self.http.assert_not_called()

    def test_assess_resumes_without_resending_completed_scenes(self):
        out = self.root / "screened.jsonl"
        criteria = Annotation(category="동작", visual=DOG)
        with patch(
            "yt_shorts.synthesis.workflow.Language.ask",
            side_effect=[criteria, PublicError("중단"), criteria],
        ) as ask:
            cmd = ["assess", EXAMPLES / "shorts.json", out, "--llm", "openai"]
            self.cli(*cmd, code=2)
            self.cli(*cmd)
            self.cli(*cmd)
            self.assertEqual(ask.call_count, 3)
            self.assertEqual(len(out.read_text().splitlines()), 2)

    def test_simulation_stays_separate_and_stops_at_limit(self):
        self.cli("prepare", EXAMPLES / "scenes.json", self.work)
        cmd = ["judge", self.work, "--simulate", EXAMPLES / "judgments.json"]
        self.cli(*cmd)
        before = Run(self.work)
        self.cli(*cmd)
        self.assertEqual(len(before.candidates), 7)
        self.assertEqual(before.reviews, Run(self.work).reviews)
        self.cli("judge", self.work, "--openai-images", self.images, code=2)
        self.cli("export", self.work, self.out)
        self.assertFalse((self.out / "train.jsonl").exists())
        report = json.loads((self.out / "report.json").read_text())
        self.assertEqual(report["decisions"], {"accept": 3, "reject": 1, "revise": 3})
        self.assertEqual(report["eligible_by_difficulty"]["complex"], 1)
        self.assertNotIn("complex", report["exported_by_difficulty"])
        train = (self.out / "preview-train.jsonl").read_text()
        self.assertIn("잔디 높이", train)
        self.assertNotIn("승강장", train)
        self.assertNotIn("뒷발이 잔디", train)
        self.http.assert_not_called()

    def test_actual_payload_rewrite_wait_and_new_image_required(self):
        self.cli("prepare", self.source, self.work)
        row = next(iter(Run(self.work).candidates.values()))
        first = self.images / f"{row.id}.png"
        cmd = ["judge", self.work, "--openai-images", self.images]
        self.assertIn("대기 1건", self.cli(*cmd))
        self.http.assert_not_called()
        first.write_bytes(b"\x89PNG\r\n\x1a\nartificial-one")
        replies = iter(
            [
                {
                    "passed": True,
                    "visible": [True, False],
                    "feedback": "다리가 땅에 닿았다.",
                },
                {
                    "composition": "측면.",
                    "pose": "네 발은 공중에.",
                    "relation": "원반을 문다.",
                },
                {
                    "passed": True,
                    "visible": [True, True],
                    "feedback": "발이 지면과 떨어진다.",
                },
            ]
        )

        def fake(url, **kwargs):
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": json.dumps(next(replies)),
                                }
                            ],
                        }
                    ],
                },
            )

        self.http.side_effect = fake
        self.enterContext(
            patch.dict(
                os.environ, {"OPENAI_API_KEY": "fake-for-test", "SHORTS_ENV_FILE": ""}
            )
        )
        self.assertIn("대기 1건", self.cli(*cmd))
        child = list(Run(self.work).candidates.values())[-1]
        self.assertEqual(child.parent, row.id)
        self.cli("export", self.work, self.out, code=2)
        self.cli(*cmd)
        again = self.images / f"{child.id}.png"
        again.write_bytes(first.read_bytes())
        self.cli(*cmd, code=2)
        self.assertEqual(self.http.call_count, 2)
        again.write_bytes(b"\x89PNG\r\n\x1a\nartificial-two")
        self.cli(*cmd)
        self.cli("export", self.work, self.out)
        self.assertEqual(
            json.loads((self.out / "train.jsonl").read_text())["messages"][1][
                "content"
            ],
            child.prompt,
        )
        original, rewrite, revised = [
            c.kwargs["json"]["input"] for c in self.http.call_args_list
        ]
        self.assertEqual(original[0]["content"][0], revised[0]["content"][0])
        self.assertNotEqual(original[0]["content"][1], revised[0]["content"][1])
        self.assertEqual(
            json.loads(original[0]["content"][0]["text"])["checks"], DOG.checks
        )
        self.assertEqual(json.loads(rewrite)["feedback"], "다리가 땅에 닿았다.")
        self.assertEqual(json.loads(rewrite)["previous"], row.prompt)

    def test_restart_does_not_rejudge_and_limit_survives_restart(self):
        self.cli("prepare", self.source, self.work)
        row = next(iter(Run(self.work).candidates.values()))
        (self.images / f"{row.id}.jpg").write_bytes(b"\xff\xd8\xffone")
        failed = Verdict(passed=False, visible=[True, False], feedback="차이")
        with patch(
            "yt_shorts.synthesis.workflow.Language.ask",
            side_effect=[
                failed,
                PublicError("중단"),
                Frame(composition="구도", pose="자세", relation="관계"),
                failed,
            ],
        ) as ask:
            cmd = [
                "judge",
                self.work,
                "--openai-images",
                self.images,
                "--max-attempts",
                2,
            ]
            self.cli(*cmd, code=2)
            self.cli(*cmd)
            child = list(Run(self.work).candidates.values())[-1]
            (self.images / f"{child.id}.jpg").write_bytes(b"\xff\xd8\xfftwo")
            self.cli(*cmd)
            self.cli(*cmd)
            self.assertEqual(ask.call_count, 4)
            self.assertEqual(Run(self.work).reviews[child.id].decision, "reject")
            self.cli("export", self.work, self.out, code=2)
            self.assertFalse(self.out.exists())
