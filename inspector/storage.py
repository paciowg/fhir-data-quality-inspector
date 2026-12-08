"""SQLite metadata with per-run evidence directories, for one local worker."""
from __future__ import annotations

import json
from contextlib import contextmanager
import sqlite3
import uuid

from .common import RUNTIME, now


class Store:
    def __init__(self, root=RUNTIME):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.db = root / "inspections.sqlite3"
        with self.connect() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, created TEXT, state TEXT, stage TEXT, request TEXT, result TEXT)")
            connection.execute("UPDATE jobs SET state='failed', stage='interrupted on restart' WHERE state IN ('queued','running')")

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.db)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def create(self, request):
        run_id = uuid.uuid4().hex
        with self.connect() as connection:
            connection.execute("INSERT INTO jobs VALUES (?,?,?,?,?,NULL)", (run_id, now(), "queued", "queued", json.dumps(request)))
        self.folder(run_id).mkdir(parents=True)
        return run_id

    def folder(self, run_id):
        if len(run_id) != 32 or any(c not in "0123456789abcdef" for c in run_id):
            raise ValueError("Invalid run identifier")
        return self.root / "runs" / run_id

    def update(self, run_id, state, stage, result=None):
        with self.connect() as connection:
            connection.execute("UPDATE jobs SET state=?,stage=?,result=? WHERE id=?", (state, stage, json.dumps(result) if result is not None else None, run_id))

    def get(self, run_id):
        self.folder(run_id)
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE id=?", (run_id,)).fetchone()
        if not row:
            return None
        value = dict(row)
        value["request"] = json.loads(value["request"])
        value["result"] = json.loads(value["result"]) if value["result"] else None
        return value

    def list(self):
        with self.connect() as connection:
            return [dict(row) for row in connection.execute("SELECT id,created,state,stage FROM jobs ORDER BY created DESC LIMIT 100")]
