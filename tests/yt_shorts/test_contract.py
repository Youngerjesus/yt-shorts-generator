import json
import unittest
from pathlib import Path

from yt_shorts.contract import parse, read

SAMPLE = Path(__file__).resolve().parents[2] / "examples/shorts.json"


class ContractTests(unittest.TestCase):
    def test_example_round_trip(self):
        value = read(SAMPLE)
        self.assertEqual(len(value.clips), 2)
        self.assertEqual(
            json.loads(value.to_json()), json.loads(SAMPLE.read_text(encoding="utf-8"))
        )

    def test_no_image(self):
        value = parse(
            {"title": "A", "clips": [{"subtitles": ["Hello"], "image": None}]}
        )
        self.assertIsNone(value.clips[0].image)

    def test_rejects_unexpected_fields_and_invalid_content(self):
        data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        clip = data["clips"][0]
        for invalid in [
            None,
            {},
            dict(data, notes="private"),
            dict(data, title=" "),
            dict(data, clips=[]),
            dict(data, clips=[None]),
            dict(data, clips=[dict(clip, extra=True)]),
            dict(data, clips=[dict(clip, subtitles=[" "])]),
            dict(data, clips=[dict(clip, subtitles="hello")]),
            dict(data, clips=[dict(clip, image="../file")]),
            dict(data, clips=[dict(clip, image="https://example.org")]),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse(invalid)
