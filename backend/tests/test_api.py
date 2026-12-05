"""FastAPI endpoint tests for /health, /autofill, /learn, and Tier 3 LLM drafting."""

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.schemas import FieldSchema


class StubDrafter:
    def __init__(self, reply: str | None = "Drafted strictly from resume.yaml."):
        self.reply = reply
        self.calls: list[str] = []

    def draft(self, field: FieldSchema, context: dict) -> str | None:
        self.calls.append(field.field_id)
        return self.reply


def test_autofill_and_learn_roundtrip(sample_data_paths, real_embedder):
    facts_path, resume_path, db_path = sample_data_paths
    cfg = Settings(
        facts_path=facts_path,
        resume_path=resume_path,
        db_path=db_path,
        llm_provider="none",
    )
    app = create_app(cfg, embedder=real_embedder)

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["memory_count"] == 0

        # 1. Unknown question initially returns needs_review alongside exact facts
        autofill_1 = client.post(
            "/autofill",
            json={
                "page_url": "https://jobs.example.com/apply",
                "ats_platform": "generic",
                "fields": [
                    {"field_id": "email", "label": "Email", "input_type": "email"},
                    {
                        "field_id": "github_custom",
                        "label": "What open-source project are you most proud of?",
                        "input_type": "textarea",
                    },
                ],
            },
        )
        assert autofill_1.status_code == 200
        res1 = {r["field_id"]: r for r in autofill_1.json()["results"]}
        assert res1["email"]["status"] == "exact"
        assert res1["email"]["value"] == "alex.rivera@example.com"
        assert res1["github_custom"]["status"] == "needs_review"
        assert res1["github_custom"]["value"] is None

        # 2. User answers the question -> POST /learn persists it
        learn_resp = client.post(
            "/learn",
            json={
                "question": "What open-source project are you most proud of?",
                "answer": "I built a local-first RAG job application autofiller with sqlite-vec.",
                "input_type": "textarea",
            },
        )
        assert learn_resp.status_code == 200
        assert learn_resp.json()["status"] == "learned"

        # 3. Subsequent /autofill with paraphrased prompt retrieves rag_match
        autofill_2 = client.post(
            "/autofill",
            json={
                "page_url": "https://jobs.example.com/apply-2",
                "ats_platform": "greenhouse",
                "fields": [
                    {
                        "field_id": "oss",
                        "label": "Which open-source project are you proudest of?",
                        "input_type": "textarea",
                    }
                ],
            },
        )
        assert autofill_2.status_code == 200
        res2 = autofill_2.json()["results"][0]
        assert res2["status"] == "rag_match"
        assert res2["source"] == "qa_memory"
        assert "sqlite-vec" in res2["value"]


def test_tier3_llm_draft_only_for_unseen_free_text(sample_data_paths, real_embedder):
    facts_path, resume_path, db_path = sample_data_paths
    # Remove sponsorship from facts to ensure compliance fields NEVER invoke LLM drafter
    import yaml

    facts = yaml.safe_load(facts_path.read_text(encoding="utf-8"))
    del facts["work_authorization"]["require_sponsorship"]
    facts_path.write_text(yaml.safe_dump(facts), encoding="utf-8")

    cfg = Settings(
        facts_path=facts_path,
        resume_path=resume_path,
        db_path=db_path,
    )
    stub = StubDrafter("I have 5 years of Python and TypeScript experience at Northstar Systems.")
    app = create_app(cfg, embedder=real_embedder, drafter=stub)

    with TestClient(app) as client:
        resp = client.post(
            "/autofill",
            json={
                "fields": [
                    {
                        "field_id": "sponsor",
                        "label": "Will you require visa sponsorship?",
                        "input_type": "text",
                    },
                    {
                        "field_id": "why_role",
                        "label": "Tell us why you are excited about this backend engineering role.",
                        "input_type": "textarea",
                    },
                ]
            },
        )
        assert resp.status_code == 200
        by_id = {r["field_id"]: r for r in resp.json()["results"]}
        assert by_id["sponsor"]["status"] == "needs_review"
        assert by_id["why_role"]["status"] == "draft"
        assert by_id["why_role"]["source"] == "llm"
        assert stub.calls == ["why_role"]


def test_learn_batch_persists_multiple_items(sample_data_paths, real_embedder):
    facts_path, resume_path, db_path = sample_data_paths
    cfg = Settings(facts_path=facts_path, resume_path=resume_path, db_path=db_path)
    app = create_app(cfg, embedder=real_embedder)

    with TestClient(app) as client:
        resp = client.post(
            "/learn/batch",
            json={
                "items": [
                    {"question": "T-shirt size", "answer": "M", "input_type": "select"},
                    {"question": "Preferred pronouns", "answer": "They/Them", "input_type": "text"},
                ]
            },
        )
        assert resp.status_code == 200
        assert resp.json()["learned"] == 2
        health = client.get("/health").json()
        assert health["memory_count"] == 2
