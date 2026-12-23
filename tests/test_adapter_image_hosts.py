import unittest
from types import SimpleNamespace

from mneme.sources.registry import SourceRegistry


class AdapterImageHostTests(unittest.TestCase):
    def test_registry_aggregates_hosts_and_normalizes_case(self):
        registry = SourceRegistry()
        registry.register(SimpleNamespace(source_id="one", image_hosts=("CDN.Example.com", "images.example.org")))
        registry.register(SimpleNamespace(source_id="two", image_hosts=("cdn.example.com",)))
        self.assertEqual(registry.image_hosts, ("cdn.example.com", "images.example.org"))

    def test_registry_rejects_url_wildcard_and_port(self):
        for value in ("https://images.example.com", "*.example.com", "images.example.com:8443", "images.example.com/path"):
            with self.subTest(value=value):
                registry = SourceRegistry()
                registry.register(SimpleNamespace(source_id="bad", image_hosts=(value,)))
                with self.assertRaises(ValueError):
                    _ = registry.image_hosts

    def test_adapter_without_image_hosts_adds_nothing(self):
        registry = SourceRegistry()
        registry.register(SimpleNamespace(source_id="plain"))
        self.assertEqual(registry.image_hosts, ())

    def test_real_sources_declare_their_image_hosts(self):
        from mneme.sources import build_registry
        from mneme.core import engine

        registry = build_registry(engine)
        report = registry.load_plugins("mneme/sources/adapters", {"core": engine})
        self.assertIn("orangemanga", report["loaded"])
        self.assertEqual(set(registry.image_hosts), {
            "cdn.lycantoons.com",
            "illusia.com.br",
            "www.illusia.com.br",
            "orangemanga-storage.rocketstudio.tech",
        })


if __name__ == "__main__":
    unittest.main()
