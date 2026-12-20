import os
import random
import time
from google.genai.errors import APIError
import requests

MAX_RETRY_ATTEMPTS = int(os.environ.get("MAX_RETRY_ATTEMPTS") or "5")
RETRYABLE_HTTP_STATUS = {429, 500, 502, 503, 504}


def _backoff_seconds(attempt: int) -> float:
    return min(2 ** attempt, 30) + random.uniform(0, 1)


def _parse_retry_after(header_value: str | None, attempt: int) -> float:
    if header_value:
        try:
            return max(float(header_value), 0.0)
        except ValueError:
            pass
    return _backoff_seconds(attempt)


def gemini_with_retry(fn):
    """Retry a zero-arg callable on transient Gemini 429/5xx errors."""
    for attempt in range(1, MAX_RETRY_ATTEMPTS + 1):
        try:
            return fn()
        except APIError as e:
            code = getattr(e, "code", None)
            if code not in RETRYABLE_HTTP_STATUS or attempt == MAX_RETRY_ATTEMPTS:
                raise
            wait = _backoff_seconds(attempt)
            print(
                f"Gemini API error ({code}), retrying in {wait:.1f}s "
                f"(attempt {attempt}/{MAX_RETRY_ATTEMPTS})"
            )
            time.sleep(wait)


def fetch_with_retry(url: str):
    """GET JSON with retry on HTTP 429/5xx and transient network errors."""
    for attempt in range(1, MAX_RETRY_ATTEMPTS + 1):
        try:
            res = requests.get(url, timeout=30)
        except requests.RequestException as e:
            if attempt == MAX_RETRY_ATTEMPTS:
                raise
            wait = _backoff_seconds(attempt)
            print(
                f"Network error ({e}), retrying in {wait:.1f}s "
                f"(attempt {attempt}/{MAX_RETRY_ATTEMPTS})"
            )
            time.sleep(wait)
            continue

        if res.status_code in RETRYABLE_HTTP_STATUS and attempt < MAX_RETRY_ATTEMPTS:
            wait = (
                _parse_retry_after(res.headers.get("Retry-After"), attempt)
                if res.status_code == 429
                else _backoff_seconds(attempt)
            )
            print(
                f"HTTP {res.status_code} from {url}, retrying in {wait:.1f}s "
                f"(attempt {attempt}/{MAX_RETRY_ATTEMPTS})"
            )
            time.sleep(wait)
            continue

        res.raise_for_status()
        return res.json()
