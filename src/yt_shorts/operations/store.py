"""Durable queues and checkpoints for workers sharing one local filesystem."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stream TEXT NOT NULL,
    ref TEXT NOT NULL,
    payload TEXT NOT NULL,
    origin TEXT NOT NULL,
    UNIQUE (stream, ref)
);
CREATE INDEX IF NOT EXISTS stream_order ON queue(stream, id);
CREATE TABLE IF NOT EXISTS cursor (
    stream TEXT PRIMARY KEY,
    position INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS batches (
    run TEXT PRIMARY KEY,
    stream TEXT NOT NULL,
    start INTEGER NOT NULL,
    stop INTEGER NOT NULL,
    finished INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS results (
    item INTEGER NOT NULL REFERENCES queue(id),
    stage TEXT NOT NULL,
    payload TEXT,
    PRIMARY KEY (item, stage)
);
"""


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connection(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def enqueue(self, stream: str, ref: str, data: dict, origin: str) -> bool:
        if not ref or not isinstance(data, dict):
            raise ValueError("Expected a stable reference and an object")
        with self.connection(write=True) as db:
            result = db.execute(
                """INSERT INTO queue(stream, ref, payload, origin)
                   VALUES (?, ?, ?, ?) ON CONFLICT(stream, ref) DO NOTHING""",
                (stream, ref, json.dumps(data), origin),
            )
            return result.rowcount == 1

    def inserted(self, stream, origin):
        with self.connection() as db:
            return db.execute(
                "SELECT COUNT(*) FROM queue WHERE stream=? AND origin=?",
                (stream, origin),
            ).fetchone()[0]

    def contains(self, stream, ref):
        with self.connection() as db:
            return (
                db.execute(
                    "SELECT 1 FROM queue WHERE stream=? AND ref=?", (stream, ref)
                ).fetchone()
                is not None
            )

    def position(self, stream):
        with self.connection() as db:
            row = db.execute(
                "SELECT position FROM cursor WHERE stream=?", (stream,)
            ).fetchone()
            return row[0] if row else 0

    def begin(self, run, stream, limit, expected=None):
        """Freeze membership across task retries, even while other jobs append."""
        if type(limit) is not int or limit < 1:
            raise ValueError("Invalid batch size")
        with self.connection(write=True) as db:
            row = db.execute(
                "SELECT stream, start, stop FROM batches WHERE run=?", (run,)
            ).fetchone()
            if row:
                if row[0] != stream:
                    raise ValueError("Batch belongs to another queue")
                return
            db.execute("INSERT OR IGNORE INTO cursor VALUES (?, 0)", (stream,))
            start = db.execute(
                "SELECT position FROM cursor WHERE stream=?", (stream,)
            ).fetchone()[0]
            if expected is not None and expected != start:
                raise RuntimeError("Stale cursor")
            ids = db.execute(
                "SELECT id FROM queue WHERE stream=? AND id>? ORDER BY id LIMIT ?",
                (stream, start, limit),
            ).fetchall()
            stop = ids[-1][0] if ids else start
            db.execute(
                "INSERT INTO batches VALUES (?, ?, ?, ?, 0)", (run, stream, start, stop)
            )

    def items(self, run):
        with self.connection() as db:
            if not db.execute("SELECT 1 FROM batches WHERE run=?", (run,)).fetchone():
                raise RuntimeError("Missing batch")
            return db.execute(
                """SELECT q.id, q.payload FROM queue q JOIN batches b
                   ON q.stream=b.stream AND q.id>b.start AND q.id<=b.stop
                   WHERE b.run=? ORDER BY q.id""",
                (run,),
            ).fetchall()

    def apply(self, run, stage, previous, worker):
        """Persist each success. A SQL NULL records an explicit rejection."""
        kept = 0
        for item, raw in self.items(run):
            with self.connection() as db:
                existing = db.execute(
                    "SELECT payload FROM results WHERE item=? AND stage=?",
                    (item, stage),
                ).fetchone()
                if existing:
                    kept += existing[0] is not None
                    continue
                if previous:
                    prior = db.execute(
                        "SELECT payload FROM results WHERE item=? AND stage=?",
                        (item, previous),
                    ).fetchone()
                    if not prior:
                        raise RuntimeError("Missing upstream result")
                    raw = prior[0]
            # No transaction is held during a slow worker call.
            value = (
                worker(stage, json.loads(raw), f"{item}:{stage}")
                if raw is not None
                else None
            )
            if value is not None and not isinstance(value, dict):
                raise TypeError("Worker must return an object or None")
            data = json.dumps(value) if value is not None else None
            with self.connection(write=True) as db:
                db.execute(
                    "INSERT OR IGNORE INTO results VALUES (?, ?, ?)",
                    (item, stage, data),
                )
                saved = db.execute(
                    "SELECT payload FROM results WHERE item=? AND stage=?",
                    (item, stage),
                ).fetchone()[0]
                kept += saved is not None
        return kept

    def finish(self, run, terminal, destination):
        """Publish and move the cursor atomically. A replay cannot rewind it."""
        with self.connection(write=True) as db:
            batch = db.execute(
                "SELECT stream, start, stop, finished FROM batches WHERE run=?", (run,)
            ).fetchone()
            if batch is None:
                raise RuntimeError("Missing batch")
            stream, start, stop, finished = batch
            if finished:
                return
            rows = db.execute(
                """SELECT q.id, r.payload, r.stage,
                          EXISTS(SELECT 1 FROM results x WHERE x.item=q.id AND x.payload IS NULL)
                   FROM queue q LEFT JOIN results r ON q.id=r.item AND r.stage=?
                   WHERE q.stream=? AND q.id>? AND q.id<=?""",
                (terminal, stream, start, stop),
            ).fetchall()
            for item, payload, stage, rejected in rows:
                if rejected:
                    continue
                if not stage:
                    raise RuntimeError("Cannot commit an incomplete batch")
                db.execute(
                    "INSERT INTO queue(stream, ref, payload, origin) VALUES (?, ?, ?, ?)",
                    (destination, f"{stream}:{item}", payload, run),
                )
            updated = db.execute(
                "UPDATE cursor SET position=? WHERE stream=? AND position=?",
                (stop, stream, start),
            )
            if updated.rowcount != 1:
                raise RuntimeError("Concurrent batch already committed")
            db.execute("UPDATE batches SET finished=1 WHERE run=?", (run,))

    def snapshot(self, stage):
        with self.connection() as db:
            if stage == "run_crawler":
                row = db.execute(
                    "SELECT payload FROM queue WHERE stream='raw'"
                ).fetchone()
            else:
                row = db.execute(
                    "SELECT payload FROM results WHERE stage=?", (stage,)
                ).fetchone()
            return json.loads(row[0])


def open_store(path, scope):
    import os

    uri = os.environ.get("SHORTS_MONGO_URI")
    if uri:
        from .mongo import MongoStore

        return MongoStore(path, uri, scope)
    return Store(path)
