"""Integration tests with the real Airflow task SDK and an isolated metadata DB."""

import os
import sqlite3
import unittest
from datetime import timedelta
from pathlib import Path

from yt_shorts.operations.airflow import (
    AUTO,
    CRAWL,
    MANUAL,
    PREP,
    _route,
    assets_dag,
    crawl_dag,
    preprocess_dag,
)
from yt_shorts.operations.workers import runtime


class Definitions(unittest.TestCase):
    def test_entrypoints(self):
        import runpy

        root = Path(__file__).resolve().parents[2]
        dags = [
            runpy.run_path(str(path))["dag"] for path in (root / "dags").glob("*.py")
        ]
        self.assertEqual(
            {d.dag_id: len(d.tasks) for d in dags},
            {CRAWL: 4, PREP: 12, AUTO: 11, MANUAL: 10, "shorts_simple": 15},
        )
        for dag in dags:
            self.assertFalse(dag.catchup)
            self.assertEqual(dag.max_active_runs, 1)
            self.assertTrue(
                all(t.retry_delay == timedelta(minutes=5) for t in dag.tasks)
            )

    def test_retry_and_timeout_policy(self):
        for manual, retries, hours in [(True, 2, 3), (False, 3, 2)]:
            dag = assets_dag(manual=manual)
            self.assertIsNone(dag.schedule)
            self.assertEqual(dag.dagrun_timeout, timedelta(hours=6))
            self.assertEqual(
                dag.get_task("create_images").execution_timeout, timedelta(hours=hours)
            )
            self.assertTrue(all(t.retries == retries for t in dag.tasks))
        self.assertEqual(crawl_dag().schedule, timedelta(hours=1))
        self.assertEqual(preprocess_dag().schedule, timedelta(hours=6))

    def test_invalid_count_never_silently_skips(self):
        from unittest.mock import Mock

        ti = Mock()
        for bad in (None, {}, {"count": False}, {"count": -1}):
            ti.xcom_pull.return_value = bad
            with self.assertRaises(RuntimeError):
                _route(ti, "input", "work", "empty")


class Integration(unittest.TestCase):
    def test_simulated_runs(self):
        # Never allow direct invocation against another Airflow environment.
        self.assertEqual(os.environ.get("SHORTS_PROVIDER"), "simulation")
        self.assertEqual(os.environ.get("AIRFLOW__CORE__UNIT_TEST_MODE"), "True")
        home = Path(os.environ["AIRFLOW_HOME"])
        self.assertEqual(home, Path.home() / "airflow")
        store, _ = runtime()
        self.assertEqual(store.position("raw"), 0)
        db = sqlite3.connect(home / "airflow.db")
        self.addCleanup(db.close)

        def run(dag):
            # Keep the real retry count. Shorten only the wait on test failure.
            for task in dag.tasks:
                task.retry_delay = timedelta(seconds=1)
            result = dag.test()
            self.assertEqual(result.state, "success", dag.dag_id)
            return dict(
                db.execute(
                    "SELECT task_id,state FROM task_instance WHERE dag_id=? AND run_id=?",
                    (dag.dag_id, result.run_id),
                )
            )

        self.assertEqual(run(preprocess_dag())["preprocess_stories"], "skipped")
        self.assertEqual(run(crawl_dag())["trigger_story_processing"], "success")
        self.assertEqual(
            db.execute(
                "SELECT count(*) FROM dag_run WHERE dag_id=? AND state='queued' AND run_id LIKE 'crawl__%'",
                (PREP,),
            ).fetchone()[0],
            1,
        )
        self.assertEqual(run(preprocess_dag())["finalize_stories"], "success")
        self.assertEqual(run(assets_dag(manual=False))["update_watermark"], "success")
        self.assertEqual(run(assets_dag(manual=True))["create_assets"], "success")
        self.assertEqual(run(crawl_dag())["trigger_story_processing"], "skipped")
        self.assertEqual(run(assets_dag(manual=False))["skip_watermark"], "success")
        self.assertEqual(
            run(assets_dag(manual=True))["no_stories_to_process"], "success"
        )
        with store.connection() as state:
            self.assertEqual(
                dict(
                    state.execute("SELECT stream, count(*) FROM queue GROUP BY stream")
                ),
                {"raw": 2, "ready": 2, "manual": 1, "assets": 3},
            )
