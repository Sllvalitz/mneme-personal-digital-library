import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from mneme.core import layout
from mneme.tools import organize_data


class LayoutTests(unittest.TestCase):
    def _patched(self, base):
        data = base / "data"
        return patch.multiple(layout, BASE_DIR=base, DATA_DIR=data, WORKS_DIR=data / "obras")

    def test_creates_data_folders(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            with self._patched(base):
                self.assertEqual(layout.prepare_layout(), [])
            self.assertTrue((base / "data" / "obras").is_dir())

    def test_current_layout_is_left_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            work = data / "obras" / "obra_x"
            work.mkdir(parents=True)
            for name in ("covers", "logs", "cache", "backups"):
                (data / name).mkdir()
            for name in ("fila_tarefas.json", "fontes_registry.json", "mneme_leitura.json",
                         "mneme_metadados.json", "quota_state.json"):
                (data / name).write_text("{}", encoding="utf-8")
            (data / "catalogo.json").write_text(json.dumps(
                [{"pasta": "obra_x", "diretorio": str(work.resolve())}]), encoding="utf-8")

            def snapshot():
                return {p.relative_to(base).as_posix(): p.read_bytes() if p.is_file() else None
                        for p in base.rglob("*")}

            before = snapshot()
            output = io.StringIO()
            with self._patched(base), patch.object(sys, "argv", ["organize_data"]), redirect_stdout(output):
                organize_data.main()
            self.assertEqual(snapshot(), before)
            self.assertNotIn("conflito", output.getvalue().lower())
            self.assertNotIn("Movido:", output.getvalue())

    def test_updates_catalog_paths_after_project_folder_moves(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            work = base / "data" / "obras" / "obra_x"
            work.mkdir(parents=True)
            catalog = base / "data" / "catalogo.json"
            catalog.write_text(json.dumps([{"pasta": "obra_x", "diretorio": "antigo"}]), encoding="utf-8")
            with self._patched(base):
                layout.prepare_layout()
            self.assertEqual(json.loads(catalog.read_text(encoding="utf-8"))[0]["diretorio"], str(work.resolve()))

    def test_renames_data_files_that_still_carry_the_source_site_name(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            data.mkdir()
            (data / "lycantoons_leitura.json").write_text('{"lido": 1}', encoding="utf-8")
            (data / "lycantoons_metadados.json").write_text('{"meta": 1}', encoding="utf-8")
            with self._patched(base):
                layout.prepare_layout()
                self.assertEqual((data / "mneme_leitura.json").read_text(encoding="utf-8"), '{"lido": 1}')
                self.assertEqual((data / "mneme_metadados.json").read_text(encoding="utf-8"), '{"meta": 1}')
                self.assertFalse((data / "lycantoons_leitura.json").exists())
                self.assertFalse((data / "lycantoons_metadados.json").exists())
                self.assertEqual(layout.prepare_layout(), [])

    def test_does_not_overwrite_conflicting_destination(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "data"
            data.mkdir()
            (data / "lycantoons_leitura.json").write_text("SOURCE", encoding="utf-8")
            (data / "mneme_leitura.json").write_text("DESTINATION", encoding="utf-8")
            with self._patched(base):
                report = layout.prepare_layout()
            self.assertEqual((data / "lycantoons_leitura.json").read_text(), "SOURCE")
            self.assertEqual((data / "mneme_leitura.json").read_text(), "DESTINATION")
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
