import argparse
import os
import sys
from dotenv import load_dotenv
from google import genai


def inspect_store(client: genai.Client, store_name: str, show_all: bool = False) -> dict:
    """Inspect a Gemini File Search Store and print indexed documents + metadata."""
    store = client.file_search_stores.get(name=store_name)
    docs = list(client.file_search_stores.documents.list(parent=store_name))

    print(f"Store        : {store.name}")
    print(f"Display Name : {getattr(store, 'display_name', '')}")
    print(
        f"Counts       : active={getattr(store, 'active_documents_count', 0)} "
        f"pending={getattr(store, 'pending_documents_count', 0)} "
        f"failed={getattr(store, 'failed_documents_count', 0)}"
    )
    print(f"Size         : {getattr(store, 'size_bytes', 0)} bytes")
    print(f"Documents    : {len(docs)} listed")
    print("-" * 72)

    visible = docs if show_all else docs[:10]
    for idx, doc in enumerate(visible, start=1):
        meta = {
            m.key: (m.string_value if m.string_value is not None else m.numeric_value)
            for m in (getattr(doc, "custom_metadata", None) or [])
        }
        short_hash = (meta.get("hash") or "")[:8]
        print(
            f"{idx:2d}. {doc.display_name} | state={doc.state} | "
            f"{getattr(doc, 'size_bytes', 0)}B | id={meta.get('article_id')} | "
            f"hash={short_hash}..."
        )

    if not show_all and len(docs) > 10:
        print(f"... ({len(docs) - 10} more; pass --all to print every document)")

    return {
        "store_name": store.name,
        "active": getattr(store, "active_documents_count", 0) or 0,
        "listed": len(docs),
    }


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Inspect Gemini File Search Store contents.")
    parser.add_argument("--all", action="store_true", help="Print all documents in the store")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY")
    store_name = os.environ.get("FILE_SEARCH_STORE_NAME")
    if not api_key or not store_name:
        sys.exit("GEMINI_API_KEY and FILE_SEARCH_STORE_NAME must be set in .env")

    client = genai.Client(api_key=api_key)
    inspect_store(client, store_name, show_all=args.all)


if __name__ == "__main__":
    main()

