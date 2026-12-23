import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from mneme.sources.adapters import orangemanga


class OrangeMangaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.response = Mock()
        self.response.status_code = 200
        self.response.raise_for_status.return_value = None
        self.response.json.return_value = {
            "manga": {"id": "m1", "slug": "obra-teste", "title": "Obra Teste",
                      "coverUrl": "https://img.test/capa.webp", "genres": ["Drama"]},
            "chapters": [{"number": 2, "pageCount": 3}, {"number": 1, "pageCount": 2}],
        }
        controller = SimpleNamespace(
            ensure_allowed=lambda: None,
            execute_with_retry=lambda label, operation, **kw: operation(),
            activate_block=Mock(),
        )
        self.core = SimpleNamespace(
            REQUEST_CONTROLLER=controller, DAILY_BUDGET=object(),
            requests=SimpleNamespace(get=Mock(return_value=self.response)),
            HEADERS={}, CONFIG={"timeouts": {"http_seconds": 10}},
            RETRYABLE_NETWORK_ERRORS=(),
            download_work=Mock(return_value={"status": "ok"}),
            verify_work=Mock(return_value={"ok": True}),
            reconcile_work=Mock(return_value={"ok": True}),
        )
        self.adapter = orangemanga.create_adapter({"core": self.core})

    def test_url_matching_rejects_other_hosts_and_non_work_pages(self):
        self.assertTrue(self.adapter.matches_url("https://orangemanga.com/obra/obra-teste"))
        self.assertTrue(self.adapter.matches_url("https://orangemanga.com/obra/reading/obra-teste/capitulo/2"))
        self.assertFalse(self.adapter.matches_url("https://example.com/obra/obra-teste"))
        self.assertFalse(self.adapter.matches_url("https://orangemanga.com/explorar"))

    def test_map_uses_api_and_normalizes_chapters(self):
        result = self.adapter.get_map("https://orangemanga.com/obra/obra-teste")
        self.assertEqual(result["nome"], "Obra Teste")
        self.assertEqual([c["numero"] for c in result["capitulos"]], [1, 2])
        self.assertEqual(result["capitulos"][0]["id"], "1")

    def test_pages_are_cached_and_returned_in_order(self):
        payload = {"chapter": {"pages": [
            {"order": 2, "url": "https://img.test/2.webp"},
            {"order": 1, "url": "https://img.test/1.webp"},
        ]}}
        self.response.json.return_value = payload
        with tempfile.TemporaryDirectory() as td:
            urls = orangemanga.api_pages(self.core, {"id": "2", "numero": 2, "slug": "obra-teste"}, Path(td))
            self.assertEqual(urls, ["https://img.test/1.webp", "https://img.test/2.webp"])
            self.assertTrue((Path(td) / "api_cache" / "2.json").is_file())

    def test_catalog_search_uses_confirmed_search_endpoint_and_returns_cover(self):
        self.response.json.return_value = {
            "items": [{
                "id": "m1", "slug": "solo-leveling", "title": "Solo Leveling",
                "coverUrl": "https://orangemanga-storage.rocketstudio.tech/orangemanga/covers/m1/capa.webp",
                "origin": "manhwa_kr", "status": "completed", "genres": ["acao"],
                "latestChapterNumber": 200,
            }],
            "total": 1,
        }
        result = self.adapter.search_catalog("Solo")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["url"], "https://orangemanga.com/obra/solo-leveling")
        self.assertEqual(result[0]["cover_url"], self.response.json.return_value["items"][0]["coverUrl"])
        self.assertEqual(result[0]["external_id"], "m1")
        requested_url = self.core.requests.get.call_args.args[0]
        self.assertEqual(requested_url, "https://api.orangemanga.com/api/catalog/mangas?search=Solo&pageSize=24")

    def test_catalog_search_encodes_query(self):
        self.response.json.return_value = {"items": [], "total": 0}
        self.adapter.search_catalog("Solo Leveling & mais")
        requested_url = self.core.requests.get.call_args.args[0]
        self.assertIn("search=Solo+Leveling+%26+mais", requested_url)

    def test_download_delegates_to_core_with_source_page_provider(self):
        work = {"url": "https://orangemanga.com/obra/obra-teste", "nome": "Obra Teste"}
        self.adapter.download(work, interval=(1, 2), engine="native", fallback_playwright=False)
        kwargs = self.core.download_work.call_args.kwargs
        self.assertEqual(kwargs["interval"], (1, 2))
        self.assertTrue(callable(kwargs["pages_provider"]))
        self.assertEqual(kwargs["engine"], "native")


if __name__ == "__main__":
    unittest.main()
