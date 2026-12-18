import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from selenium.common.exceptions import InvalidSessionIdException

from yt_shorts.operations.crawlers import (
    Browser,
    CrawlerDispatcher,
    Source,
    crawl_pages,
)
from yt_shorts.operations.store import Store
from yt_shorts.operations.workers import PREPROCESS, PRODUCTION, Simulation, execute


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "state.sqlite3")
        self.provider = Simulation()

    def execute(self, stage, run="first", **kwargs):
        return execute(
            self.store,
            self.provider,
            run,
            stage,
            {"limit_page": 2, "batch_size": 2},
            **kwargs,
        )

    def start(self):
        self.assertEqual(
            self.execute("run_crawler"), {"sources": 1, "pages": 2, "count": 2}
        )
        self.execute("fetch_new_raw_stories", expected=0)

    def test_crash_replays_only_incomplete_items(self):
        self.start()
        calls = []

        def flaky(stage, data, key):
            calls.append(key)
            if len(calls) == 2:
                raise TimeoutError
            return data

        self.provider.process = flaky
        with self.assertRaises(TimeoutError):
            self.execute("preprocess_stories")
        self.assertEqual(self.store.position("raw"), 0)
        self.assertEqual(self.execute("preprocess_stories"), {"count": 2})
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1], calls[2])
        self.assertNotEqual(calls[0], calls[1])

    def test_rollback_and_replay(self):
        self.start()
        for stage in PREPROCESS[:-1]:
            self.execute(stage)
        self.provider.process = Mock(side_effect=[{"ok": True}, RuntimeError])
        with self.assertRaises(RuntimeError):
            self.execute(PREPROCESS[-1])
        with self.assertRaises(RuntimeError):
            self.execute("update_high_watermark")
        self.assertEqual(self.store.inserted("ready", "first"), 0)
        self.assertEqual(self.store.position("raw"), 0)
        self.provider = Simulation()
        self.execute(PREPROCESS[-1])
        self.execute("update_high_watermark")
        self.execute("update_high_watermark")
        self.assertEqual(self.store.inserted("ready", "first"), 2)
        self.assertEqual(self.store.position("raw"), 2)

    def test_batch_is_frozen_and_stale_cursor_rejected(self):
        self.start()
        self.store.enqueue("raw", "new", {"title": "Late"}, "other")
        self.store.begin("first", "raw", 5)
        self.assertEqual(len(self.store.items("first")), 2)
        with self.assertRaises(RuntimeError):
            self.store.begin("other", "raw", 5, 1)
        with self.assertRaises(ValueError):
            self.store.begin("other", "raw", 0)

    def test_skip_only_explicit_rejections(self):
        self.start()
        self.provider.process = Mock(return_value=None)
        self.assertEqual(self.execute(PREPROCESS[0]), {"count": 0})
        self.assertEqual(self.execute("update_high_watermark"), {"count": 0})
        self.assertEqual(self.store.position("raw"), 2)

    def test_no_starvation_on_rejected_batch(self):
        for n in range(3):
            self.store.enqueue("ready", str(n), {}, "source")
        self.provider.process = Mock(return_value=None)
        self.assertEqual(self.execute("filter_stories"), {"count": 0})
        self.assertEqual(self.store.position("ready"), 2)
        self.provider = Simulation()
        self.assertEqual(self.execute("filter_stories", "next"), {"count": 1})

    def test_failed_generation_cannot_commit(self):
        self.store.enqueue("ready", "source", {}, "input")
        self.execute("filter_stories")
        self.provider.process = Mock(return_value=None)
        with self.assertRaises(RuntimeError):
            self.execute(PRODUCTION[0])
        with self.assertRaises(RuntimeError):
            self.execute("update_watermark")
        self.assertEqual(self.store.position("ready"), 0)

    def test_duplicate_crawls_are_counted_once_per_origin(self):
        self.start()
        self.assertEqual(self.execute("run_crawler")["count"], 2)
        self.assertEqual(self.execute("run_crawler", "different")["count"], 0)

    def test_article_page_downloaded_once_even_across_runs(self):
        html = '<article><a href="/story">News</a></article>'
        detail = Mock(
            return_value=(
                '<time datetime="2025-01-01"></time><div itemprop="articleBody">'
                "Sample <aside>Sidebar</aside><span>text</span></div>"
            )
        )
        dispatcher = CrawlerDispatcher()
        dispatcher.register(
            "example", Source("https://sample.invalid/list", lambda _: html, detail)
        )
        dispatcher.collect(self.store, "crawl", 1)
        dispatcher.collect(self.store, "again", 1)
        detail.assert_called_once_with("https://sample.invalid/story")
        self.store.begin("read", "raw", 2)
        self.assertEqual(
            json.loads(self.store.items("read")[0][1]),
            {"title": "News", "text": "Sample text", "published": "2025-01-01"},
        )

    def test_later_source_failure_does_not_erase_previous_success(self):
        with self.provider.sources() as dispatcher:
            load = Mock(side_effect=[TimeoutError, "<html></html>"])
            dispatcher.register("late", Source("https://late.invalid/", load))
            with self.assertRaises(TimeoutError):
                dispatcher.collect(self.store, "run", 2)
            result = dispatcher.collect(self.store, "run", 2)
            self.assertEqual(result, {"count": 2, "sources": 2, "pages": 3})

    def test_batch_cannot_clobber_newer_cursor(self):
        self.start()
        self.store.begin("other", "raw", 1)
        self.provider.process = Mock(return_value=None)
        self.execute(PREPROCESS[0])
        self.execute("update_high_watermark")
        with self.assertRaises(RuntimeError):
            self.execute("update_high_watermark", "other")
        self.assertEqual(self.store.position("raw"), 2)


class CrawlerTests(unittest.TestCase):
    def test_limit_and_pagination_cycle(self):
        start = "https://sample.invalid/path"
        first = '<a rel="next" href="/next">Next</a>'
        last = '<a rel="next" href="/path#top">Back</a>'
        load = Mock(side_effect=[first, last])
        self.assertEqual(len(list(crawl_pages(Source(start, load), 10))), 2)
        self.assertEqual(load.call_args_list[0].args, (start,))
        self.assertEqual(load.call_args_list[1].args, ("https://sample.invalid/next",))
        self.assertEqual(len(list(crawl_pages(Source(start, lambda _: first), 1))), 1)

    def test_does_not_follow_external_link(self):
        load = Mock(return_value='<a rel="next" href="https://other.invalid">Next</a>')
        with self.assertRaises(ValueError):
            list(crawl_pages(Source("https://sample.invalid", load), 3))
        self.assertEqual(load.call_count, 1)

    def test_browser_recovers_session_and_releases_only_owned_drivers(self):
        expired, active = Mock(), Mock()
        expired.get.side_effect = InvalidSessionIdException()
        active.current_url = "https://sample.invalid/article"
        active.page_source = "Example"
        with Browser(Mock(side_effect=[expired, active])) as browser:
            self.assertEqual(browser.load(active.current_url), "Example")
        expired.quit.assert_called_once()
        active.quit.assert_called_once()
