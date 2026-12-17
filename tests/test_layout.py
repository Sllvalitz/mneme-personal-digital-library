import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mneme.core import layout


class LayoutMigrationTests(unittest.TestCase):
    def test_moves_known_data_updates_catalog_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            works = data / "obras"
            works.mkdir(parents=True)
            (base / "catalogo.json").write_text(json.dumps([
                {"nome": "Obra", "pasta": "obra_x", "diretorio": str(base / "obra_x")}
            ]), encoding="utf-8")
            work = base / "obra_x"
            work.mkdir()
            (work / "capitulos.json").write_text("[]", encoding="utf-8")
            (work / "ids.json").write_text("{}", encoding="utf-8")
            (base / "capitulos_extra.json").write_text("[]", encoding="utf-8")

            with patch.object(layout, "BASE_DIR", base), \
                 patch.object(layout, "DATA_DIR", data), \
                 patch.object(layout, "WORKS_DIR", works):
                first = layout.prepare_layout()
                self.assertTrue((data / "catalogo.json").is_file())
                self.assertTrue((works / "obra_x" / "capitulos.json").is_file())
                self.assertTrue((data / "imports" / "capitulos_extra.json").is_file())
                catalog = json.loads((data / "catalogo.json").read_text(encoding="utf-8"))
                self.assertEqual(catalog[0]["diretorio"], str((works / "obra_x").resolve()))
                second = layout.prepare_layout()
                self.assertTrue(any("Movido:" in line for line in first))
                self.assertFalse(any("Movido:" in line for line in second))

    def test_renames_data_files_that_still_carry_the_source_site_name(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            data.mkdir()
            (data / "lycantoons_leitura.json").write_text('{"lido": 1}', encoding="utf-8")
            (base / "lycantoons_metadados.json").write_text('{"meta": 1}', encoding="utf-8")

            with patch.object(layout, "BASE_DIR", base), \
                 patch.object(layout, "DATA_DIR", data), \
                 patch.object(layout, "WORKS_DIR", data / "obras"):
                layout.prepare_layout()
                self.assertEqual((data / "mneme_leitura.json").read_text(encoding="utf-8"), '{"lido": 1}')
                self.assertEqual((data / "mneme_metadados.json").read_text(encoding="utf-8"), '{"meta": 1}')
                self.assertFalse((data / "lycantoons_leitura.json").exists())
                self.assertFalse((data / "lycantoons_metadados.json").exists())
                second = layout.prepare_layout()
                self.assertFalse(any("Movido:" in line for line in second))

    def test_does_not_overwrite_conflicting_destination(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            data.mkdir()
            (base / "fila_tarefas.json").write_text("SOURCE", encoding="utf-8")
            (data / "fila_tarefas.json").write_text("DESTINATION", encoding="utf-8")
            with patch.object(layout, "BASE_DIR", base), \
                 patch.object(layout, "DATA_DIR", data), \
                 patch.object(layout, "WORKS_DIR", data / "obras"):
                report = layout.prepare_layout()
            self.assertEqual((base / "fila_tarefas.json").read_text(), "SOURCE")
            self.assertEqual((data / "fila_tarefas.json").read_text(), "DESTINATION")
            self.assertTrue(any("CONFLITO" in line for line in report))

    def test_removes_root_pycache_instead_of_moving_it(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            (base / "__pycache__").mkdir()
            (base / "__pycache__" / "old.pyc").write_bytes(b"x")
            (data / "cache" / "python").mkdir(parents=True)
            with patch.object(layout, "BASE_DIR", base), \
                 patch.object(layout, "DATA_DIR", data), \
                 patch.object(layout, "WORKS_DIR", data / "obras"):
                report = layout.prepare_layout()
            self.assertFalse((base / "__pycache__").exists())
            self.assertFalse(any("__pycache__" in line for line in report))


if __name__ == "__main__":
    unittest.main()
