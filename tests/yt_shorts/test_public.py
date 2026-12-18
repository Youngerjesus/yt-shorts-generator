import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from yt_shorts.cli import main
from yt_shorts.contract import read
from yt_shorts.pipeline import Generator
from yt_shorts.subtitles import split_narration_to_subtitles as split
import json

SAMPLE = Path(__file__).resolve().parents[2] / "examples/shorts.json"


class PublicTests(unittest.TestCase):
    def run_cli(self, command, source):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([command, str(source)])
        return code, out.getvalue(), err.getvalue()

    def test_check_only_reports_count(self):
        code, out, err = self.run_cli("check", SAMPLE)
        self.assertEqual(code, 0)
        self.assertIn("2", out)
        self.assertNotIn(read(SAMPLE).title, out)
        self.assertFalse(err)

    def test_invalid_input_is_not_echoed(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "never-echo"
            path.write_text("never-echo", encoding="utf-8")
            code, out, err = self.run_cli("check", path)
            self.assertEqual(code, 2)
            self.assertNotIn("never-echo", out + err)

    def test_offline_cli(self):
        code, out, err = self.run_cli("generate", SAMPLE.with_name("story.html"))
        self.assertEqual(code, 0)
        self.assertIn("SKIP", err)
        self.assertEqual(len(json.loads(out)["clips"]), 3)

    def test_legacy_import(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "asset_output.json"
            data = {
                "title": "테스트",
                "clips": [
                    {
                        "subtitles": ["한 줄"],
                        "images_urls": ["https://example.invalid/sample.png"],
                    },
                    {"subtitles": ["둘"], "images_urls": []},
                ],
            }
            path.write_text(json.dumps(data))
            code, out, err = self.run_cli("import", path)
            self.assertEqual(code, 0)
            self.assertNotIn("invalid", out)
            self.assertEqual(
                [r["image"] for r in json.loads(out)["clips"]], ["clip-001", None]
            )

    def test_text_stages(self):
        model = Generator()
        self.assertIsNone(
            model.identify_stories({"title": "[광고] 새 글", "text": "테스트"})
        )
        data = model.preprocess_stories(
            {"title": " 산책  ", "text": "오늘은   비가 왔다.\n\n내일은 맑다!"}
        )
        data = model.assess_stories(model.identify_stories(data))
        self.assertTrue(data["valid"])
        self.assertEqual(data["assessment"]["score"], 5)
        script = model.optimize_story(model.create_scripts(data))
        scenes = model.create_scenes(script)
        self.assertEqual([v["scene"] for v in scenes["mapping"]], [1, 2])
        self.assertFalse(
            model.assess_stories({"title": "?", "sentences": ["..."]})["valid"]
        )

    def test_korean_breaks(self):
        self.assertEqual(
            split("보고 싶어, 그런데 바빠."), ["보고 싶어,", "그런데 바빠."]
        )
        self.assertTrue(
            any("“참 좋은 날”" in s for s in split("난 “참 좋은 날”이라 말했다."))
        )
        for value in [
            "별" * 21,
            "가, 나, 다.   별이 빛나는 밤!",
            "오늘은 1,200원이다.",
            "단어 하나와 ‘작은 쉼표, 두 개’",
        ]:
            lines = split(value)
            self.assertTrue(all(0 < len(s) <= 10 for s in lines))
            self.assertEqual("".join("".join(lines).split()), "".join(value.split()))
        self.assertEqual(min(map(len, split("별" * 21))), 2)
        with self.assertRaises(ValueError):
            split("x", 2, 3)
