from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://knowledge:knowledge@localhost:5432/knowledge"
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = Field(default="industrial_pages_v2", pattern=r"^[a-zA-Z0-9_-]+$")
    qdrant_api_key: SecretStr | None = None
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: SecretStr = SecretStr("")
    s3_bucket: str = "knowledge-documents"
    s3_region: str = "us-east-1"
    session_secret: SecretStr = SecretStr("")
    app_origin: str = "http://localhost:3000"
    secure_cookies: bool | None = None
    enable_demo_auth: bool = False
    oidc_issuer: str = ""
    oidc_backchannel: str = ""
    oidc_client_id: str = "knowledge"
    oidc_client_secret: SecretStr | None = None
    oidc_redirect_uri: str = ""
    requests_per_minute: int = Field(default=240, ge=10)
    max_upload_mb: int = Field(default=15, ge=1, le=50)
    workspace_max_documents: int = Field(default=500, ge=1, le=10_000)
    workspace_max_storage_mb: int = Field(default=2048, ge=1)
    workspace_max_pending: int = Field(default=32, ge=1, le=200)
    max_pdf_pages: int = Field(default=200, ge=1, le=500)
    chunk_words: int = Field(default=180, ge=30, le=350)
    chunk_overlap: int = Field(default=35, ge=0, le=150)
    processor: Literal["pymupdf", "docling"] = "pymupdf"
    ocr_enabled: bool = True
    ocr_languages: str = Field(default="eng+swe", pattern=r"^[a-z]{3}(?:\+[a-z]{3}){0,3}$")
    ocr_max_pages: int = Field(default=60, ge=1, le=200)
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_revision: str | None = None
    rerank_model: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
    rerank_revision: str | None = None
    inference_threads: int = Field(default=2, ge=1, le=8)
    generation_mode: Literal["extractive", "ollama", "hosted"] = "extractive"
    generation_timeout_s: float = Field(default=90, ge=10, le=180)
    generation_threads: int = Field(default=2, ge=1, le=16)
    generation_parallel: int = Field(default=1, ge=1, le=8)
    generation_context_tokens: int = Field(default=1536, ge=768, le=8192)
    generation_output_tokens: int = Field(default=48, ge=16, le=256)
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    hosted_model_url: str = ""
    hosted_model_api_key: SecretStr | None = None
    hosted_model: str = ""
    hosted_model_ca_file: Path | None = None
    input_cost_per_million: float | None = None
    output_cost_per_million: float | None = None
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "http://localhost:3100"
    ui_dist: Path | None = None
    evaluation_path: Path = ROOT / "evaluation/results/benchmark.json"

    @field_validator("ollama_url", mode="before")
    @classmethod
    def default_blank_ollama_url(cls, value):
        return "http://localhost:11434" if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def validate_settings(self):
        if self.chunk_overlap >= self.chunk_words:
            raise ValueError("chunk_overlap must be smaller than chunk_words")
        if self.generation_mode == "hosted" and not (
            self.hosted_model_url.startswith("https://") and self.hosted_model and self.hosted_model_api_key
        ):
            raise ValueError("Hosted generation requires an HTTPS URL, key, and model")
        return self

    @property
    def cookie_secure(self) -> bool:
        return self.app_origin.startswith("https://") or bool(self.secure_cookies)


@lru_cache
def settings() -> Settings:
    return Settings()
