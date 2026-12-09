from __future__ import annotations
"""SQLite-backed task records and append-only lifecycle events.

SQLite is suitable for the single-process foundation. Multi-worker deployments
must move this interface to a shared database before being enabled.
"""
import json
import sqlite3
from pathlib import Path
from typing import Iterable
from uuid import UUID

from .tasking import TaskRecord, TaskStatus


class TaskNotFoundError(LookupError):
    pass


class SQLiteTaskStore:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS task_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS idx_task_events_task ON task_events(task_id, event_id)")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def create(self, task: TaskRecord) -> TaskRecord:
        payload = task.model_dump_json()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO tasks(task_id, payload, created_at) VALUES (?, ?, ?)",
                (str(task.task_id), payload, task.created_at.isoformat()),
            )
            connection.execute(
                "INSERT INTO task_events(task_id, event_type, payload, created_at) VALUES (?, ?, ?, ?)",
                (str(task.task_id), "task.created", payload, task.created_at.isoformat()),
            )
        return task

    def get(self, task_id: UUID) -> TaskRecord:
        with self._connect() as connection:
            row = connection.execute("SELECT payload FROM tasks WHERE task_id = ?", (str(task_id),)).fetchone()
        if row is None:
            raise TaskNotFoundError(str(task_id))
        return TaskRecord.model_validate_json(row["payload"])

    def list(self, limit: int = 50) -> list[TaskRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [TaskRecord.model_validate_json(row["payload"]) for row in rows]

    def update(self, task: TaskRecord, event_type: str) -> TaskRecord:
        payload = task.model_dump_json()
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE tasks SET payload = ? WHERE task_id = ?",
                (payload, str(task.task_id)),
            )
            if cursor.rowcount == 0:
                raise TaskNotFoundError(str(task.task_id))
            connection.execute(
                "INSERT INTO task_events(task_id, event_type, payload, created_at) VALUES (?, ?, ?, ?)",
                (str(task.task_id), event_type, payload, task.created_at.isoformat()),
            )
        return task

    def events(self, task_id: UUID) -> list[dict]:
        with self._connect() as connection:
            exists = connection.execute("SELECT 1 FROM tasks WHERE task_id = ?", (str(task_id),)).fetchone()
            if exists is None:
                raise TaskNotFoundError(str(task_id))
            rows = connection.execute(
                "SELECT event_id, event_type, payload, created_at FROM task_events WHERE task_id = ? ORDER BY event_id",
                (str(task_id),),
            ).fetchall()
        return [dict(row) for row in rows]
