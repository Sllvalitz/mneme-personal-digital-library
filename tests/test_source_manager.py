import json
import tempfile
import unittest
from pathlib import Path

from mneme.sources.manager import SourceManager, normalize_base_url
from mneme.sources.discovery import inspect_source


class SourceManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.manager = SourceManager(root / "fontes.json", root / "backups")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_creates_backup_and_persists_pending_adapter(self):
        result = self.manager.add({"id": "manga_site", "name": "Manga Site", "base_url": "HTTPS://Example.com/", "language": "en"})
        self.assertEqual(result["source"]["base_url"], "https://example.com")
        self.assertEqual(result["source"]["status"], "needs_adapter")
        self.assertTrue(result["backup"].startswith("fontes_"))
        self.assertEqual(self.manager.get("manga_site")["language"], "en")

    def test_update_and_restore_previous_version(self):
        self.manager.add({"id": "manga_site", "name": "Manga Site", "base_url": "https://example.com"})
        self.manager.backups()
        updated = self.manager.update("manga_site", {"enabled": False})
        self.assertFalse(self.manager.get("manga_site")["enabled"])
        restored = self.manager.restore(updated["backup"])
        self.assertEqual(restored["count"], 1)
        self.assertTrue(self.manager.get("manga_site")["enabled"])

    def test_engine_and_fallback_are_persisted_with_source_defaults(self):
        self.manager.add({"id": "manga_site", "name": "Manga Site", "base_url": "https://example.com"})
        source = self.manager.get("manga_site")
        self.assertEqual(source["engine"], "native")
        self.assertTrue(source["fallback_playwright"])
        self.manager.update("manga_site", {"engine": "playwright", "fallback_playwright": False})
        source = self.manager.get("manga_site")
        self.assertEqual(source["engine"], "playwright")
        self.assertFalse(source["fallback_playwright"])

    def test_builtin_engine_defaults_are_source_specific(self):
        root = Path(self.tmp.name)
        manager = SourceManager(root / "defaults.json", root / "defaults_backups", builtins=[
            {"id": "lycantoons", "name": "LycanToons", "base_url": "https://lycantoons.com", "adapter_id": "lycantoons"},
            {"id": "illusia", "name": "Illusia", "base_url": "https://illusia.com.br", "adapter_id": "illusia"},
        ])
        values = {x["id"]: x for x in manager.list_sources()}
        self.assertEqual(values["lycantoons"]["engine"], "playwright")
        self.assertEqual(values["illusia"]["engine"], "native")
        self.assertTrue(values["illusia"]["fallback_playwright"])

    def test_duplicate_id_and_invalid_url_are_rejected(self):
        self.manager.add({"id": "manga_site", "name": "Manga Site", "base_url": "https://example.com"})
        with self.assertRaises(ValueError):
            self.manager.add({"id": "manga_site", "name": "Other", "base_url": "https://other.example"})
        with self.assertRaises(ValueError):
            normalize_base_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            normalize_base_url("https://user:pass@example.com")

    def test_restore_rejects_backup_missing_required_builtin(self):
        root = Path(self.tmp.name)
        manager = SourceManager(root / "native.json", root / "native_backups", builtins=[
            {"id": "lycantoons", "name": "LycanToons", "base_url": "https://lycantoons.com", "adapter_id": "lycantoons"}
        ])
        manager.add({"id": "another", "name": "Another", "base_url": "https://another.example"})
        backup = root / "native_backups" / "fontes_manual.json"
        backup.write_text(json.dumps({"schema_version": 1, "sources": []}), encoding="utf-8")
        with self.assertRaises(ValueError):
            manager.restore(backup.name)

    def test_installed_adapter_is_registered_or_linked_automatically(self):
        record = {"id": "novafonte", "name": "Nova Fonte", "base_url": "https://nova.example", "adapter_id": "novafonte"}
        self.manager.add({"id": "cadastro_manual", "name": "Manual", "base_url": "https://nova.example"})
        self.assertTrue(self.manager.sync_adapters([record]))
        self.assertEqual([x["id"] for x in self.manager.list_sources()], ["novafonte"])
        self.assertEqual(self.manager.get("novafonte")["status"], "ready")
        self.assertFalse(self.manager.sync_adapters([record]))
        self.manager.remove("novafonte")
        self.assertFalse(self.manager.sync_adapters([record]))
        self.assertEqual(self.manager.list_sources(), [])
        self.manager.add({"id": "novafonte", "name": "Nova", "base_url": "https://nova.example"})
        self.assertEqual(self.manager.get("novafonte")["status"], "ready")

    def test_discovery_rejects_private_network_targets(self):
        with self.assertRaises(ValueError):
            inspect_source("http://127.0.0.1:8765")

    def test_builtin_source_stays_removed_after_restart(self):
        root = Path(self.tmp.name)
        manager = SourceManager(root / "builtins.json", root / "builtin_backups", builtins=[
            {"id": "lycantoons", "name": "LycanToons", "base_url": "https://lycantoons.com", "adapter_id": "lycantoons"}
        ])
        manager.remove("lycantoons")
        again = SourceManager(root / "builtins.json", root / "builtin_backups", builtins=manager.builtins)
        self.assertEqual(again.list_sources(), [])


if __name__ == "__main__":
    unittest.main()
