import math
import os
import time
from google.genai import types

from utils.retry import gemini_with_retry

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")

# Explicit default chunking derived from `scripts/token_stats.py` across the
# 30 scraped articles (min 227, median 889, mean 1,074, max 3,635 tokens).
# Kept as the single source of truth for both the upload request AND the local
# chunk-count estimate below.
DEFAULT_CHUNK_SIZE = 500
DEFAULT_CHUNK_OVERLAP = 50

CUSTOM_CHUNK_SIZE = (os.environ.get("CHUNK_SIZE_TOKENS") or "").strip()
CUSTOM_CHUNK_OVERLAP = (os.environ.get("CHUNK_OVERLAP_TOKENS") or "").strip()

ESTIMATE_CHUNK_SIZE = int(CUSTOM_CHUNK_SIZE) if CUSTOM_CHUNK_SIZE else DEFAULT_CHUNK_SIZE
ESTIMATE_CHUNK_OVERLAP = int(CUSTOM_CHUNK_OVERLAP) if CUSTOM_CHUNK_OVERLAP else DEFAULT_CHUNK_OVERLAP

if ESTIMATE_CHUNK_SIZE <= 0:
    raise ValueError("CHUNK_SIZE_TOKENS must be greater than 0")
if ESTIMATE_CHUNK_OVERLAP < 0:
    raise ValueError("CHUNK_OVERLAP_TOKENS must not be negative")
if ESTIMATE_CHUNK_OVERLAP >= ESTIMATE_CHUNK_SIZE:
    raise ValueError("CHUNK_OVERLAP_TOKENS must be smaller than CHUNK_SIZE_TOKENS")

CHUNKING_CONFIG = types.ChunkingConfig(
    white_space_config=types.WhiteSpaceConfig(
        max_tokens_per_chunk=ESTIMATE_CHUNK_SIZE,
        max_overlap_tokens=ESTIMATE_CHUNK_OVERLAP,
    )
)

STEP = ESTIMATE_CHUNK_SIZE - ESTIMATE_CHUNK_OVERLAP
POLL_INTERVAL_SECONDS = 3
OPERATION_TIMEOUT_SECONDS = int(os.environ.get("OPERATION_TIMEOUT_SECONDS") or "120")


def estimate_tokens(text: str) -> int:
    """Lightweight token approximation (~4 chars/token) without external tokenizer deps."""
    if not text:
        return 0
    return math.ceil(len(text) / 4)


def estimate_chunks(file_path: str) -> int:
    """Estimate chunk count for reporting purposes only — Gemini does not
    return an exact chunk count via the API."""
    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()

    tokens = estimate_tokens(text)

    if tokens <= ESTIMATE_CHUNK_SIZE:
        return 1

    return math.ceil((tokens - ESTIMATE_CHUNK_SIZE) / STEP) + 1


def _wait_for_operation(client, operation, timeout_seconds: int = OPERATION_TIMEOUT_SECONDS):
    deadline = time.monotonic() + timeout_seconds
    while not operation.done:
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"Gemini upload operation timed out after {timeout_seconds}s"
            )
        time.sleep(POLL_INTERVAL_SECONDS)
        operation = gemini_with_retry(lambda op=operation: client.operations.get(op))
    if getattr(operation, "error", None):
        raise RuntimeError(f"Gemini upload operation failed: {operation.error}")
    return operation


def cleanup_duplicate_docs(client, remote_manifest: dict) -> int:
    """Delete orphan duplicate documents left behind by earlier partial deletes."""
    cleaned = 0
    for article_id, entry in remote_manifest.items():
        for doc_name in entry.get("duplicate_doc_names", []):
            try:
                gemini_with_retry(
                    lambda name=doc_name: client.file_search_stores.documents.delete(
                        name=name,
                        config={"force": True},
                    )
                )
                cleaned += 1
            except Exception as e:
                print(
                    f"Warning: could not delete duplicate document {doc_name} "
                    f"for article {article_id}: {e}"
                )
    return cleaned


def upload_changed_docs(
    client,
    store_name: str,
    changed_items: list[dict],
    remote_manifest: dict,
) -> dict:
    """Upload changed Markdown files to a Gemini File Search Store.

    Uploads and indexes the new version first, then deletes the stale document
    for that article_id so existing docs stay searchable if an upload fails.
    """
    uploaded = 0
    replaced = 0
    estimated_chunks = 0

    for item in changed_items:
        file_path = os.path.join(DOCS_DIR, f"{item['slug']}.md")
        if not os.path.exists(file_path):
            continue

        config = types.UploadToFileSearchStoreConfig(
            display_name=item["slug"],
            mime_type="text/markdown",
            custom_metadata=[
                types.CustomMetadata(key="article_id", string_value=str(item["article_id"])),
                types.CustomMetadata(key="hash", string_value=item["hash"]),
                types.CustomMetadata(key="slug", string_value=item["slug"]),
                types.CustomMetadata(key="source_url", string_value=item["source_url"]),
            ],
            chunking_config=CHUNKING_CONFIG,
        )

        operation = gemini_with_retry(
            lambda fp=file_path, cfg=config: client.file_search_stores.upload_to_file_search_store(
                file_search_store_name=store_name,
                file=fp,
                config=cfg,
            )
        )
        _wait_for_operation(client, operation)

        uploaded += 1
        estimated_chunks += estimate_chunks(file_path)

        # Delete stale document only after the new version finishes indexing.
        existing = remote_manifest.get(str(item["article_id"]))
        if existing and existing.get("doc_name"):
            doc_name = existing["doc_name"]
            try:
                gemini_with_retry(
                    lambda name=doc_name: client.file_search_stores.documents.delete(
                        name=name,
                        config={"force": True},
                    )
                )
                replaced += 1
            except Exception as e:
                print(f"Warning: could not delete stale document for article {item['article_id']}: {e}")

    store = gemini_with_retry(lambda: client.file_search_stores.get(name=store_name))
    total_docs = getattr(store, "active_documents_count", None) or 0

    return {
        "uploaded": uploaded,
        "replaced": replaced,
        "estimated_chunks": estimated_chunks,
        "total_files_in_store": total_docs,
    }
