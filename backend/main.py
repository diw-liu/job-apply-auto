"""FastAPI local backend server for job application autofill and memory learning."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import Settings, settings as default_settings
from backend.facts_loader import ProfileStore
from backend.llm_fallback import Drafter, build_drafter
from backend.memory_store import Embedder, QAMemoryStore, SentenceTransformerEmbedder
from backend.resolver import AutofillResolver
from backend.schemas import (
    AutofillRequest,
    AutofillResponse,
    HealthResponse,
    LearnBatchRequest,
    LearnBatchResponse,
    LearnRequest,
    LearnResponse,
)


def create_app(
    app_settings: Settings | None = None,
    *,
    embedder: Embedder | None = None,
    drafter: Drafter | None = None,
) -> FastAPI:
    cfg = app_settings or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        profile = ProfileStore.from_paths(
            cfg.facts_path,
            cfg.resume_path,
            fuzzy_option_threshold=cfg.fuzzy_option_threshold,
        )
        active_embedder = embedder or SentenceTransformerEmbedder(
            model_name=cfg.embedding_model,
            dim=cfg.embedding_dim,
        )
        if hasattr(active_embedder, "warmup"):
            active_embedder.warmup()
        memory = QAMemoryStore(cfg.db_path, active_embedder)
        active_drafter = drafter or build_drafter(cfg)
        resolver = AutofillResolver(
            profile=profile,
            memory=memory,
            drafter=active_drafter,
            rag_threshold=cfg.rag_threshold,
            fuzzy_option_threshold=cfg.fuzzy_option_threshold,
        )
        app.state.settings = cfg
        app.state.profile = profile
        app.state.memory = memory
        app.state.resolver = resolver
        try:
            yield
        finally:
            memory.close()

    app = FastAPI(
        title="Local RAG Job Application Autofiller",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            memory_count=app.state.memory.count(),
            llm_provider=app.state.settings.llm_provider,
        )

    @app.post("/autofill", response_model=AutofillResponse)
    def autofill(req: AutofillRequest) -> AutofillResponse:
        # Reload YAML files per request so edits to facts.yaml/resume.yaml apply immediately.
        app.state.profile = ProfileStore.from_paths(
            app.state.settings.facts_path,
            app.state.settings.resume_path,
            fuzzy_option_threshold=app.state.settings.fuzzy_option_threshold,
        )
        app.state.resolver.profile = app.state.profile
        results = app.state.resolver.resolve_all(req.fields)
        return AutofillResponse(results=results)

    @app.post("/learn", response_model=LearnResponse)
    def learn(req: LearnRequest) -> LearnResponse:
        record_id, norm_q = app.state.memory.upsert(
            question=req.question,
            answer=req.answer,
            normalized_question=req.normalized_question,
            input_type=req.input_type,
            options=req.options,
            section_context=req.section_context,
            page_url=req.page_url,
        )
        return LearnResponse(
            status="learned",
            record_id=record_id,
            normalized_question=norm_q,
        )

    @app.post("/learn/batch", response_model=LearnBatchResponse)
    def learn_batch(req: LearnBatchRequest) -> LearnBatchResponse:
        records: list[LearnResponse] = []
        for item in req.items:
            record_id, norm_q = app.state.memory.upsert(
                question=item.question,
                answer=item.answer,
                normalized_question=item.normalized_question,
                input_type=item.input_type,
                options=item.options,
                section_context=item.section_context,
                page_url=item.page_url,
            )
            records.append(
                LearnResponse(
                    status="learned",
                    record_id=record_id,
                    normalized_question=norm_q,
                )
            )
        return LearnBatchResponse(learned=len(records), records=records)

    return app


app = create_app()
