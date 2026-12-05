"""Runtime configuration for the local autofill backend."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_prefix="AUTOFILL_",
        extra="ignore",
    )

    facts_path: Path = PROJECT_ROOT / "data" / "facts.yaml"
    resume_path: Path = PROJECT_ROOT / "data" / "resume.yaml"
    db_path: Path = PROJECT_ROOT / "data" / "qa_memory.db"

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    rag_threshold: float = 0.85
    fuzzy_option_threshold: float = 0.80

    llm_provider: Literal["none", "ollama", "gemini"] = "none"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    cors_origins: list[str] = ["*"]


settings = Settings()
