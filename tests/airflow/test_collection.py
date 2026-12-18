import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from yt_shorts.operations.crawlers import CollectionStats, CrawlerDispatcher, Source
from yt_shorts.operations.store import Store


class Collection(unittest.TestCase):
    def test_counts_extraction_and_checks_duplicate_before_screening(self):
        html = """
        <article><a href="/1">A</a>
          <div itemprop="articleBody">Body<nav>Links</nav><img></div>
        </article>
        <article><a href="/1#comments">Duplicate</a><p itemprop="articleBody">Copy</p></article>
        <article><a href="/2">B</a><p itemprop="articleBody">Short</p></article>
        <article>No link</article>
        """
        seen = []

        def accept(data):
            seen.append(data["text"])
            return data["title"] == "A"

        with TemporaryDirectory() as temp:
            store = Store(Path(temp) / "queue.db")
            dispatcher = CrawlerDispatcher(accept=accept)
            dispatcher.register(
                "example", Source("https://example.invalid/", lambda _: html)
            )
            result = dispatcher.collect(store, "test", 1)
            self.assertEqual(result["count"], 1)
            self.assertEqual(seen, ["Body", "Short"])
            self.assertEqual(
                dispatcher.stats,
                CollectionStats(
                    articles=4, candidates=3, duplicates=1, removed_elements=1, images=1
                ),
            )
