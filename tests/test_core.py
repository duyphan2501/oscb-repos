import importlib
import os
import sys
import tempfile
import types as pytypes
import unittest
from unittest.mock import MagicMock, patch

from scraper.convert_to_markdown import article_to_markdown, slugify
from scraper.hashing import hash_article


def _install_google_genai_stub_if_missing():
    """Allow importing Gemini modules in offline/unit-test environments where
    google-genai is not installed yet."""
    if "google.genai" in sys.modules:
        return
    try:
        import google.genai  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    google_pkg = sys.modules.setdefault("google", pytypes.ModuleType("google"))
    genai_mod = pytypes.ModuleType("google.genai")
    errors_mod = pytypes.ModuleType("google.genai.errors")
    types_mod = pytypes.ModuleType("google.genai.types")

    class APIError(Exception):
        def __init__(self, message="", code=None):
            super().__init__(message)
            self.code = code

    class _SimpleObj:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    errors_mod.APIError = APIError
    types_mod.ChunkingConfig = _SimpleObj
    types_mod.WhiteSpaceConfig = _SimpleObj
    types_mod.UploadToFileSearchStoreConfig = _SimpleObj
    types_mod.CustomMetadata = _SimpleObj
    genai_mod.types = types_mod
    genai_mod.errors = errors_mod
    google_pkg.genai = genai_mod

    sys.modules["google.genai"] = genai_mod
    sys.modules["google.genai.errors"] = errors_mod
    sys.modules["google.genai.types"] = types_mod


def setUpModule():
    _install_google_genai_stub_if_missing()


class TestHashing(unittest.TestCase):
    def test_deterministic_and_sensitive_to_metadata(self):
        base = {
            "title": "Add YouTube video",
            "html_url": "https://support.optisigns.com/hc/en-us/articles/1",
            "body": "<p>Step 1</p>",
        }
        self.assertEqual(hash_article(base), hash_article(dict(base)))
        self.assertNotEqual(hash_article(base), hash_article({**base, "title": "Updated"}))
        self.assertNotEqual(hash_article(base), hash_article({**base, "html_url": "https://x/2"}))
        self.assertNotEqual(hash_article(base), hash_article({**base, "body": "<p>Step 2</p>"}))


class TestMarkdownConversion(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("How to Add a YouTube Video?"), "how-to-add-a-youtube-video")
        self.assertEqual(len(slugify("a" * 120)), 80)
        self.assertEqual(slugify("!!!"), "")

    def test_article_to_markdown_cleans_and_preserves_structure(self):
        article = {
            "id": 42,
            "title": "YouTube Guide",
            "html_url": "https://support.optisigns.com/hc/en-us/articles/42",
            "updated_at": "2026-01-01T00:00:00Z",
            "body": (
                "<script>alert(1)</script>"
                "<style>.ad{display:none}</style>"
                "<div class='note'>Watch out!</div>"
                "<p><strong>Quick Steps</strong></p>"
                "<p>See <a href='/hc/en-us/articles/99'>related doc</a>.</p>"
                "<pre><code>optisigns --check</code></pre>"
            ),
        }
        md = article_to_markdown(article)
        self.assertIn("article_id: 42", md)
        self.assertIn("source_url: https://support.optisigns.com/hc/en-us/articles/42", md)
        self.assertNotIn("alert(1)", md)
        self.assertNotIn(".ad{display:none}", md)
        self.assertIn("> Watch out!", md)
        self.assertIn("### Quick Steps", md)
        self.assertIn("[related doc](/hc/en-us/articles/99)", md)
        self.assertIn("optisigns --check", md)

    def test_empty_or_script_only_body_returns_empty_string(self):
        base = {
            "id": 99,
            "title": "Empty",
            "html_url": "https://support.optisigns.com/hc/en-us/articles/99",
            "updated_at": "2026-01-01T00:00:00Z",
        }
        self.assertEqual(article_to_markdown({**base, "body": ""}), "")
        self.assertEqual(
            article_to_markdown({**base, "body": "<script>x()</script><style>a{}</style>"}),
            "",
        )


class TestFetchEnvHandling(unittest.TestCase):
    def test_empty_env_vars_use_defaults(self):
        with patch.dict(
            os.environ,
            {
                "MAX_ARTICLES": "",
                "ZENDESK_BASE_URL": "",
                "SEARCH_QUERY": "youtube video",
            },
            clear=False,
        ):
            import scraper.fetch_articles as fa
            importlib.reload(fa)
            self.assertEqual(fa.MAX_ARTICLES, 0)
            self.assertEqual(fa.BASE_URL, "https://support.optisigns.com")
            self.assertEqual(fa.SEARCH_QUERY, "youtube video")

    def test_search_query_is_url_encoded(self):
        import scraper.fetch_articles as fa

        captured_urls = []

        def fake_fetch(url):
            captured_urls.append(url)
            return {"results": [], "articles": [], "next_page": None}

        with patch.object(fa, "SEARCH_QUERY", "youtube & video"), patch.object(
            fa, "fetch_with_retry", side_effect=fake_fetch
        ):
            fa.fetch_all_articles()

        self.assertTrue(captured_urls)
        self.assertIn("query=youtube+%26+video", captured_urls[0])
        self.assertIn("locale=en-us", captured_urls[0])


class TestVectorStoreModules(unittest.TestCase):
    def test_remote_manifest_rebuilds_from_custom_metadata(self):
        from vectorstore.remote_manifest import get_remote_manifest

        meta_items = [
            pytypes.SimpleNamespace(key="article_id", string_value="101", numeric_value=None),
            pytypes.SimpleNamespace(key="hash", string_value="abc", numeric_value=None),
            pytypes.SimpleNamespace(key="slug", string_value="101-demo", numeric_value=None),
            pytypes.SimpleNamespace(key="source_url", string_value="https://x/101", numeric_value=None),
        ]
        doc = pytypes.SimpleNamespace(
            name="fileSearchStores/s1/documents/d1",
            custom_metadata=meta_items,
        )
        client = MagicMock()
        client.file_search_stores.documents.list.return_value = [doc]

        manifest = get_remote_manifest(client, "fileSearchStores/s1")
        self.assertEqual(
            manifest,
            {
                "101": {
                    "doc_name": "fileSearchStores/s1/documents/d1",
                    "hash": "abc",
                    "slug": "101-demo",
                    "source_url": "https://x/101",
                }
            },
        )

    def test_estimate_chunks(self):
        from vectorstore import upload

        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tmp:
            tmp.write("a" * 400)  # ~100 tokens
            short_path = tmp.name
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tmp:
            tmp.write("a" * 4000)  # ~1000 tokens
            long_path = tmp.name
        try:
            self.assertEqual(upload.estimate_chunks(short_path), 1)
            self.assertGreater(upload.estimate_chunks(long_path), 1)
        finally:
            os.remove(short_path)
            os.remove(long_path)

    def test_upload_replaces_stale_only_after_success(self):
        from vectorstore import upload

        events = []

        def fake_upload(**kwargs):
            events.append("upload")
            return pytypes.SimpleNamespace(done=True, error=None)

        def fake_delete(**kwargs):
            events.append("delete")

        client = MagicMock()
        client.file_search_stores.upload_to_file_search_store.side_effect = fake_upload
        client.file_search_stores.documents.delete.side_effect = fake_delete
        client.file_search_stores.get.return_value = pytypes.SimpleNamespace(
            active_documents_count=1
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = os.path.join(tmpdir, "101-demo.md")
            with open(md_path, "w", encoding="utf-8") as f:
                f.write("# Demo\nHello world")

            with patch.object(upload, "DOCS_DIR", tmpdir):
                res = upload.upload_changed_docs(
                    client,
                    "fileSearchStores/s1",
                    [
                        {
                            "article_id": 101,
                            "slug": "101-demo",
                            "hash": "newhash",
                            "source_url": "https://x/101",
                        }
                    ],
                    {"101": {"doc_name": "fileSearchStores/s1/documents/old"}},
                )

        self.assertEqual(events, ["upload", "delete"])
        self.assertEqual(res["uploaded"], 1)
        self.assertEqual(res["replaced"], 1)
        self.assertEqual(res["total_files_in_store"], 1)

    def test_wait_for_operation_timeout(self):
        from vectorstore.upload import _wait_for_operation

        client = MagicMock()
        pending_op = pytypes.SimpleNamespace(done=False, error=None)
        client.operations.get.return_value = pending_op

        with self.assertRaises(TimeoutError):
            _wait_for_operation(client, pending_op, timeout_seconds=0)

    def test_remote_manifest_tracks_duplicate_orphans_and_keeps_newest(self):
        from vectorstore.remote_manifest import get_remote_manifest

        def make_doc(name, article_id, doc_hash, create_time):
            return pytypes.SimpleNamespace(
                name=name,
                create_time=create_time,
                custom_metadata=[
                    pytypes.SimpleNamespace(key="article_id", string_value=article_id, numeric_value=None),
                    pytypes.SimpleNamespace(key="hash", string_value=doc_hash, numeric_value=None),
                    pytypes.SimpleNamespace(key="slug", string_value=f"{article_id}-s", numeric_value=None),
                    pytypes.SimpleNamespace(key="source_url", string_value="https://x", numeric_value=None),
                ],
            )

        client = MagicMock()
        client.file_search_stores.documents.list.return_value = [
            make_doc("s/documents/newer", "200", "h-new", "2026-02-01T00:00:00Z"),
            make_doc("s/documents/older", "200", "h-old", "2026-01-01T00:00:00Z"),
        ]

        manifest = get_remote_manifest(client, "s")
        self.assertEqual(manifest["200"]["doc_name"], "s/documents/newer")
        self.assertEqual(manifest["200"]["hash"], "h-new")
        self.assertEqual(manifest["200"]["duplicate_doc_names"], ["s/documents/older"])

    def test_cleanup_duplicate_docs_deletes_orphans(self):
        from vectorstore.upload import cleanup_duplicate_docs

        client = MagicMock()
        deleted = cleanup_duplicate_docs(
            client,
            {
                "200": {
                    "doc_name": "s/documents/newer",
                    "duplicate_doc_names": ["s/documents/old1", "s/documents/old2"],
                }
            },
        )
        self.assertEqual(deleted, 2)
        self.assertEqual(client.file_search_stores.documents.delete.call_count, 2)


class TestRetry(unittest.TestCase):
    def test_fetch_with_retry_recovers_from_503_and_network_error(self):
        import requests
        from utils import retry

        ok_res = MagicMock(status_code=200)
        ok_res.json.return_value = {"ok": True}
        err_res = MagicMock(status_code=503, headers={})

        with patch.object(
            retry.requests,
            "get",
            side_effect=[requests.Timeout("slow"), err_res, ok_res],
        ), patch.object(retry.time, "sleep"):
            result = retry.fetch_with_retry("https://example.com/api")

        self.assertEqual(result, {"ok": True})


if __name__ == "__main__":
    unittest.main()
