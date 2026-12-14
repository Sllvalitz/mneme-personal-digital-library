import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import estrutura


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

            with patch.object(estrutura, "BASE_DIR", base), \
                 patch.object(estrutura, "DATA_DIR", data), \
                 patch.object(estrutura, "WORKS_DIR", works):
                first = estrutura.prepare_layout()
                self.assertTrue((data / "catalogo.json").is_file())
                self.assertTrue((works / "obra_x" / "capitulos.json").is_file())
                self.assertTrue((data / "imports" / "capitulos_extra.json").is_file())
                catalog = json.loads((data / "catalogo.json").read_text(encoding="utf-8"))
                self.assertEqual(catalog[0]["diretorio"], str((works / "obra_x").resolve()))
                second = estrutura.prepare_layout()
                self.assertTrue(any("Movido:" in line for line in first))
                self.assertFalse(any("Movido:" in line for line in second))

    def test_does_not_overwrite_conflicting_destination(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            data.mkdir()
            (base / "fila_tarefas.json").write_text("SOURCE", encoding="utf-8")
            (data / "fila_tarefas.json").write_text("DESTINATION", encoding="utf-8")
            with patch.object(estrutura, "BASE_DIR", base), \
                 patch.object(estrutura, "DATA_DIR", data), \
                 patch.object(estrutura, "WORKS_DIR", data / "obras"):
                report = estrutura.prepare_layout()
            self.assertEqual((base / "fila_tarefas.json").read_text(), "SOURCE")
            self.assertEqual((data / "fila_tarefas.json").read_text(), "DESTINATION")
            self.assertTrue(any("CONFLITO" in line for line in report))


if __name__ == "__main__":
    unittest.main()
