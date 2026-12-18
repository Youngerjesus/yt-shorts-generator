import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from yt_shorts.cli import main
from yt_shorts.contract import read
from yt_shorts.figma import FigmaBridge
from yt_shorts.pipeline import Generator, Script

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

    def test_no_generation_or_import(self):
        for command in ("import", "generate"):
            code, out, err = self.run_cli(command, SAMPLE)
            self.assertEqual(code, 1)
            self.assertFalse(out)
            self.assertIn("구현", err)

    def test_no_partial_implementation(self):
        generator = Generator()
        script = Script("Example", "Example")
        bridge = FigmaBridge()
        for method, args in [
            (generator.collect_story, (SAMPLE,)),
            (generator.create_script, ("Example",)),
            (generator.create_scenes, (script,)),
            (generator.create_clips, ([],)),
            (generator.create_images, ([],)),
            (generator.assemble, (script, [])),
            (bridge.send, (read(SAMPLE),)),
            (bridge.export_images, ()),
        ]:
            with self.subTest(method=method), self.assertRaises(NotImplementedError):
                method(*args)
