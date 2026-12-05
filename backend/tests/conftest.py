"""Shared fixtures for backend unit and API tests."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
import yaml

from backend.memory_store import SentenceTransformerEmbedder


class OrthogonalFakeEmbedder:
    """Deterministic 4-dim embedder for exact cosine threshold testing."""

    dim = 4

    def __init__(self, vectors: dict[str, list[float]] | None = None):
        self._vectors = vectors or {}

    def set_vector(self, normalized_text: str, vec: list[float]) -> None:
        norm = math.sqrt(sum(x * x for x in vec))
        self._vectors[normalized_text] = [x / norm for x in vec]

    def encode(self, text: str) -> list[float]:
        if text in self._vectors:
            return self._vectors[text]
        # Deterministic fallback hash vector
        vals = [float((sum(ord(c) for c in text) % 7) + 1), 1.0, 0.5, 0.25]
        norm = math.sqrt(sum(x * x for x in vals))
        return [x / norm for x in vals]


@pytest.fixture(scope="session")
def real_embedder() -> SentenceTransformerEmbedder:
    return SentenceTransformerEmbedder(
        model_name="sentence-transformers/all-MiniLM-L6-v2",
        dim=384,
    )


@pytest.fixture
def sample_data_paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    facts = {
        "identity": {
            "first_name": "Alex",
            "last_name": "Rivera",
            "full_name": "Alex Rivera",
            "email": "alex.rivera@example.com",
            "phone": "+1-555-014-8821",
            "city": "San Francisco",
            "state": "CA",
            "country": "United States",
        },
        "links": {
            "linkedin": "https://www.linkedin.com/in/alex-rivera-example",
            "github": "https://github.com/alex-rivera-example",
        },
        "work_authorization": {
            "authorized_us": True,
            "require_sponsorship": False,
            "willing_to_relocate": True,
            "work_mode_preference": "Hybrid",
        },
        "compensation": {
            "desired_salary_usd": "165000",
        },
        "eeo": {
            "gender": "Decline to self-identify",
            "veteran_status": "I am not a protected veteran",
        },
    }
    resume = {
        "summary": "Backend and full-stack software engineer with 5 years of Python and TypeScript experience.",
        "education": [
            {
                "institution": "UC Berkeley",
                "degree": "B.S.",
                "field_of_study": "Computer Science",
                "graduation_year": "2021",
            }
        ],
        "experience": [
            {
                "company": "Northstar Systems",
                "title": "Senior Software Engineer",
                "start_date": "2023-04",
                "end_date": "Present",
                "highlights": ["Built FastAPI services and SQLite vector search pipelines."],
            }
        ],
        "skills": {"languages": ["Python", "TypeScript", "SQL"]},
    }
    facts_path = tmp_path / "facts.yaml"
    resume_path = tmp_path / "resume.yaml"
    db_path = tmp_path / "qa_memory.db"
    facts_path.write_text(yaml.safe_dump(facts), encoding="utf-8")
    resume_path.write_text(yaml.safe_dump(resume), encoding="utf-8")
    return facts_path, resume_path, db_path
