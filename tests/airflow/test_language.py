import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from airflow.exceptions import AirflowSkipException

from yt_shorts.operations.language import Alternatives, Language, Selection
from yt_shorts.operations.progress import LABELS, PublicError
from yt_shorts.operations.simple import STAGES, simple_paths, simple_task


class ModelRun(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "story.txt"
        self.source.write_text(
            "산책\n마당에   새가 왔다.\n고양이가 놀랐다.", encoding="utf-8"
        )
        self.log = root / "progress.log"
        env = root / ".env"
        env.write_text("OPENAI_API_KEY=test-only", encoding="utf-8")
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "SHORTS_INPUT": str(self.source),
                    "SHORTS_LLM": "openai",
                    "SHORTS_ENV_FILE": str(env),
                    "SHORTS_PROGRESS": str(self.log),
                    "SHORTS_STATE_DIR": str(root),
                    "SHORTS_MIN_CHARS": "1",
                },
            )
        )
        self.post = self.enterContext(patch("yt_shorts.operations.language.httpx.post"))

    def task(self, stage):
        ti = SimpleNamespace(task_id=stage, xcom_pull=lambda task_ids: {"position": 0})
        return simple_task(ti, "example")

    def test_model_and_live_progress(self):
        outputs = {
            "Screening": {"keep": True, "reason": "광고 아님"},
            "Classification": {
                "is_story": True,
                "story_type": "일상",
                "reason": "사건",
            },
            "Assessment": {"score": 4, "eligible": True, "reason": "짧고 명확"},
            "Alternatives": {
                "drafts": [
                    "새가 왔어요.",
                    "새가 왔죠.",
                    "새가 옵니다.",
                    "새가 와요.",
                    "새가 왔다.",
                ]
            },
            "Selection": {"choice": 5, "reason": "<script> 선택"},
            "Title": {"title": "정원의 새"},
            "Scenes": {"scenes": ["새가 왔어요."]},
            "Clips": {"narrations": [["새가", "왔어요."]]},
        }

        def respond(url, **kwargs):
            self.assertIn("LLM 요청", self.log.read_text().splitlines()[-1])
            self.assertEqual(url, "https://api.openai.com/v1/responses")
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-only")
            request = kwargs["json"]
            self.assertEqual(request["model"], "gpt-6.2-sol")
            self.assertEqual(request["reasoning"], {"effort": "high"})
            self.assertFalse(request["store"])
            name = request["text"]["format"]["name"]
            if name == "Screening":
                self.assertEqual(json.loads(request["input"]), {"title": "산책"})
            if (
                name == "Alternatives"
                and json.loads(request["input"])["text"] == "새가 왔다."
            ):
                outputs["Selection"]["choice"] = 1
            if name == "Selection":
                self.assertEqual(
                    json.loads(request["input"])["drafts"],
                    outputs["Alternatives"]["drafts"],
                )
            if name == "Title":
                self.assertEqual(json.loads(request["input"]), {"script": "새가 왔다."})
            if name == "Scenes":
                self.assertEqual(
                    json.loads(request["input"]), {"script": "새가 왔어요."}
                )
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={
                    "status": "completed",
                    "output": [
                        {"type": "reasoning"},
                        {
                            "type": "message",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": json.dumps(outputs[name]),
                                }
                            ],
                        },
                    ],
                },
            )

        self.post.side_effect = respond
        self.assertEqual(tuple(LABELS), STAGES)
        for stage in STAGES:
            if stage == "create_images":
                with self.assertRaises(AirflowSkipException):
                    self.task(stage)
            else:
                self.task(stage)
        folder = simple_paths("example")[1]
        report = json.loads((folder / "process.json").read_text())
        self.assertEqual(report["model"], "gpt-6.2-sol")
        self.assertEqual(report["effort"], "high")
        self.assertEqual(report["calls"], 10)
        self.assertEqual(self.post.call_count, 10)
        self.assertEqual([s["stage"] for s in report["steps"]], list(STAGES))
        self.assertEqual(
            report["steps"][3]["output"]["text"], "마당에 새가 왔다.\n고양이가 놀랐다."
        )
        html = (folder / "process.html").read_text()
        for step in report["steps"][9:11]:
            self.assertEqual(
                step["calls"][0]["output"]["drafts"], outputs["Alternatives"]["drafts"]
            )
        self.assertEqual(report["steps"][9]["output"]["script"], ["새가 왔다."])
        self.assertEqual(report["steps"][10]["output"]["script"], ["새가 왔어요."])
        self.assertIn("후보 5", html)
        self.assertIn("후보 1", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        progress = self.log.read_text()
        self.assertEqual(progress.count("] 완료"), 14)
        self.assertIn("[13/15] SKIP  이미지 생성", progress)
        self.assertIn("이미지 생성 · SKIP", html)
        self.assertEqual(report["steps"][12]["status"], "skipped")
        self.assertEqual(report["steps"][12]["calls"], [])
        self.assertFalse(list(folder.glob("*.svg")))
        self.assertNotIn("마당", progress)
        self.assertNotIn("test-only", progress + html + str(report))
        self.assertNotIn("instructions", str(report))

    def test_candidate_constraints(self):
        drafts = ["새가 와요", "둘", "셋", "넷", "다섯"]
        for invalid in (
            drafts[:-1],
            drafts + ["여섯"],
            drafts[:-1] + ["새가  와요"],
            drafts[:-1] + [" "],
        ):
            with self.assertRaises(ValueError):
                Alternatives(drafts=invalid)
        for index in (0, 6):
            with self.assertRaises(ValueError):
                Selection(choice=index, reason="예시")

    def test_reject_before_any_call(self):
        os.environ["SHORTS_MIN_CHARS"] = "100"
        with self.assertRaisesRegex(PublicError, "최소 길이"):
            self.task("run_crawler")
        self.post.assert_not_called()

    def test_no_fallback_or_raw_error(self):
        self.post.return_value = httpx.Response(
            401,
            request=httpx.Request("POST", "https://example.invalid"),
            text="private",
        )
        with self.assertRaisesRegex(PublicError, "HTTP 401"):
            self.task("run_crawler")
        self.assertNotIn("private", self.log.read_text())
        self.assertIn("중단", self.log.read_text())

    def test_refusal_and_invalid_output(self):
        for part in [{"type": "refusal"}, {"type": "output_text", "text": "{}"}]:
            self.post.return_value = httpx.Response(
                200,
                request=httpx.Request("POST", "https://example.invalid"),
                json={
                    "status": "completed",
                    "output": [{"type": "message", "content": [part]}],
                },
            )
            with self.assertRaises(PublicError):
                Language().screen("예제")

    def test_scene_correspondence(self):
        from yt_shorts.operations.language import Scenes, Clips

        model = Language()
        for groups in [[["둘"], ["하나"]], [["하나"], ["셋"]], [["하나"]]]:
            with patch.object(
                model,
                "ask",
                side_effect=[Scenes(scenes=["하나", "둘"]), Clips(narrations=groups)],
            ):
                with self.assertRaises(PublicError):
                    model.clips("하나 둘")
        self.post.assert_not_called()
