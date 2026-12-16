import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mneme.core import engine
from mneme.sources import build_registry
from mneme.sources.builtin import lycantoons


def fake_core():
    calls = SimpleNamespace(importers=[], download=None)
    core = SimpleNamespace(
        REQUEST_CONTROLLER=object(), DAILY_BUDGET=object(),
        register_local_importer=calls.importers.append,
        baixar_obra=lambda work, **kw: setattr(calls, "download", (work, kw)) or {"status": "ok"},
        verificar_obra=lambda work, detalhado=True: {"ok": True},
        reconciliar_obra=lambda work, aplicar=False: {"ok": True},
    )
    return core, calls


class BuiltinAdaptersTests(unittest.TestCase):
    def test_build_registry_registers_the_shipped_adapters(self):
        core, calls = fake_core()
        registry = build_registry(core)
        self.assertEqual([a.source_id for a in registry.all()], ["lycantoons", "illusia"])
        self.assertEqual(registry.for_url("https://lycantoons.com/series/obra-x").source_id, "lycantoons")
        self.assertEqual(registry.for_url("https://illusia.com.br/story/obra-y").source_id, "illusia")
        self.assertIn(lycantoons.descobrir_obras_locais, calls.importers)

    def test_lycantoons_download_hands_the_page_lookup_to_the_core(self):
        core, calls = fake_core()
        adapter = build_registry(core).by_id("lycantoons")
        adapter.baixar({"id": "1", "slug": "x"}, intervalo=(1, 3), engine="native", fallback_playwright=False)
        work, kwargs = calls.download
        self.assertEqual(kwargs["intervalo"], (1, 3))
        self.assertTrue(callable(kwargs["pages_provider"]))
        self.assertEqual(kwargs["engine"], "native")

    def test_api_pages_are_read_from_the_chapter_cache_without_network(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "api_cache").mkdir()
            (root / "api_cache" / "77.json").write_text(json.dumps({"pages": ["u1", "u2"]}), encoding="utf-8")
            self.assertEqual(lycantoons.api_dados(SimpleNamespace(), {"id": 77}, root), ["u1", "u2"])

    def test_local_folders_with_valid_maps_are_recognised(self):
        with tempfile.TemporaryDirectory() as td:
            works = Path(td)
            good = works / "Obra_Boa"
            good.mkdir()
            (good / "capitulos.json").write_text(json.dumps([{"id": 1, "numero": 1}]), encoding="utf-8")
            (good / "ids.json").write_text("{}", encoding="utf-8")
            bad = works / "Pasta_Sem_Mapa"
            bad.mkdir()
            found = lycantoons.descobrir_obras_locais(works)
            self.assertEqual([o["pasta"] for o in found], ["Obra_Boa"])
            self.assertEqual(found[0]["fonte"], "lycantoons")
            self.assertEqual(found[0]["url"], "https://lycantoons.com/series/obra-boa")


class CoreHooksTests(unittest.TestCase):
    def test_catalog_includes_works_found_by_registered_importers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = {"id": "9", "slug": "achada", "nome": "Achada", "fonte": "x", "pasta": "Achada"}
            with patch.object(engine, "ROOT", root), patch.object(engine, "WORKS_ROOT", root / "obras"), \
                 patch.object(engine, "CATALOGO", root / "catalogo.json"), \
                 patch.object(engine, "LOCAL_IMPORTERS", []):
                engine.register_local_importer(lambda works_root: [dict(work)])
                first = engine.carregar_catalogo()
                second = engine.carregar_catalogo()
                self.assertEqual([o["slug"] for o in first], ["achada"])
                self.assertEqual(len(second), 1)
                self.assertTrue((root / "catalogo.json").exists())

    def test_download_requires_a_pages_provider(self):
        with self.assertRaises(ValueError):
            engine.baixar_obra({"id": "1"}, pages_provider=None)


if __name__ == "__main__":
    unittest.main()
