"""Document storage: local disk, the app's own database, or a private Supabase Storage bucket."""
from __future__ import annotations

import httpx
from sqlalchemy.exc import IntegrityError

from .config import get_settings


def storage_key(sha256: str) -> str:
    """Named by content hash, never by the user's filename."""
    return f"{sha256[:2]}/{sha256}.pdf"


def _save_in_database(key: str, data: bytes) -> None:
    from .db import get_session_factory
    from .models import StoredDocument

    session = get_session_factory()()
    try:
        if session.get(StoredDocument, key) is None:
            session.add(StoredDocument(key=key, data=data, size=len(data)))
            session.commit()
    except IntegrityError:
        # The same file stored by a simultaneous upload: the content is identical by its hash.
        session.rollback()
    finally:
        session.close()


def _load_from_database(key: str) -> bytes:
    from .db import get_session_factory
    from .models import StoredDocument

    session = get_session_factory()()
    try:
        document = session.get(StoredDocument, key)
        if document is None:
            raise FileNotFoundError(key)
        return document.data
    finally:
        session.close()


def save_document(key: str, data: bytes) -> None:
    settings = get_settings()
    if settings.storage_backend == "database":
        _save_in_database(key, data)
        return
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
    if settings.storage_backend == "database":
        return _load_from_database(key)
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
