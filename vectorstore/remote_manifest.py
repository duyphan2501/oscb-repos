from utils.retry import gemini_with_retry


def _metadata_to_dict(custom_metadata) -> dict:
    result = {}
    for entry in custom_metadata or []:
        key = getattr(entry, "key", None)
        if not key:
            continue
        str_val = getattr(entry, "string_value", None)
        num_val = getattr(entry, "numeric_value", None)
        result[key] = str_val if str_val is not None else num_val
    return result


def _doc_sort_key(doc) -> str:
    """Sort key to pick the newest document when duplicates exist."""
    create_time = getattr(doc, "create_time", None)
    return str(create_time) if create_time is not None else ""


def get_remote_manifest(client, store_name: str) -> dict:
    """Rebuild the in-memory manifest from custom metadata stored in Gemini File Search.

    When multiple documents share the same article_id (e.g. an earlier delete failed),
    keeps the newest document as primary and records older copies under
    `duplicate_doc_names` so callers can clean them up.
    """
    grouped: dict[str, list] = {}
    docs = gemini_with_retry(
        lambda: list(client.file_search_stores.documents.list(parent=store_name))
    )

    for doc in docs:
        meta = _metadata_to_dict(getattr(doc, "custom_metadata", None))
        article_id = meta.get("article_id")
        if article_id:
            grouped.setdefault(str(article_id), []).append((doc, meta))

    manifest = {}
    for article_id, entries in grouped.items():
        # Preserve insertion order for ties; newest create_time comes last.
        entries.sort(key=lambda pair: _doc_sort_key(pair[0]))
        primary_doc, primary_meta = entries[-1]
        record = {
            "doc_name": primary_doc.name,
            "hash": primary_meta.get("hash"),
            "slug": primary_meta.get("slug"),
            "source_url": primary_meta.get("source_url"),
        }
        if len(entries) > 1:
            record["duplicate_doc_names"] = [d.name for d, _ in entries[:-1]]
        manifest[article_id] = record

    return manifest
