import unittest
from unittest import mock
import tempfile
from pathlib import Path
from types import SimpleNamespace

from mneme.sources.registry import SourceAdapter, SourceRegistry


def adapter(source_id, host):
    module = SimpleNamespace()
    return SourceAdapter(
        source_id=source_id, display_name=source_id, content_kind="images",
        supports_comments=False, _module=module,
        _controller_getter=lambda: None, _budget_getter=lambda: None,
        _url_detector=lambda url: host in url,
        _work_detector=None, _map_getter=lambda url: {},
        _download=lambda work, interval: {}, _verify=lambda work, detailed=True: (),
        _reconcile=lambda work, apply=False: ())


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = SourceRegistry()
        self.registry.register(adapter("alpha", "alpha.example"))
        self.registry.register(adapter("beta", "beta.example"))

    def test_selects_adapter_by_url_and_work(self):
        self.assertEqual(self.registry.for_url("https://alpha.example/title/1").source_id, "alpha")
        self.assertEqual(self.registry.for_work({"fonte": "beta"}).source_id, "beta")
        self.assertEqual(self.registry.for_work({"url": "https://beta.example/title/1"}).source_id, "beta")

    def test_rejects_unregistered_host(self):
        with self.assertRaises(LookupError):
            self.registry.for_url("https://unknown.example/title/1")


    def test_catalog_search_normalizes_and_rejects_foreign_urls(self):
        module = SimpleNamespace()
        adapter = SourceAdapter(
            source_id="searcher", display_name="Searcher", content_kind="images",
            supports_comments=False, _module=module,
            _controller_getter=lambda: None, _budget_getter=lambda: None,
            _url_detector=lambda url: "search.example" in url,
            _work_detector=None, _map_getter=lambda url: {}, _download=lambda work, interval: {},
            _verify=lambda work, detailed=True: (), _reconcile=lambda work, apply=False: (),
            _search_catalog=lambda query, **kw: [
                {"title": "Result", "url": "https://search.example/title/1"},
                {"title": "Foreign", "url": "https://evil.example/title/2"},
            ])
        results = adapter.search_catalog("result")
        self.assertTrue(adapter.supports_catalog_search)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source_id"], "searcher")

    def test_catalog_strategy_is_passed_to_source_adapter(self):
        received = {}
        module = SimpleNamespace()
        adapter = SourceAdapter(
            source_id="strategy", display_name="Strategy", content_kind="images",
            supports_comments=False, _module=module, _controller_getter=lambda: None,
            _budget_getter=lambda: None, _url_detector=lambda url: "strategy.example" in url,
            _work_detector=None, _map_getter=lambda url: {}, _download=lambda work, interval: {},
            _verify=lambda work, detailed=True: (), _reconcile=lambda work, apply=False: (),
            _search_catalog=lambda query, **kw: received.update(kw) or [{"title":"One","url":"https://strategy.example/one"}])
        adapter.search_catalog("one", engine="playwright", fallback_playwright=False)
        self.assertEqual(received, {"engine":"playwright", "fallback_playwright":False})

    def test_loads_local_adapter_plugin_contract(self):
        with tempfile.TemporaryDirectory() as td:
            plugin = Path(td) / "gamma.py"
            plugin.write_text('''from mneme.sources.registry import SourceAdapter
from types import SimpleNamespace
def create_adapter(context):
    return SourceAdapter(source_id="gamma", display_name="Gamma", content_kind="images", supports_comments=False,
      _module=SimpleNamespace(), _controller_getter=lambda: None, _budget_getter=lambda: None,
      _url_detector=lambda url: "gamma.example" in url, _work_detector=None, _map_getter=lambda url: {},
      _download=lambda work, interval: {}, _verify=lambda work, detalhado=True: (), _reconcile=lambda work, aplicar=False: ())
''', encoding="utf-8")
            report = self.registry.load_plugins(td, {})
            self.assertEqual(report["loaded"], ["gamma"])
            self.assertEqual(self.registry.for_url("https://gamma.example/obra").source_id, "gamma")


if __name__ == "__main__":
    unittest.main()

class RemoteSearchParsingTests(unittest.TestCase):
    def test_html_search_parser_keeps_anchor_title_and_cover(self):
        from mneme.sources.web_fetch import _SearchHTMLParser
        parser = _SearchHTMLParser()
        parser.feed('<a href="/story/exemplo/"><img src="/cover.jpg" alt="Exemplo">Exemplo</a>')
        parser.close()
        self.assertEqual(parser.links[0]["url"], "/story/exemplo/")
        self.assertIn("Exemplo", parser.links[0]["text"])
        self.assertEqual(parser.links[0]["image"], "/cover.jpg")

class SourceCatalogEndpointTests(unittest.TestCase):
    def test_illusia_uses_wordpress_custom_post_type_search(self):
        from mneme.sources.adapters.illusia import _search_illusia
        class Response:
            status_code = 200
            text = '<a href="https://illusia.com.br/story/exemplo/"><img src="/wp-content/exemplo.jpg" alt="Exemplo">Exemplo</a>'
            def raise_for_status(self): pass
        class Requests:
            def __init__(self): self.calls = []
            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                if "/series/" in url:
                    return Response('<h1 itemprop="name" class="chakra-heading css-svosbb">Obra Exemplo</h1><meta property="og:image" content="https://lycantoons.com/capas/exemplo.webp">')
                return Response()
        req = Requests()
        module = SimpleNamespace(SITE='https://illusia.com.br', requests=req,
            HEADERS={'User-Agent':'test'}, REQUEST_CONTROLLER=None)
        result = _search_illusia(module, 'exemplo')
        self.assertEqual(req.calls[0][0], 'https://illusia.com.br/')
        self.assertEqual(req.calls[0][1]['params'], {'s':'exemplo', 'post_type':'fcn_story'})
        self.assertEqual(result[0]['title'], 'Exemplo')
        self.assertEqual(result[0]['url'], 'https://illusia.com.br/story/exemplo/')
        self.assertEqual(result[0]['cover_url'], 'https://illusia.com.br/wp-content/exemplo.jpg')

    def test_lycantoons_uses_series_search_parameter(self):
        from mneme.sources.adapters.lycantoons import _search_lycantoons
        class Response:
            status_code = 200
            text = '<a href="https://lycantoons.com/series/obra-exemplo"><img src="/capa.jpg" alt="Obra Exemplo">Obra Exemplo</a>'
            def raise_for_status(self): pass
        class Requests:
            def __init__(self): self.calls = []
            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                if "/series/" in url:
                    return ResponseWithDetail()
                return Response()
        class ResponseWithDetail:
            status_code = 200
            text = '<h1 itemprop="name" class="chakra-heading css-svosbb">Obra Exemplo</h1><meta property="og:image" content="https://lycantoons.com/capas/exemplo.webp">'
            def raise_for_status(self): pass
        req = Requests()
        module = SimpleNamespace(SITE='https://lycantoons.com', requests=req,
            HEADERS={'User-Agent':'test'}, REQUEST_CONTROLLER=None)
        result = _search_lycantoons(module, 'necro')
        self.assertEqual(req.calls[0][0], 'https://lycantoons.com/series')
        self.assertEqual(req.calls[0][1]['params'], {'search':'necro'})
        self.assertEqual(result[0]['title'], 'Obra Exemplo')

class CatalogRegressionTests(unittest.TestCase):
    def test_parser_preserves_outer_anchor_when_markup_has_nested_anchor(self):
        from mneme.sources.web_fetch import _SearchHTMLParser
        parser = _SearchHTMLParser()
        parser.feed('<a href="/series/necro"><span>Necromancer <a href="/tag/action">Action</a> the Ultimate</span><img data-src="/cover.webp"></a>')
        parser.close()
        self.assertEqual(parser.links[0]["url"], "/series/necro")
        self.assertIn("Necromancer", parser.links[0]["text"])
        self.assertEqual(parser.links[0]["image"], "/cover.webp")

    def test_rejects_rating_and_age_label_as_title(self):
        from mneme.sources.web_fetch import _clean_catalog_title
        self.assertEqual(_clean_catalog_title("14 5.0"), "")
        self.assertEqual(_clean_catalog_title("18+ 4.9"), "")
        self.assertEqual(_clean_catalog_title("L 4.5"), "")
        self.assertEqual(_clean_catalog_title("Lorde dos Mistérios"), "Lorde dos Mistérios")

    def test_illusia_detail_metadata_is_extracted_and_age_gate_is_not_auto_accepted(self):
        from mneme.sources.web_fetch import _fetch_page_metadata
        class Response:
            status_code = 200
            text = '''<html><head><meta property="og:title" content="Lorde dos Mistérios"><meta property="og:image" content="https://illusia.com.br/capa.jpg"><meta name="description" content="Sinopse da obra"></head><body>Confirme que você tem 18 anos</body></html>'''
            def raise_for_status(self): pass
        class Requests:
            def get(self, *args, **kwargs): return Response()
        module = SimpleNamespace(requests=Requests(), HEADERS={})
        data = _fetch_page_metadata(module, "https://illusia.com.br/story/ldm/")
        self.assertEqual(data["title"], "Lorde dos Mistérios")
        self.assertEqual(data["cover_url"], "https://illusia.com.br/capa.jpg")
        self.assertEqual(data["description"], "Sinopse da obra")
        self.assertTrue(data["requires_age_confirmation"])


class LatestCatalogBugRegressionTests(unittest.TestCase):
    def test_illusia_removes_cover_suffix_and_uses_canonical_detail_title_and_cover(self):
        from mneme.sources.adapters.illusia import _search_illusia
        from mneme.sources.web_fetch import _clean_catalog_title
        self.assertEqual(_clean_catalog_title("Evanescência – Os Caminhos da Esperança Capa"),
                         "Evanescência – Os Caminhos da Esperança")
        class Response:
            status_code = 200
            def __init__(self, text): self.text = text
            def raise_for_status(self): pass
        class Requests:
            def get(self, url, **kwargs):
                if "/story/" in url:
                    return Response('<meta property="og:title" content="Evanescência – Os Caminhos da Esperança"><meta property="og:image" content="https://illusia.com.br/uploads/evanescencia.webp"><meta name="description" content="Sinopse correta">')
                return Response('<a href="/story/evanescencia-os-caminhos-da-esperanca/"><span>Evanescência – Os Caminhos da Esperança Capa</span><img src="data:image/gif;base64,broken"></a>')
        module = SimpleNamespace(SITE="https://illusia.com.br", requests=Requests(), HEADERS={}, REQUEST_CONTROLLER=None)
        result = _search_illusia(module, "lord")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "Evanescência – Os Caminhos da Esperança")
        self.assertEqual(result[0]["cover_url"], "https://illusia.com.br/uploads/evanescencia.webp")
        self.assertEqual(result[0]["description"], "Sinopse correta")

    def test_search_parser_prefers_real_lazy_image_over_broken_placeholder(self):
        from mneme.sources.web_fetch import _SearchHTMLParser
        parser = _SearchHTMLParser()
        parser.feed('<a href="/series/exemplo"><picture><source srcset="/img/capa.webp 2x"><img src="data:image/gif;base64,x" data-src="/img/capa.jpg" alt="Exemplo"></picture>Exemplo</a>')
        parser.close()
        self.assertEqual(parser.links[0]["image"], "/img/capa.jpg")

    def test_lycantoons_falls_back_to_rendered_browser_dom(self):
        from mneme.sources.adapters.lycantoons import _search_lycantoons
        class Response:
            status_code = 200
            def __init__(self, text='<html><body><div id="app"></div></body></html>'): self.text = text
            def raise_for_status(self): pass
        class Requests:
            def get(self, url, **kwargs):
                if "/series/" in url:
                    return Response('<div class="css-v103f6"><h1 itemprop="name" class="chakra-heading css-svosbb">Obra Exemplo</h1><img data-src="https://lycantoons.com/capas/exemplo.webp"></div>')
                return Response()
        class Locator:
            first = None
            def __init__(self): self.first=self
            def wait_for(self, **kwargs): return None
        class Page:
            def goto(self, *args, **kwargs): self.url=args[0]
            def locator(self, selector): return Locator()
            def content(self): return '<a href="/series/obra-exemplo"><img data-src="/card.webp" alt="sem cap. há 5 meses Outra Obra Qualquer CAP. 116 · ★ 4.7">sem cap. há 5 meses Outra Obra Qualquer CAP. 116 · ★ 4.7</a>'
        class Browser:
            def new_page(self, **kwargs): return Page()
            def close(self): pass
        class Chromium:
            def launch(self, **kwargs): return Browser()
        class Playwright:
            chromium=Chromium()
        class Manager:
            def start(self): return Playwright()
            def stop(self): pass
        module = SimpleNamespace(SITE="https://lycantoons.com", requests=Requests(), HEADERS={},
                                 REQUEST_CONTROLLER=None, sync_playwright=lambda: Manager(), UA="test")
        result = _search_lycantoons(module, "necro")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "Obra Exemplo")
        self.assertEqual(result[0]["cover_url"], "https://lycantoons.com/capas/exemplo.webp")

class RemoteCoverRenderingTests(unittest.TestCase):
    def test_remote_results_render_source_image_url_directly(self):
        from pathlib import Path
        static = Path(__file__).resolve().parents[1] / "mneme" / "web" / "static"
        # A interface web foi dividida: marcação em index.html e lógica em js/app.js.
        html = (static / "index.html").read_text(encoding="utf-8") + (static / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn('find(c=>c.cover_url)?.cover_url', html)
        self.assertIn('src:remoteCover', html)
        self.assertIn('referrerPolicy:"no-referrer"', html)


class LycanToonsFallbackImportRegressionTests(unittest.TestCase):
    def test_fallback_title_filter_does_not_raise_name_error_when_detail_fails(self):
        from mneme.sources.adapters.lycantoons import _search_lycantoons
        class Response:
            status_code = 200
            text = '<a href="/series/obra-exemplo" title="Obra Exemplo"><img data-src="/cover.webp"></a>'
            def raise_for_status(self): pass
        class Requests:
            def get(self, url, **kwargs):
                if '/series/obra-exemplo' in url:
                    raise RuntimeError('detail unavailable')
                return Response()
        module = SimpleNamespace(SITE='https://lycantoons.com', requests=Requests(),
                                 HEADERS={}, REQUEST_CONTROLLER=None)
        result = _search_lycantoons(module, 'necro')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['title'], 'Obra Exemplo')

class BrowserPolicyTests(unittest.TestCase):
    @mock.patch("sys.platform", "win32")
    def test_illusia_playwright_mode_uses_visible_edge_for_catalog(self):
        from types import SimpleNamespace
        from mneme.sources.adapters.illusia import _search_illusia
        launches = []

        class Response:
            status = 200

        class Page:
            def goto(self, url, **kwargs):
                self.url = url
                return Response()
            def content(self):
                return '<a href="https://illusia.com.br/story/obra/"><img src="https://illusia.com.br/capa.jpg" alt="Obra de Teste">Obra de Teste</a>'

        class Browser:
            def new_page(self, **kwargs): return Page()
            def close(self): pass

        class Chromium:
            def launch(self, **kwargs):
                launches.append(kwargs)
                return Browser()

        class Playwright:
            chromium = Chromium()

        class Manager:
            def start(self): return Playwright()
            def stop(self): pass

        module = SimpleNamespace(SITE="https://illusia.com.br", core=SimpleNamespace(
            sync_playwright=lambda: Manager(), UA="test-agent"))
        results = _search_illusia(module, "obra", engine="playwright", fallback_playwright=True)
        self.assertEqual(results[0]["title"], "Obra de Teste")
        self.assertEqual(launches, [{"channel":"msedge", "headless":False}])

    def test_explicit_http_block_does_not_trigger_browser_fallback(self):
        from types import SimpleNamespace
        from mneme.sources.adapters.illusia import _search_illusia
        browser_calls = []

        class Response:
            status_code = 403
            text = "Forbidden"
            def raise_for_status(self): raise RuntimeError("403 Forbidden")

        class Requests:
            def get(self, *args, **kwargs): return Response()

        module = SimpleNamespace(SITE="https://illusia.com.br", requests=Requests(),
            HEADERS={}, sync_playwright=lambda: browser_calls.append(True))
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            _search_illusia(module, "obra", engine="native", fallback_playwright=True)
        self.assertEqual(browser_calls, [])


class RenderedFallbackTests(unittest.TestCase):
    def test_lycantoons_rendered_fallback_uses_module_user_agent(self):
        from mneme.sources.adapters.lycantoons import _fetch_lycantoons_rendered
        seen = {}

        class Locator:
            first = SimpleNamespace(wait_for=lambda **kwargs: None)

        class Page:
            def goto(self, url, **kwargs): seen["url"] = url
            def locator(self, selector): return Locator()
            def content(self): return '<a href="https://lycantoons.com/series/obra-x">Obra X</a>'

        class Browser:
            def new_page(self, user_agent=None):
                seen["user_agent"] = user_agent
                return Page()
            def close(self): seen["closed"] = True

        class Manager:
            def start(self):
                return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: Browser()))
            def stop(self): pass

        module = SimpleNamespace(SITE="https://lycantoons.com", UA="agente-de-teste",
                                 sync_playwright=lambda: Manager())
        _fetch_lycantoons_rendered(module, "obra")
        self.assertEqual(seen["user_agent"], "agente-de-teste")
        self.assertIn("search=obra", seen["url"])
        self.assertTrue(seen["closed"])
