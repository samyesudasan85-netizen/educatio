"""SQLite persistence for the Educatio AI study workspace."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any


class Database:
    """Small SQLite repository for workspace content and student activity."""

    def __init__(self, path: str | Path = "edu_tracker.db") -> None:
        self._connection = sqlite3.connect(
            str(path), check_same_thread=False, timeout=30
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._lock = threading.RLock()
        self._initialize()

    def _initialize(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            extracted_text TEXT NOT NULL,
            uploaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS chat_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS activity_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_type TEXT NOT NULL,
            details TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS escalations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
        with self._lock, self._connection:
            self._connection.executescript(schema)
            self._migrate_legacy_escalations()
            row = self._connection.execute(
                "SELECT id FROM folders ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                self._connection.execute(
                    "INSERT INTO folders (name) VALUES (?)", ("General",)
                )

    def _migrate_legacy_escalations(self) -> None:
        columns = {
            row["name"]
            for row in self._connection.execute("PRAGMA table_info(escalations)")
        }
        if {"id", "question", "reason", "created_at"}.issubset(columns):
            return
        if not {"question", "reason"}.issubset(columns):
            raise RuntimeError("The existing escalations table has an unsupported schema.")

        legacy_table = "escalations_legacy_migration"
        self._connection.execute(
            f"ALTER TABLE escalations RENAME TO {legacy_table}"
        )
        self._connection.execute(
            """
            CREATE TABLE escalations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        created_at = "created_at" if "created_at" in columns else "CURRENT_TIMESTAMP"
        self._connection.execute(
            "INSERT INTO escalations (question, reason, created_at) "
            f"SELECT question, reason, {created_at} "
            f"FROM {legacy_table} ORDER BY rowid"
        )
        self._connection.execute(f"DROP TABLE {legacy_table}")

    @staticmethod
    def _dict_rows(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
        return [dict(row) for row in rows]

    def _insert(self, query: str, values: tuple[Any, ...]) -> int:
        with self._lock, self._connection:
            cursor = self._connection.execute(query, values)
            return int(cursor.lastrowid)

    def _update(self, query: str, values: tuple[Any, ...]) -> bool:
        with self._lock, self._connection:
            cursor = self._connection.execute(query, values)
            return cursor.rowcount > 0

    def _fetch_all(self, query: str, values: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(query, values).fetchall()
            return self._dict_rows(rows)

    def _delete(self, query: str, values: tuple[Any, ...]) -> bool:
        return self._update(query, values)

    def create_folder(self, name: str) -> int:
        return self._insert("INSERT INTO folders (name) VALUES (?)", (name.strip(),))

    def list_folders(self) -> list[dict[str, Any]]:
        return self._fetch_all("SELECT * FROM folders ORDER BY name COLLATE NOCASE, id")

    def rename_folder(self, folder_id: int, name: str) -> bool:
        return self._update(
            "UPDATE folders SET name = ? WHERE id = ?", (name.strip(), folder_id)
        )

    def delete_folder(self, folder_id: int) -> bool:
        deleted = self._delete("DELETE FROM folders WHERE id = ?", (folder_id,))
        if deleted:
            with self._lock, self._connection:
                remaining = self._connection.execute(
                    "SELECT 1 FROM folders LIMIT 1"
                ).fetchone()
                if remaining is None:
                    self._connection.execute(
                        "INSERT INTO folders (name) VALUES (?)", ("General",)
                    )
        return deleted

    def save_document(self, folder_id: int, filename: str, extracted_text: str) -> int:
        return self._insert(
            "INSERT INTO documents (folder_id, filename, extracted_text) "
            "VALUES (?, ?, ?)",
            (folder_id, filename, extracted_text),
        )

    def list_documents(self, folder_id: int | None = None) -> list[dict[str, Any]]:
        if folder_id is None:
            return self._fetch_all(
                "SELECT * FROM documents ORDER BY uploaded_at DESC, id DESC"
            )
        return self._fetch_all(
            "SELECT * FROM documents WHERE folder_id = ? "
            "ORDER BY uploaded_at DESC, id DESC",
            (folder_id,),
        )

    def rename_document(self, document_id: int, filename: str) -> bool:
        return self._update(
            "UPDATE documents SET filename = ?, extracted_text = "
            "REPLACE(extracted_text, '[Source: ' || filename || ' | Page', "
            "'[Source: ' || ? || ' | Page') WHERE id = ?",
            (filename.strip(), filename.strip(), document_id),
        )

    def move_document(self, document_id: int, folder_id: int) -> bool:
        return self._update(
            "UPDATE documents SET folder_id = ? WHERE id = ?",
            (folder_id, document_id),
        )

    def delete_document(self, document_id: int) -> bool:
        return self._delete("DELETE FROM documents WHERE id = ?", (document_id,))

    def create_chat_session(self, folder_id: int, title: str = "New chat") -> int:
        return self._insert(
            "INSERT INTO chat_sessions (folder_id, title) VALUES (?, ?)",
            (folder_id, title.strip()),
        )

    def list_chat_sessions(
        self, folder_id: int | None = None
    ) -> list[dict[str, Any]]:
        if folder_id is None:
            return self._fetch_all(
                "SELECT * FROM chat_sessions ORDER BY created_at DESC, id DESC"
            )
        return self._fetch_all(
            "SELECT * FROM chat_sessions WHERE folder_id = ? "
            "ORDER BY created_at DESC, id DESC",
            (folder_id,),
        )

    def rename_chat_session(self, session_id: int, title: str) -> bool:
        return self._update(
            "UPDATE chat_sessions SET title = ? WHERE id = ?",
            (title.strip(), session_id),
        )

    def move_chat_session(self, session_id: int, folder_id: int) -> bool:
        return self._update(
            "UPDATE chat_sessions SET folder_id = ? WHERE id = ?",
            (folder_id, session_id),
        )

    def delete_chat_session(self, session_id: int) -> bool:
        return self._delete("DELETE FROM chat_sessions WHERE id = ?", (session_id,))

    def append_chat_message(self, session_id: int, role: str, content: str) -> int:
        return self._insert(
            "INSERT INTO chat_messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content),
        )

    def fetch_chat_messages(self, session_id: int) -> list[dict[str, Any]]:
        return self._fetch_all(
            "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        )

    def log_activity(self, action_type: str, details: str) -> int:
        return self._insert(
            "INSERT INTO activity_history (action_type, details) VALUES (?, ?)",
            (action_type, details),
        )

    def fetch_activity_history(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetch_all(
            "SELECT * FROM activity_history ORDER BY id DESC LIMIT ?", (limit,)
        )

    def log_escalation(self, question: str, reason: str) -> int:
        return self._insert(
            "INSERT INTO escalations (question, reason) VALUES (?, ?)",
            (question, reason),
        )

    def fetch_escalations(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetch_all(
            "SELECT * FROM escalations ORDER BY id DESC LIMIT ?", (limit,)
        )

    def close(self) -> None:
        with self._lock:
            self._connection.close()
