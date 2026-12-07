"""Runtime configuration for Crivo (local Antigravity mode and Docker multi-user mode)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = DEFAULT_REPO_ROOT / "data"

AGENT_USER_ID = "user_agent_antigravity"
AGENT_USERNAME = "agent:antigravity"
AGENT_EMAIL = "antigravity@crivo.agent"
AGENT_DISPLAY_NAME = "Antigravity (AI Reviewer)"

LOCAL_OWNER_DEFAULT_ID = "user_local_owner"


DEFAULT_LOCAL_OWNER_PASSWORD = "crivo-local-owner"


def _resolve_jwt_secret(
    data_dir: Path,
    explicit_secret: str | None = None,
    *,
    environment: Literal["local", "production"] = "local",
) -> str:
    """Resolve JWT signing key. Production fails closed without a strong (>=32-byte) secret."""
    candidate = (explicit_secret or os.getenv("CRIVO_JWT_SECRET") or "").strip()
    if environment == "production":
        if not candidate or len(candidate.encode("utf-8")) < 32:
            raise ValueError(
                "Production mode (CRIVO_ENV=production) requires CRIVO_JWT_SECRET with at least 32 bytes."
            )
        return candidate

    if candidate:
        if len(candidate.encode("utf-8")) < 32:
            # Local dev convenience only; never used in production
            return candidate.ljust(32, "0")
        return candidate

    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / ".jwt_secret"
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if len(stored.encode("utf-8")) >= 32:
            return stored

    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    return generated


@dataclass(frozen=True, slots=True)
class CrivoSettings:
    """Immutable configuration container for database, storage, JWT, and bootstrap accounts."""

    data_dir: Path
    db_path: Path
    pdfs_dir: Path
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7  # 7 days
    owner_username: str = "owner"
    owner_email: str = "owner@crivo.local"
    owner_display_name: str = "Local Owner"
    owner_password: str = DEFAULT_LOCAL_OWNER_PASSWORD
    environment: Literal["local", "production"] = "local"
    cors_origins: tuple[str, ...] = (
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )
    app_base_url: str = "http://127.0.0.1:8000"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Crivo SLR <noreply@crivo.local>"
    smtp_use_tls: bool = True
    library_dir: Path = DEFAULT_DATA_DIR / "library"
    library_max_file_bytes: int = 50 * 1024 * 1024
    library_user_quota_bytes: int = 500 * 1024 * 1024
    library_dedup_by_hash: bool = True
    pdf_max_file_bytes: int = 50 * 1024 * 1024
    pdf_max_pages: int = 500
    pdf_max_extracted_chars: int = 5_000_000
    pdf_extract_timeout_seconds: float = 30.0
    pdf_ocr_min_chars_per_page: int = 25

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: Path | str | None = None,
        db_path: Path | str | None = None,
        jwt_secret: str | None = None,
        jwt_expire_minutes: int | None = None,
        library_max_file_bytes: int | None = None,
        library_user_quota_bytes: int | None = None,
        library_dedup_by_hash: bool | None = None,
        pdf_max_file_bytes: int | None = None,
        pdf_max_pages: int | None = None,
        pdf_max_extracted_chars: int | None = None,
        pdf_extract_timeout_seconds: float | None = None,
        pdf_ocr_min_chars_per_page: int | None = None,
        environment: Literal["local", "production"] | None = None,
        owner_password: str | None = None,
        cors_origins: tuple[str, ...] | None = None,
    ) -> CrivoSettings:
        raw_env = (environment or os.getenv("CRIVO_ENV") or "local").strip().lower()
        if raw_env not in ("local", "production"):
            raise ValueError(f"Unsupported CRIVO_ENV '{raw_env}'. Use 'local' or 'production'.")
        resolved_env: Literal["local", "production"] = raw_env  # type: ignore[assignment]

        resolved_owner_pw = (
            owner_password
            if owner_password is not None
            else os.getenv("CRIVO_OWNER_PASSWORD", "")
        )
        if resolved_env == "production":
            if (
                not resolved_owner_pw
                or resolved_owner_pw == DEFAULT_LOCAL_OWNER_PASSWORD
                or len(resolved_owner_pw) < 12
            ):
                raise ValueError(
                    "Production mode requires an explicit CRIVO_OWNER_PASSWORD (>= 12 chars, non-default)."
                )
        elif not resolved_owner_pw:
            resolved_owner_pw = DEFAULT_LOCAL_OWNER_PASSWORD

        raw_cors = os.getenv("CRIVO_CORS_ORIGINS", "").strip()
        resolved_cors = (
            cors_origins
            if cors_origins is not None
            else (
                tuple(o.strip() for o in raw_cors.split(",") if o.strip())
                if raw_cors
                else (
                    "http://127.0.0.1:8000",
                    "http://localhost:8000",
                    "http://127.0.0.1:5173",
                    "http://localhost:5173",
                )
            )
        )
        resolved_data_dir = Path(
            data_dir or os.getenv("CRIVO_DATA_DIR") or DEFAULT_DATA_DIR
        ).resolve()
        resolved_data_dir.mkdir(parents=True, exist_ok=True)

        resolved_db_path = Path(
            db_path or os.getenv("CRIVO_DB_PATH") or (resolved_data_dir / "crivo.db")
        ).resolve()
        resolved_db_path.parent.mkdir(parents=True, exist_ok=True)

        resolved_pdfs_dir = (resolved_data_dir / "pdfs").resolve()
        resolved_pdfs_dir.mkdir(parents=True, exist_ok=True)

        resolved_library_dir = (resolved_data_dir / "library").resolve()
        resolved_library_dir.mkdir(parents=True, exist_ok=True)

        max_lib_bytes = (
            library_max_file_bytes
            if library_max_file_bytes is not None
            else int(os.getenv("CRIVO_LIBRARY_MAX_FILE_BYTES", str(50 * 1024 * 1024)))
        )
        quota_lib_bytes = (
            library_user_quota_bytes
            if library_user_quota_bytes is not None
            else int(os.getenv("CRIVO_LIBRARY_USER_QUOTA_BYTES", str(500 * 1024 * 1024)))
        )
        dedup_lib_hash = (
            library_dedup_by_hash
            if library_dedup_by_hash is not None
            else os.getenv("CRIVO_LIBRARY_DEDUP_BY_HASH", "true").strip().lower()
            not in ("0", "false", "no")
        )

        expire_minutes = (
            jwt_expire_minutes
            if jwt_expire_minutes is not None
            else int(os.getenv("CRIVO_JWT_EXPIRE_MINUTES", str(60 * 24 * 7)))
        )

        return cls(
            data_dir=resolved_data_dir,
            db_path=resolved_db_path,
            pdfs_dir=resolved_pdfs_dir,
            jwt_secret=_resolve_jwt_secret(
                resolved_data_dir, jwt_secret, environment=resolved_env
            ),
            jwt_algorithm=os.getenv("CRIVO_JWT_ALGORITHM", "HS256"),
            jwt_expire_minutes=expire_minutes,
            owner_username=os.getenv("CRIVO_OWNER_USERNAME", "owner").strip(),
            owner_email=os.getenv("CRIVO_OWNER_EMAIL", "owner@crivo.local").strip(),
            owner_display_name=os.getenv("CRIVO_OWNER_DISPLAY_NAME", "Local Owner").strip(),
            owner_password=resolved_owner_pw,
            environment=resolved_env,
            cors_origins=resolved_cors,
            app_base_url=os.getenv("CRIVO_APP_URL", "http://127.0.0.1:8000").strip().rstrip("/"),
            smtp_host=os.getenv("CRIVO_SMTP_HOST", "").strip(),
            smtp_port=int(os.getenv("CRIVO_SMTP_PORT", "587")),
            smtp_user=os.getenv("CRIVO_SMTP_USER", "").strip(),
            smtp_password=os.getenv("CRIVO_SMTP_PASSWORD", ""),
            smtp_from=os.getenv("CRIVO_SMTP_FROM", "Crivo SLR <noreply@crivo.local>").strip(),
            smtp_use_tls=os.getenv("CRIVO_SMTP_USE_TLS", "true").strip().lower()
            not in ("0", "false", "no"),
            library_dir=resolved_library_dir,
            library_max_file_bytes=max_lib_bytes,
            library_user_quota_bytes=quota_lib_bytes,
            library_dedup_by_hash=dedup_lib_hash,
            pdf_max_file_bytes=(
                pdf_max_file_bytes
                if pdf_max_file_bytes is not None
                else int(os.getenv("CRIVO_PDF_MAX_FILE_BYTES", str(50 * 1024 * 1024)))
            ),
            pdf_max_pages=(
                pdf_max_pages
                if pdf_max_pages is not None
                else int(os.getenv("CRIVO_PDF_MAX_PAGES", "500"))
            ),
            pdf_max_extracted_chars=(
                pdf_max_extracted_chars
                if pdf_max_extracted_chars is not None
                else int(os.getenv("CRIVO_PDF_MAX_EXTRACTED_CHARS", "5000000"))
            ),
            pdf_extract_timeout_seconds=(
                pdf_extract_timeout_seconds
                if pdf_extract_timeout_seconds is not None
                else float(os.getenv("CRIVO_PDF_EXTRACT_TIMEOUT_SECONDS", "30.0"))
            ),
            pdf_ocr_min_chars_per_page=(
                pdf_ocr_min_chars_per_page
                if pdf_ocr_min_chars_per_page is not None
                else int(os.getenv("CRIVO_PDF_OCR_MIN_CHARS_PER_PAGE", "25"))
            ),
        )
