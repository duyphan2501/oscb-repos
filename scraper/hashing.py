import hashlib
import json


def hash_article(article: dict) -> str:
    payload = json.dumps(
        {
            "title": article.get("title", ""),
            "html_url": article.get("html_url", ""),
            "body": article.get("body") or "",
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()