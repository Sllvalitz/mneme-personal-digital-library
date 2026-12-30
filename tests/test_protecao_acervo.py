import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from mneme.core import engine as core
from mneme.core import storage
from mneme.sources.adapters import orangemanga
from mneme.tools import backup
from mneme.web import server


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, value in (("ROOT", self.root), ("WORKS_ROOT", self.root / "obras"),
                            ("CATALOG_PATH", self.root / "catalogo.json")):
            patcher = mock.patch.object(core, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def work(self, numbers, fonte="illusia"):
        return {"id": "x", "slug": "x", "nome": "x", "pasta": "x", "fonte": fonte,
                "capitulos": [{"id": str(n), "numero": n} for n in numbers]}


class StorageTests(Base):
    def test_corrompido_sem_copia_nao_e_sobrescrito(self):
        path = self.root / "leitura.json"
        path.write_text('{"a": [', encoding="utf-8")
        with mock.patch.object(server, "READ_FILE", path):
            with self.assertRaises(storage.CorruptFileError):
                server._load_reading()
        self.assertEqual('{"a": [', path.read_text(encoding="utf-8"))
        self.assertTrue(list(self.root.glob("leitura.json.corrompido-*")))

    def test_corrompido_usa_copia_anterior(self):
        path = self.root / "a.json"
        storage.write_json(path, {"v": 1})
        storage.write_json(path, {"v": 2})
        path.write_text("{", encoding="utf-8")
        self.assertEqual({"v": 1}, storage.read_json(path, {}, dict))

    def test_gravacao_concorrente_do_catalogo(self):
        errors = []

        def run():
            for _ in range(10):
                try:
                    core.save_catalog([{"pasta": "p", "nome": "n" * 500}])
                except Exception as error:
                    errors.append(error)

        threads = [threading.Thread(target=run) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([], errors)


class CatalogTests(Base):
    def test_atualizar_mapa_mantem_capitulo_retirado(self):
        core.save_map(self.work([1, 2, 3]))
        info = self.work([1, 3])
        core.save_map(info)
        chapters = core.load_chapters(info)
        self.assertEqual([1, 2, 3], [c["numero"] for c in chapters])
        self.assertTrue(chapters[1]["removido_na_fonte"])
        core.save_map(self.work([1, 2, 3]))
        self.assertNotIn("removido_na_fonte", core.load_chapters(info)[1])

    def test_obra_removida_nao_volta(self):
        work = self.work([1])
        core.save_map(work)
        core.mark_removed(work)
        core.save_catalog([])
        self.assertEqual([], core.load_catalog())
        core.save_map(work)
        self.assertFalse((core.work_root(work) / core.REMOVED_MARKER).exists())

    def test_obra_de_outra_fonte_nao_e_importada_como_lycantoons(self):
        core.save_map(self.work([1], "orangemanga"))
        self.assertEqual([], core.load_catalog())


class OrangeTests(unittest.TestCase):
    def test_capitulo_decimal(self):
        data = {"manga": {"id": "1", "slug": "z", "title": "Z"},
                "chapters": [{"number": 10}, {"number": "10.5"}, {"number": 11.0}]}
        with mock.patch.object(orangemanga, "_request", return_value=data):
            result = orangemanga.fetch_map(None, "https://orangemanga.com/obra/z")
        self.assertEqual([10, 10.5, 11], [c["numero"] for c in result["capitulos"]])


class DownloadTests(Base):
    def test_capitulo_incompleto_nao_conta_como_concluido(self):
        work = self.work([1])
        core.save_map(work)
        quota = mock.Mock()
        quota.reserve.return_value = {"used": 1, "limit": 9, "window_used": 1, "window_limit": 9}
        with mock.patch.object(core, "pause_up_to"), mock.patch.object(core.requests, "get", side_effect=RuntimeError("falhou")):
            result = core.download_work(
                work, engine="native", fallback_playwright=False,
                pages_provider=lambda *args: ["https://exemplo.invalid/1.jpg"],
                quota=quota, controller=mock.Mock(execute_with_retry=lambda name, call, **kw: call()))
        self.assertEqual("failed", result["status"])
        self.assertEqual(1, result["incomplete"])


class BackupTests(Base):
    def test_backup_e_restauracao(self):
        page = self.root / "data" / "obras" / "x" / "001" / "0001.jpg"
        page.parent.mkdir(parents=True)
        page.write_bytes(b"um")
        destination = self.root / "copia"
        self.assertEqual((1, 1), backup.create(destination, self.root))
        page.write_bytes(b"alterado")
        backup.create(destination, self.root)
        self.assertEqual(b"um", next(destination.glob("versoes/*/data/obras/x/001/0001.jpg")).read_bytes())
        restored = self.root / "novo"
        backup.restore(destination, restored)
        self.assertEqual(b"alterado", (restored / "data/obras/x/001/0001.jpg").read_bytes())
        with self.assertRaises(SystemExit):
            backup.restore(destination, restored)


if __name__ == "__main__":
    unittest.main()
