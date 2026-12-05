"""Tests for deterministic facts.yaml / resume.yaml matching and compliance guardrails."""

from pathlib import Path
import yaml

from backend.facts_loader import ProfileStore
from backend.memory_store import QAMemoryStore
from backend.resolver import AutofillResolver
from backend.schemas import FieldInputType, FieldSchema, ResolutionSource, ResolutionStatus
from backend.tests.conftest import OrthogonalFakeEmbedder


def test_deterministic_contact_and_links(sample_data_paths):
    facts_path, resume_path, _ = sample_data_paths
    profile = ProfileStore.from_paths(facts_path, resume_path)

    fields = [
        FieldSchema(field_id="f1", label="First Name *", input_type=FieldInputType.TEXT),
        FieldSchema(field_id="f2", label="Last Name *", input_type=FieldInputType.TEXT),
        FieldSchema(field_id="f3", label="Email Address", input_type=FieldInputType.EMAIL),
        FieldSchema(field_id="f4", label="LinkedIn Profile", input_type=FieldInputType.URL),
        FieldSchema(field_id="f5", label="Current Company", input_type=FieldInputType.TEXT),
        FieldSchema(field_id="f6", label="Graduation Year", input_type=FieldInputType.TEXT),
    ]
    resolved = {f.field_id: profile.resolve_deterministic(f) for f in fields}

    assert resolved["f1"].value == "Alex"
    assert resolved["f1"].status == ResolutionStatus.EXACT
    assert resolved["f1"].source == ResolutionSource.FACTS

    assert resolved["f2"].value == "Rivera"
    assert resolved["f3"].value == "alex.rivera@example.com"
    assert resolved["f4"].value == "https://www.linkedin.com/in/alex-rivera-example"
    assert resolved["f5"].value == "Northstar Systems"
    assert resolved["f5"].source == ResolutionSource.RESUME
    assert resolved["f6"].value == "2021"


def test_work_authorization_and_sponsorship_strict_matching(sample_data_paths):
    facts_path, resume_path, _ = sample_data_paths
    profile = ProfileStore.from_paths(facts_path, resume_path)

    auth_field = FieldSchema(
        field_id="auth",
        label="Are you legally authorized to work in the United States?",
        input_type=FieldInputType.RADIO,
        options=["Yes, I am authorized", "No, I am not authorized"],
    )
    sponsor_field = FieldSchema(
        field_id="sponsor",
        label="Will you now or in the future require visa sponsorship?",
        input_type=FieldInputType.SELECT,
        options=["Yes", "No"],
    )
    eeo_field = FieldSchema(
        field_id="gender",
        label="Gender",
        input_type=FieldInputType.SELECT,
        options=["Female", "Male", "Prefer not to say"],
    )

    auth_res = profile.resolve_deterministic(auth_field)
    sponsor_res = profile.resolve_deterministic(sponsor_field)
    eeo_res = profile.resolve_deterministic(eeo_field)

    assert auth_res.status == ResolutionStatus.EXACT
    assert auth_res.value == "Yes, I am authorized"

    assert sponsor_res.status == ResolutionStatus.EXACT
    assert sponsor_res.value == "No"

    assert eeo_res.status == ResolutionStatus.EXACT
    assert eeo_res.value == "Prefer not to say"


def test_missing_compliance_fact_never_falls_back_to_rag(sample_data_paths, tmp_path: Path):
    _, resume_path, db_path = sample_data_paths
    empty_facts = tmp_path / "empty_facts.yaml"
    empty_facts.write_text(yaml.safe_dump({}), encoding="utf-8")

    profile = ProfileStore.from_paths(empty_facts, resume_path)
    embedder = OrthogonalFakeEmbedder()
    embedder.set_vector("are you legally authorized to work in the us", [1.0, 0.0, 0.0, 0.0])
    memory = QAMemoryStore(db_path, embedder)
    memory.upsert("Are you legally authorized to work in the US?", "Yes")

    resolver = AutofillResolver(profile=profile, memory=memory)
    res = resolver.resolve_field(
        FieldSchema(
            field_id="auth",
            label="Are you legally authorized to work in the US?",
            input_type=FieldInputType.SELECT,
            options=["Yes", "No"],
        )
    )
    memory.close()

    assert res.status == ResolutionStatus.NEEDS_REVIEW
    assert res.value is None


def test_ambiguous_compliance_option_flags_needs_review(sample_data_paths):
    facts_path, resume_path, _ = sample_data_paths
    profile = ProfileStore.from_paths(facts_path, resume_path)

    res = profile.resolve_deterministic(
        FieldSchema(
            field_id="auth_weird",
            label="Are you legally authorized to work in the US?",
            input_type=FieldInputType.SELECT,
            options=["Citizen or Permanent Resident", "Work Permit Holder"],
        )
    )
    assert res.status == ResolutionStatus.NEEDS_REVIEW
    assert res.value is None


def test_general_dropdown_fuzzy_matching_and_cutoff(sample_data_paths):
    facts_path, resume_path, _ = sample_data_paths
    profile = ProfileStore.from_paths(facts_path, resume_path, fuzzy_option_threshold=0.80)

    good = profile.resolve_deterministic(
        FieldSchema(
            field_id="mode",
            label="Work Mode Preference",
            input_type=FieldInputType.SELECT,
            options=["Remote", "Hybrid (3 days onsite)", "Onsite"],
        )
    )
    assert good.status == ResolutionStatus.EXACT
    assert good.value == "Hybrid (3 days onsite)"

    bad = profile.resolve_deterministic(
        FieldSchema(
            field_id="mode_bad",
            label="Work Mode Preference",
            input_type=FieldInputType.SELECT,
            options=["Travel 100%", "Field Operations"],
        )
    )
    assert bad.status == ResolutionStatus.NEEDS_REVIEW
    assert bad.value is None
