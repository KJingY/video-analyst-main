from __future__ import annotations

from pathlib import Path
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── gRPC ──────────────────────────────────────────────────────────────────
    grpc_host: str = "127.0.0.1"
    grpc_port: int = Field(default=50051, ge=1024, le=65535)
    grpc_max_workers: int = Field(default=10, ge=1, le=64)

    # ── Storage ───────────────────────────────────────────────────────────────
    db_path: Path = Path("~/.local/share/video-analyst/data.db")
    upload_dir: Path = Path("~/.local/share/video-analyst/uploads")
    output_dir: Path = Path("~/.local/share/video-analyst/output")

    # ── Models ────────────────────────────────────────────────────────────────
    model_cache_dir: Path = Path("~/.cache/video-analyst/models")
    hf_hub_offline: bool = False
    openvino_device: str = "AUTO"

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = "INFO"
    log_format: str = "console"  # "json" | "console"

    # ── Agent behaviour ───────────────────────────────────────────────────────
    clarification_threshold: float = Field(default=0.40, ge=0.0, le=1.0)

    # ── Upload limits ─────────────────────────────────────────────────────────
    max_upload_size_mb: int = Field(default=500, ge=1)
    allowed_mime_types: list[str] = Field(
        default_factory=lambda: ["video/mp4", "video/quicktime", "video/x-msvideo"]
    )

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in valid:
            raise ValueError(f"log_level must be one of {valid}")
        return upper

    @field_validator("log_format")
    @classmethod
    def _validate_log_format(cls, v: str) -> str:
        if v not in ("json", "console"):
            raise ValueError("log_format must be 'json' or 'console'")
        return v

    @model_validator(mode="after")
    def _expand_and_create_paths(self) -> "Settings":
        self.db_path = self.db_path.expanduser()
        self.upload_dir = self.upload_dir.expanduser()
        self.output_dir = self.output_dir.expanduser()
        self.model_cache_dir = self.model_cache_dir.expanduser()
        for d in (self.db_path.parent, self.upload_dir, self.output_dir, self.model_cache_dir):
            d.mkdir(parents=True, exist_ok=True)
        return self

    @property
    def grpc_address(self) -> str:
        return f"{self.grpc_host}:{self.grpc_port}"

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
