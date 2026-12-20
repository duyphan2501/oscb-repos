import os
import sys
from datetime import datetime, UTC
from time import perf_counter
from google import genai

from dotenv import load_dotenv
load_dotenv()

from scraper.convert_to_markdown import article_to_markdown, slugify
from scraper.fetch_articles import fetch_all_articles
from scraper.hashing import hash_article
from vectorstore.remote_manifest import get_remote_manifest
from vectorstore.upload import cleanup_duplicate_docs, upload_changed_docs


DOCS_DIR = os.path.join(os.path.dirname(__file__), "docs")


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def scrape(client: genai.Client, store_name: str) -> tuple[list[dict], dict]:
    os.makedirs(DOCS_DIR, exist_ok=True)

    print(f"[{now()}] Starting Zendesk synchronization...")

    articles = fetch_all_articles()

    print(f"[{now()}] Fetched {len(articles)} published articles.")

    remote_manifest = get_remote_manifest(client, store_name)

    changed_items = []

    added = 0
    updated = 0
    skipped = 0

    for article in articles:
        article_id = str(article["id"])
        article_hash = hash_article(article)
        base_slug = slugify(article["title"])
        slug = f"{article_id}-{base_slug}" if base_slug else f"article-{article_id}"

        existing = remote_manifest.get(article_id)

        if existing and existing.get("hash") == article_hash:
            skipped += 1
            continue

        markdown = article_to_markdown(article)
        if not markdown:
            print(f"[{now()}] Skipping empty article {article_id}: {article.get('title', '')}")
            skipped += 1
            continue

        with open(
            os.path.join(DOCS_DIR, f"{slug}.md"),
            "w",
            encoding="utf-8",
        ) as f:
            f.write(markdown)

        changed_items.append(
            {
                "article_id": article["id"],
                "slug": slug,
                "hash": article_hash,
                "source_url": article["html_url"],
            }
        )

        if existing:
            updated += 1
        else:
            added += 1

    print(
        f"[{now()}] Sync summary | "
        f"fetched={len(articles)} "
        f"added={added} "
        f"updated={updated} "
        f"skipped={skipped}"
    )

    return changed_items, remote_manifest


def run():
    started = perf_counter()

    store_name = os.environ.get("FILE_SEARCH_STORE_NAME")

    if not store_name:
        raise RuntimeError("FILE_SEARCH_STORE_NAME environment variable is required")

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is required")

    client = genai.Client(api_key=api_key)

    changed_items, remote_manifest = scrape(client, store_name)

    duplicates_cleaned = cleanup_duplicate_docs(client, remote_manifest)
    if duplicates_cleaned:
        print(f"[{now()}] Cleaned up {duplicates_cleaned} duplicate/orphan document(s).")

    if not changed_items:
        duration = perf_counter() - started

        print(
            f"[{now()}] No changes detected. "
            f"Upload skipped. "
            f"duration={duration:.2f}s"
        )
        return

    print(
        f"[{now()}] Uploading {len(changed_items)} changed article(s) "
        f"to Gemini File Search Store..."
    )

    result = upload_changed_docs(
        client,
        store_name,
        changed_items,
        remote_manifest,
    )

    duration = perf_counter() - started

    print(
        f"[{now()}] Upload completed | "
        f"files_embedded={result['uploaded']} "
        f"estimated_chunks={result['estimated_chunks']} "
        f"files_replaced={result['replaced']} "
        f"store_files={result['total_files_in_store']} "
        f"duration={duration:.2f}s"
    )

    print(f"[{now()}] Daily synchronization completed successfully.")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        print(f"[{now()}] Job failed | error={e}", file=sys.stderr)
        sys.exit(1)