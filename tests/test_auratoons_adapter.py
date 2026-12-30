import json
import tempfile
import unittest
from types import SimpleNamespace

from mneme.core import engine
from mneme.sources.adapters import auratoons

SLUG = "obra-x"
URL = f"https://auratoons.com/manga/{SLUG}"


class Controller:
    def ensure_allowed(self):
        pass

    def activate_block(self, *args):
        pass

    def execute_with_retry(self, label, operation, **kwargs):
        return operation()


def core_with(responses, root="."):
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        body = responses(url)
        return SimpleNamespace(status_code=200, text=body if isinstance(body, str) else "",
                               json=lambda: body, raise_for_status=lambda: None)

    core = SimpleNamespace(
        REQUEST_CONTROLLER=Controller(), requests=SimpleNamespace(get=get), HEADERS={},
        CONFIG={"timeouts": {"http_seconds": 1}}, RETRYABLE_NETWORK_ERRORS=(), ROOT=root,
        SiteBlockedError=engine.SiteBlockedError)
    return core, calls


def work_html(total, embedded):
    chapters = [{"id": 1000 + n, "number": n} for n in range(embedded)]
    flight = json.dumps("5:" + json.dumps(chapters))
    links = "".join(f'<a href="/manga/{SLUG}/capitulo/{1000 + n}">Capítulo <!-- -->{n}</a>'
                    for n in (embedded - 1, embedded - 2))
    return (f'<meta property="og:title" content="Obra X"><p>Capítulos (<!-- -->{total}<!-- -->)</p>'
            f'{links}<script>self.__next_f.push([1,{flight}])</script>')


class AuratoonsTests(unittest.TestCase):
    def test_map_reads_the_full_list_from_the_embedded_data(self):
        core, _ = core_with(lambda url: work_html(5, 5))
        result = auratoons.fetch_map(core, URL, fallback_playwright=False)
        self.assertEqual([c["numero"] for c in result["capitulos"]], [0, 1, 2, 3, 4])
        self.assertEqual(result["capitulos"][3]["id"], "1003")
        self.assertEqual(result["nome"], "Obra X")

    def test_incomplete_map_is_rejected(self):
        core, _ = core_with(lambda url: work_html(9, 5))
        with self.assertRaisesRegex(RuntimeError, "9 capítulos"):
            auratoons.fetch_map(core, URL, fallback_playwright=False)

    def test_refused_chapter_is_requested_only_once(self):
        core, calls = core_with(lambda url: {"ok": False, "allowed": False, "urls": []})

        def download_work(work, pages_provider=None, **kwargs):
            for _ in range(2):
                with self.assertRaises(engine.SiteBlockedError):
                    pages_provider({"id": "1"}, ".", None)

        core.download_work = download_work
        auratoons.download(core, {"url": URL})
        self.assertEqual(len(calls), 1)

    def test_pages_become_absolute(self):
        core, _ = core_with(lambda url: {"ok": True, "allowed": True, "urls": ["/api/nxtoons/page-image?a=1"]})
        with tempfile.TemporaryDirectory() as td:
            urls, _ = auratoons.api_pages(core, SLUG, {"id": "1"}, td)
        self.assertEqual(urls, ["https://auratoons.com/api/nxtoons/page-image?a=1"])

    def test_cover_points_to_the_original_image(self):
        wrapped = "https://auratoons.com/api/cover?url=https%3A%2F%2Fimg.nx-toons.xyz%2Fcovers%2Fa.webp&v=2"
        self.assertEqual(auratoons.direct_cover(wrapped), "https://img.nx-toons.xyz/covers/a.webp")

    def test_search_uses_the_saved_index(self):
        listing = f'<p>Página 1 de 1.</p><a href="{URL}">Assassino Divino</a>'
        listing += '<meta property="og:image" content="/api/cover?url=a">'
        with tempfile.TemporaryDirectory() as td:
            core, calls = core_with(lambda url: listing, td)
            for _ in range(2):
                result = auratoons.search_catalog(core, "divino")[0]
                self.assertEqual(result["cover_url"], "https://auratoons.com/api/cover?url=a")
            self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
