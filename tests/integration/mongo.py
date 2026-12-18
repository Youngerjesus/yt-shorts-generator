"""Exercise real transactions, stage outputs, GridFS and DAG branching on a scratch replica."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import timedelta
import unittest

from yt_shorts.operations.mongo import MongoStore


class MongoIntegration(unittest.TestCase):
    def setUp(self):
        self.assertEqual(os.environ.get("SHORTS_TEMP_MONGO"), "1")
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = MongoStore(
            Path(self.temp.name) / "store",
            os.environ["SHORTS_MONGO_URI"],
            self._testMethodName,
        )

    def test_retry_and_publish(self):
        store = self.store
        self.assertTrue(store.enqueue("raw", "a", {"text": "별"}, "origin"))
        self.assertFalse(store.enqueue("raw", "a", {}, "retry"))
        store.begin("one", "raw", 10, 0)
        store.begin("stale", "raw", 10, 0)
        store.enqueue("raw", "b", {"text": "달"}, "later")
        self.assertEqual(len(store.items("one")), 1)
        with self.assertRaises(RuntimeError):
            store.finish("one", "done", "ready")
        self.assertEqual(store.position("raw"), 0)
        store.apply("one", "done", None, lambda s, d, k: d)
        store.apply("one", "done", None, lambda *a: self.fail("repeated stage"))
        store.finish("one", "done", "ready")
        store.finish("one", "done", "ready")
        self.assertEqual(store.inserted("ready", "one"), 1)
        with self.assertRaises(RuntimeError):
            store.finish("stale", "done", "ready")
        store.begin("two", "raw", 10)
        store.apply("two", "filter", None, lambda *a: None)
        store.finish("two", "done", "ready")
        self.assertEqual(store.inserted("ready", "two"), 0)
        self.assertEqual(store.position("raw"), 2)

    def test_gridfs_chunks(self):
        store = self.store
        files = {"sample": bytes(range(256)) * 2500}
        store.archive.save("test", files)
        store.archive.save("test", files)
        self.assertEqual(store.archive.read("test"), files)
        with self.assertRaises(ValueError):
            store.archive.save("test", {"sample": b"changed"})
        self.assertEqual(store.archive.read("test"), files)
        self.assertGreater(store.db.artifacts.chunks.count_documents({}), 1)

    def test_illustration_read_and_export(self):
        import asyncio
        import base64
        from unittest.mock import AsyncMock, patch
        from yt_shorts import figma

        data = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        archive = self.store.archive
        ref = archive.fs.put(data, filename="sample.png")
        encoded = figma.artwork(f"gridfs://{ref}")
        self.assertEqual(base64.b64decode(encoded), data)
        with (
            patch.dict(os.environ, SHORTS_WORK_DIR=self.temp.name),
            patch.object(figma.bridge, "peer", object()),
            patch.object(figma.bridge, "request", AsyncMock(return_value=encoded)),
        ):
            result = asyncio.run(figma.export_shorts(["one", "two"], archive=True))
        out = Path(result["folder"])
        self.assertEqual(archive.read(out.name), {"0001.png": data, "0002.png": data})

    def test_workflows(self):
        import asyncio
        from airflow.settings import dispose_async_engine

        self.addCleanup(lambda: asyncio.run(dispose_async_engine()))
        from yt_shorts.operations.airflow import crawl_dag, preprocess_dag, assets_dag
        from yt_shorts.operations.run_simple import run
        from yt_shorts.contract import parse

        self.assertEqual(os.environ["SHORTS_PROVIDER"], "local")
        for dag in (
            crawl_dag(),
            preprocess_dag(),
            assets_dag(manual=False),
            assets_dag(manual=True),
        ):
            for task in dag.tasks:
                task.retry_delay = timedelta(seconds=1)
            result = dag.test()
            self.assertEqual(result.state, "success")
            if "create_images" in dag.task_ids:
                states = {t.task_id: t.state for t in result.get_task_instances()}
                self.assertEqual(states["create_images"], "skipped")
                self.assertEqual(states["create_assets"], "success")
        db = self.store.db
        docs = list(db.queue.find({"scope": "local", "stream": "assets"}))
        self.assertEqual(len(docs), 2)
        for doc in docs:
            self.assertEqual(len(parse(doc["payload"]).clips), 3)
        out = run(Path(self.temp.name))
        scope = db.exports.find_one(
            {"files": {"$exists": True}, "_id": {"$regex": "^[0-9a-f]{24}$"}}
        )["_id"]
        self.assertEqual(
            self.store.archive.read(scope),
            {p.name: p.read_bytes() for p in out.iterdir()},
        )
        self.assertEqual(json.loads((out / "process.json").read_text())["calls"], 0)
        from yt_shorts.operations.simple import simple_task
        from types import SimpleNamespace
        from unittest.mock import patch

        path = out.parent / "retry" / scope / "state.sqlite3"
        (out / "process.json").unlink()
        with patch(
            "yt_shorts.operations.simple.simple_paths", return_value=(path, out)
        ):
            simple_task(SimpleNamespace(task_id="update_watermark"), "retry")
        self.assertEqual(
            (out / "process.json").read_bytes(),
            self.store.archive.read(scope)["process.json"],
        )


if __name__ == "__main__":
    unittest.main()
