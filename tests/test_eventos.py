import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mneme.core import engine as core
from mneme.core.events import Events
from mneme.web import server


class EventTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = mock.patch.object(core, "ROOT", Path(temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.events = Events(core.ROOT / "mneme.db")

    def job(self):
        task = {"slug": "x", "mode": "intervalo", "start": "1", "end": "1"}
        return {"task": task, "obra": "Obra", "source": "illusia",
                "run": self.events.start("download", "Obra · capítulo 1")}

    def test_falhas_repetidas_se_agrupam_e_o_sucesso_resolve(self):
        for _ in range(2):
            server._record_result(self.job(), "failed", {"reason": "timeout"})
        [item] = self.events.notifications()
        self.assertEqual((2, "erro", None), (item["vezes"], item["severidade"], item["resolvida"]))
        server._record_result(self.job(), "completed", {"errors": []})
        [failure] = self.events.notifications(severity="erro")
        self.assertIsNotNone(failure["resolvida"])

    def test_recusa_da_fonte_e_critica_ate_resolver(self):
        server._record_result(self.job(), "interrupted", {"status": "blocked"})
        self.events.mark_read()
        self.assertEqual({"nao_lidas": 0, "criticas": 1}, self.events.summary())

    def test_execucao_interrompida_vira_notificacao(self):
        self.events.start("download", "Obra")
        self.assertEqual(1, self.events.recover())
        self.assertEqual("falhou", self.events.runs()[0]["status"])
        self.assertEqual(1, self.events.summary()["nao_lidas"])

    def test_disco_cheio_pausa_e_avisa(self):
        usage = mock.Mock(free=1024 ** 3, total=100 * 1024 ** 3)
        with mock.patch.object(server.shutil, "disk_usage", return_value=usage):
            self.assertFalse(server._disk_ok())
        self.assertEqual("critico", self.events.notifications()[0]["severidade"])

    def test_falha_ao_registrar_nao_derruba(self):
        with mock.patch.object(server, "_events", side_effect=OSError("disco")):
            server._record_result({**self.job(), "run": None}, "completed", {})


if __name__ == "__main__":
    unittest.main()
