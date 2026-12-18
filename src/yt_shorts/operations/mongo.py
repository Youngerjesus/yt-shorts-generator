"""Replica-set queues, stage checkpoints and content-verified GridFS artifacts."""

import json
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from gridfs import GridFS
from gridfs.errors import NoFile
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError


@lru_cache(maxsize=2)
def database(uri):
    client = MongoClient(uri, serverSelectionTimeoutMS=7000, tz_aware=True)
    db = client.get_default_database()
    db.queue.create_index([("scope", 1), ("stream", 1), ("ref", 1)], unique=True)
    db.queue.create_index([("scope", 1), ("stream", 1), ("seq", 1)], unique=True)
    db.results.create_index([("scope", 1), ("item", 1), ("stage", 1)], unique=True)
    return db


class Archive:
    """Files become visible as a set only after all uploads have been verified."""

    def __init__(self, db):
        self.db = db
        self.fs = GridFS(db, collection="artifacts")

    def save(self, name, files):
        manifest = {}
        uploaded = []
        try:
            for filename, content in files.items():
                if isinstance(content, Path):
                    content = content.read_bytes()
                digest = sha256(content).hexdigest()
                file_id = self.fs.put(
                    content, filename=filename, metadata={"sha256": digest}
                )
                uploaded.append(file_id)
                if self.fs.get(file_id).read() != content:
                    raise ValueError("GridFS verification failed")
                manifest[filename] = {"id": file_id, "sha256": digest}
            try:
                self.db.exports.insert_one({"_id": name, "files": manifest})
            except DuplicateKeyError:
                previous = self.db.exports.find_one({"_id": name})["files"]
                if {k: v["sha256"] for k, v in previous.items()} != {
                    k: v["sha256"] for k, v in manifest.items()
                }:
                    raise ValueError("Export name is already in use") from None
            else:
                uploaded.clear()
        except (ValueError, NoFile, TypeError):
            for file_id in uploaded:
                self.fs.delete(file_id)
            raise
        for file_id in uploaded:
            self.fs.delete(file_id)

    def read(self, name):
        row = self.db.exports.find_one({"_id": name})
        if not row:
            raise KeyError("Unknown export")
        files = {}
        for filename, entry in row["files"].items():
            content = self.fs.get(entry["id"]).read()
            if sha256(content).hexdigest() != entry["sha256"]:
                raise ValueError("Damaged GridFS artifact")
            files[filename] = content
        return files


class MongoStore:
    def __init__(self, path, uri, scope):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = database(uri)
        self.scope = scope
        self.archive = Archive(self.db)

    def _transaction(self, operation):
        with self.db.client.start_session() as session:
            return session.with_transaction(operation)

    def _enqueue(self, stream, ref, data, origin, session):
        key = {"scope": self.scope, "stream": stream, "ref": ref}
        if self.db.queue.find_one(key, session=session):
            return False
        seq = self.db.counters.find_one_and_update(
            {"_id": self.scope},
            {"$inc": {"value": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
            session=session,
        )["value"]
        self.db.queue.insert_one(
            dict(key, seq=seq, payload=data, origin=origin), session=session
        )
        return True

    def enqueue(self, stream, ref, data, origin):
        if not ref or not isinstance(data, dict):
            raise ValueError("Expected a stable reference and an object")
        return self._transaction(lambda s: self._enqueue(stream, ref, data, origin, s))

    def inserted(self, stream, origin):
        return self.db.queue.count_documents(
            {"scope": self.scope, "stream": stream, "origin": origin}
        )

    def contains(self, stream, ref):
        return (
            self.db.queue.find_one(
                {"scope": self.scope, "stream": stream, "ref": ref}, {"_id": 1}
            )
            is not None
        )

    def position(self, stream):
        row = self.db.cursors.find_one({"_id": f"{self.scope}:{stream}"})
        return row["position"] if row else 0

    def begin(self, run, stream, limit, expected=None):
        if type(limit) is not int or limit < 1:
            raise ValueError("Invalid batch size")

        def freeze(session):
            key = {"_id": f"{self.scope}:{run}"}
            prior = self.db.batches.find_one(key, session=session)
            if prior:
                if prior["stream"] != stream:
                    raise ValueError("Batch belongs to another queue")
                return
            start = self.db.cursors.find_one_and_update(
                {"_id": f"{self.scope}:{stream}"},
                {"$setOnInsert": {"position": 0}},
                upsert=True,
                return_document=ReturnDocument.AFTER,
                session=session,
            )["position"]
            if expected is not None and expected != start:
                raise RuntimeError("Stale cursor")
            ids = [
                r["seq"]
                for r in self.db.queue.find(
                    {"scope": self.scope, "stream": stream, "seq": {"$gt": start}},
                    {"seq": 1},
                    session=session,
                )
                .sort("seq")
                .limit(limit)
            ]
            self.db.batches.insert_one(
                dict(key, stream=stream, start=start, ids=ids, finished=False),
                session=session,
            )

        self._transaction(freeze)

    def _batch(self, run, session=None):
        batch = self.db.batches.find_one(
            {"_id": f"{self.scope}:{run}"}, session=session
        )
        if not batch:
            raise RuntimeError("Missing batch")
        return batch

    def items(self, run):
        ids = self._batch(run)["ids"]
        return [
            (r["seq"], json.dumps(r["payload"]))
            for r in self.db.queue.find(
                {"scope": self.scope, "seq": {"$in": ids}}
            ).sort("seq")
        ]

    def snapshot(self, stage):
        coll, query = (
            (self.db.queue, {"stream": "raw"})
            if stage == "run_crawler"
            else (self.db.results, {"stage": stage})
        )
        return coll.find_one(dict(query, scope=self.scope))["payload"]

    def apply(self, run, stage, previous, worker):
        kept = 0
        for item, raw in self.items(run):
            key = {"scope": self.scope, "item": item, "stage": stage}
            row = self.db.results.find_one(key)
            if not row:
                data = json.loads(raw)
                if previous:
                    prior = self.db.results.find_one(dict(key, stage=previous))
                    if not prior:
                        raise RuntimeError("Missing upstream result")
                    data = prior["payload"]
                value = None if data is None else worker(stage, data, f"{item}:{stage}")
                if value is not None and not isinstance(value, dict):
                    raise TypeError("Worker must return an object or None")
                row = self.db.results.find_one_and_update(
                    key,
                    {"$setOnInsert": {"payload": value}},
                    upsert=True,
                    return_document=ReturnDocument.AFTER,
                )
            kept += row["payload"] is not None
        return kept

    def finish(self, run, terminal, destination):
        def publish(session):
            batch = self._batch(run, session)
            if batch["finished"]:
                return
            stream, ids, start = batch["stream"], batch["ids"], batch["start"]
            updated = self.db.cursors.update_one(
                {"_id": f"{self.scope}:{stream}", "position": start},
                {"$set": {"position": ids[-1] if ids else start}},
                session=session,
            )
            if not updated.matched_count:
                raise RuntimeError("Concurrent batch already committed")
            for item in ids:
                key = {"scope": self.scope, "item": item}
                if self.db.results.find_one(dict(key, payload=None), session=session):
                    continue
                result = self.db.results.find_one(
                    dict(key, stage=terminal), session=session
                )
                if not result:
                    raise RuntimeError("Cannot commit an incomplete batch")
                self._enqueue(
                    destination, f"{stream}:{item}", result["payload"], run, session
                )
            self.db.batches.update_one(
                {"_id": batch["_id"]}, {"$set": {"finished": True}}, session=session
            )

        self._transaction(publish)
