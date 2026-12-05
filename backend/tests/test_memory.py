"""Tests for sqlite-vec semantic memory retrieval, threshold cutoffs, and upserts."""

import math

from backend.facts_loader import ProfileStore
from backend.memory_store import QAMemoryStore
from backend.resolver import AutofillResolver
from backend.schemas import FieldInputType, FieldSchema, ResolutionSource, ResolutionStatus
from backend.tests.conftest import OrthogonalFakeEmbedder


def test_real_minilm_semantic_retrieval(sample_data_paths, real_embedder):
    facts_path, resume_path, db_path = sample_data_paths
    memory = QAMemoryStore(db_path, real_embedder)
    memory.upsert(
        "Why do you want to work at this company?",
        "I enjoy building reliable local-first developer tools and Python data systems.",
    )
    # Near-identical phrasing should score above 0.85
    matches = memory.search("Why do you want to work at our company?", top_k=1)
    assert len(matches) == 1
    assert matches[0].similarity >= 0.85
    assert "local-first developer tools" in matches[0].answer

    # Unrelated question should score well below 0.85
    unrelated = memory.search("What is your favorite programming language for embedded firmware?", top_k=1)
    assert len(unrelated) == 1
    assert unrelated[0].similarity < 0.85
    memory.close()


def test_rag_threshold_cutoff_exact_boundary(sample_data_paths):
    facts_path, resume_path, db_path = sample_data_paths
    profile = ProfileStore.from_paths(facts_path, resume_path)
    embedder = OrthogonalFakeEmbedder()

    # Base vector [1, 0, 0, 0]
    embedder.set_vector("describe a challenging backend project", [1.0, 0.0, 0.0, 0.0])
    # cos(theta) = 0.88 > 0.85
    sin_88 = math.sqrt(1.0 - 0.88**2)
    embedder.set_vector("tell us about a hard backend system you built", [0.88, sin_88, 0.0, 0.0])
    # cos(theta) = 0.80 < 0.85
    sin_80 = math.sqrt(1.0 - 0.80**2)
    embedder.set_vector("describe your leadership philosophy", [0.80, sin_80, 0.0, 0.0])

    memory = QAMemoryStore(db_path, embedder)
    memory.upsert("Describe a challenging backend project", "Scaled FastAPI ingestion to 12k rpm.")
    resolver = AutofillResolver(profile=profile, memory=memory, rag_threshold=0.85)

    hit = resolver.resolve_field(
        FieldSchema(
            field_id="q1",
            label="Tell us about a hard backend system you built",
            input_type=FieldInputType.TEXTAREA,
        )
    )
    assert hit.status == ResolutionStatus.RAG_MATCH
    assert hit.source == ResolutionSource.QA_MEMORY
    assert hit.confidence >= 0.85
    assert hit.value == "Scaled FastAPI ingestion to 12k rpm."

    miss = resolver.resolve_field(
        FieldSchema(
            field_id="q2",
            label="Describe your leadership philosophy",
            input_type=FieldInputType.TEXTAREA,
        )
    )
    assert miss.status == ResolutionStatus.NEEDS_REVIEW
    assert miss.value is None
    memory.close()


def test_learn_upsert_overwrites_previous_answer(sample_data_paths, real_embedder):
    _, _, db_path = sample_data_paths
    memory = QAMemoryStore(db_path, real_embedder)

    id1, _ = memory.upsert("Pronouns", "They/Them")
    id2, _ = memory.upsert("Pronouns *", "He/Him")

    assert id1 == id2
    assert memory.count() == 1
    matches = memory.search("Pronouns", top_k=1)
    assert matches[0].answer == "He/Him"
    memory.close()
