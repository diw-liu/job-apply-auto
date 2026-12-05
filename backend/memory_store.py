"""Local SQLite + sqlite-vec semantic Q&A memory store."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Protocol, Sequence

import sqlite_vec

from backend.facts_loader import normalize_text
from backend.schemas import FieldInputType


class Embedder(Protocol):
    """Protocol for text embedding providers (real SentenceTransformer or test double)."""

    @property
    def dim(self) -> int: ...

    def encode(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    """Lazy-loading local SentenceTransformer embedder (all-MiniLM-L6-v2)."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2", dim: int = 384):
        self._model_name = model_name
        self._dim = dim
        self._model = None

    @property
    def dim(self) -> int:
        return self._dim

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            try:
                self._model = SentenceTransformer(self._model_name, local_files_only=True)
            except Exception:
                self._model = SentenceTransformer(self._model_name)
        return self._model

    def warmup(self) -> None:
        self._get_model()

    def encode(self, text: str) -> list[float]:
        vec = self._get_model().encode(text, normalize_embeddings=True)
        return [float(x) for x in vec.tolist()]


@dataclass
class MemoryMatch:
    record_id: int
    question: str
    normalized_question: str
    answer: str | list[str]
    similarity: float
    input_type: str


class QAMemoryStore:
    """Persistent SQLite + sqlite-vec Q&A store with upsert and cosine search."""

    def __init__(self, db_path: Path, embedder: Embedder):
        self.db_path = db_path
        self.embedder = embedder
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = self._connect()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        return conn

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS qa_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                normalized_question TEXT NOT NULL UNIQUE,
                answer_json TEXT NOT NULL,
                input_type TEXT NOT NULL,
                options_json TEXT NOT NULL,
                section_context TEXT,
                page_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS qa_vectors USING vec0(
                record_id INTEGER PRIMARY KEY,
                embedding float[{self.embedder.dim}] distance_metric=cosine
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM qa_records").fetchone()
        return int(row["cnt"]) if row else 0

    def upsert(
        self,
        question: str,
        answer: str | list[str],
        *,
        normalized_question: str | None = None,
        input_type: FieldInputType | str = FieldInputType.TEXT,
        options: Sequence[str] = (),
        section_context: str | None = None,
        page_url: str | None = None,
    ) -> tuple[int, str]:
        norm_q = normalize_text(normalized_question or question)
        if not norm_q:
            raise ValueError("Question cannot be empty after normalization")

        now = datetime.now(timezone.utc).isoformat()
        answer_json = json.dumps(answer)
        options_json = json.dumps(list(options))
        input_type_str = input_type.value if isinstance(input_type, FieldInputType) else str(input_type)
        embedding = self.embedder.encode(norm_q)
        serialized_vec = sqlite_vec.serialize_float32(embedding)

        existing = self._conn.execute(
            "SELECT id FROM qa_records WHERE normalized_question = ?",
            (norm_q,),
        ).fetchone()

        if existing is not None:
            record_id = int(existing["id"])
            self._conn.execute(
                """
                UPDATE qa_records
                SET question = ?, answer_json = ?, input_type = ?, options_json = ?,
                    section_context = ?, page_url = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    question,
                    answer_json,
                    input_type_str,
                    options_json,
                    section_context,
                    page_url,
                    now,
                    record_id,
                ),
            )
            self._conn.execute(
                "DELETE FROM qa_vectors WHERE record_id = ?",
                (record_id,),
            )
        else:
            cur = self._conn.execute(
                """
                INSERT INTO qa_records (
                    question, normalized_question, answer_json, input_type,
                    options_json, section_context, page_url, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    question,
                    norm_q,
                    answer_json,
                    input_type_str,
                    options_json,
                    section_context,
                    page_url,
                    now,
                    now,
                ),
            )
            record_id = int(cur.lastrowid)

        self._conn.execute(
            "INSERT INTO qa_vectors (record_id, embedding) VALUES (?, ?)",
            (record_id, serialized_vec),
        )
        self._conn.commit()
        return record_id, norm_q

    def search(self, question: str, top_k: int = 3) -> list[MemoryMatch]:
        norm_q = normalize_text(question)
        if not norm_q or self.count() == 0:
            return []

        query_vec = self.embedder.encode(norm_q)
        serialized = sqlite_vec.serialize_float32(query_vec)

        rows = self._conn.execute(
            """
            SELECT
                v.record_id,
                v.distance,
                r.question,
                r.normalized_question,
                r.answer_json,
                r.input_type
            FROM qa_vectors v
            JOIN qa_records r ON r.id = v.record_id
            WHERE v.embedding MATCH ? AND k = ?
            ORDER BY v.distance ASC
            """,
            (serialized, min(top_k, self.count())),
        ).fetchall()

        matches: list[MemoryMatch] = []
        for row in rows:
            # sqlite-vec cosine distance = 1 - cosine_similarity
            similarity = max(0.0, min(1.0, 1.0 - float(row["distance"])))
            matches.append(
                MemoryMatch(
                    record_id=int(row["record_id"]),
                    question=str(row["question"]),
                    normalized_question=str(row["normalized_question"]),
                    answer=json.loads(row["answer_json"]),
                    similarity=round(similarity, 4),
                    input_type=str(row["input_type"]),
                )
            )
        return matches
