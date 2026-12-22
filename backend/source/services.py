# backend/source/services.py
"""Business-layer helpers for evidence ingestion.

Moved OUT of source/views.py (ARCH): integrity_tasks (Celery) imports the
hasher — business logic in a view module forces workers to import the whole
view module and invites circular imports.

Views may call services; services never import views.
"""
import hashlib


def compute_source_sha256(path: str, chunk_size: int = 8 * 1024 * 1024) -> str:
    """Stream-hash the evidence image (never loads it fully in memory)."""
    sha = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            sha.update(chunk)
    return sha.hexdigest()
