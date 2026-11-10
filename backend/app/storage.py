"""Document storage: local disk, or a private Supabase Storage bucket."""
from __future__ import annotations

import httpx

from .config import get_settings


def storage_key(sha256: str) -> str:
    """Named by content hash, never by the user's filename."""
    return f"{sha256[:2]}/{sha256}.pdf"


def save_document(key: str, data: bytes) -> None:
    settings = get_settings()
    if settings.storage_backend == "supabase":
        response = httpx.post(
            f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.supabase_bucket}/{key}",
            headers=_supabase_headers() | {"content-type": "application/pdf", "x-upsert": "true"},
            content=data, timeout=30,
        )
        response.raise_for_status()
        return
    path = settings.documents_dir / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def load_document(key: str) -> bytes:
    settings = get_settings()
    if settings.storage_backend == "supabase":
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/storage/v1/object/authenticated/{settings.supabase_bucket}/{key}",
            headers=_supabase_headers(), timeout=30,
        )
        response.raise_for_status()
        return response.content
    return (settings.documents_dir / key).read_bytes()


def _supabase_headers() -> dict[str, str]:
    key = get_settings().supabase_service_key
    if key is None:
        raise RuntimeError("SUPABASE_SERVICE_KEY is not configured")
    token = key.get_secret_value()
    if token.startswith("sb_secret_"):
        return {"apikey": token}
    return {"authorization": f"Bearer {token}", "apikey": token}
