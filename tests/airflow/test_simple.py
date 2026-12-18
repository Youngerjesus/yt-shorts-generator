import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree

from yt_shorts.contract import read
from yt_shorts.operations.cards import split_cards, verify_output
from yt_shorts.operations.run_simple import run
from yt_shorts.operations.simple import Simple, simple_paths
from yt_shorts.operations.store import Store


class SimpleRun(unittest.TestCase):
    def test_text_to_real_artifacts(self):
        self.assertEqual(os.environ.get("AIRFLOW__CORE__UNIT_TEST_MODE"), "True")
        self.assertEqual(Path(os.environ["AIRFLOW_HOME"]), Path.home() / "airflow")
        with TemporaryDirectory() as temp:
            source = Path(temp) / "story.txt"
            source.write_text(
                "산책 & 발견\n오늘은 비가 왔다.\n구름이 <둘> 보였다!", encoding="utf-8"
            )
            with patch.dict(
                os.environ, {"SHORTS_INPUT": str(source), "SHORTS_STATE_DIR": temp}
            ):
                output = run(Path(temp))
            shorts = read(output / "shorts.json")
            self.assertEqual(shorts.title, "산책 & 발견")
            self.assertEqual(len(shorts.clips), 2)
            self.assertEqual(" ".join(shorts.clips[1].subtitles), "구름이 <둘> 보였다!")
            self.assertEqual(len(list(output.glob("*.svg"))), 2)
            preview = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn("산책 &amp; 발견", preview)
            self.assertIn('href="process.html"', preview)
            report = json.loads((output / "process.json").read_text(encoding="utf-8"))
            self.assertIsNone(report["model"])
            self.assertEqual(report["calls"], 0)
            self.assertEqual(len(report["steps"]), 15)
            self.assertEqual(
                report["steps"][0]["output"]["collection"]["format"], "txt"
            )
            self.assertIn(
                "&lt;둘&gt;", (output / "process.html").read_text(encoding="utf-8")
            )
            for clip in shorts.clips:
                svg = output / f"{clip.image}.svg"
                self.assertIn(svg.name, preview)
                root = ElementTree.parse(svg).getroot()
                self.assertEqual(
                    (root.get("width"), root.get("height")), ("1080", "1920")
                )
                self.assertTrue(
                    all(line in "".join(root.itertext()) for line in clip.subtitles)
                )
            (output / "clip-001.svg").write_text("<svg/>", encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_output(output)

    def test_sample_crawler_keeps_the_actual_story(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            sample = Path(__file__).resolve().parents[2] / "examples/story.html"
            store = Store(root / "temp.db")
            with Simple(sample, root).sources() as crawler:
                result = crawler.collect(store, "run", 1)
            self.assertEqual(result["count"], 1)
            store.begin("run", "raw", 1)
            record = json.loads(store.items("run")[0][1])
            self.assertEqual(record["title"], "비가 그친 오후")
            self.assertIn("참새가", record["text"])

    def test_empty_text_fails_before_rendering(self):
        with TemporaryDirectory() as temp:
            for text in ("", "제목만", "제목\n    "):
                source = Path(temp) / "story.txt"
                source.write_text(text, encoding="utf-8")
                with (
                    self.assertRaises(ValueError),
                    Simple(source, Path(temp)).sources(),
                ):
                    self.fail("Expected an invalid input error")

    def test_long_text_preserves_content(self):
        text = "새로운 하루를 시작하는 아침입니다 " * 10
        slides = split_cards([text])
        self.assertGreater(len(slides), 1)
        self.assertTrue(all(1 <= len(lines) <= 3 for lines in slides))
        self.assertEqual(
            "".join(line.replace(" ", "") for slide in slides for line in slide),
            text.replace(" ", ""),
        )

    def test_run_ids_do_not_become_paths(self):
        with (
            TemporaryDirectory() as temp,
            patch.dict(os.environ, {"SHORTS_STATE_DIR": temp}),
        ):
            db, output = simple_paths("../example")
            self.assertTrue(db.resolve().is_relative_to(Path(temp).resolve()))
            self.assertNotEqual(output, simple_paths("example")[1])
