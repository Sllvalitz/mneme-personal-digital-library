import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from mneme.core import engine as core
from mneme.core import task_queue as q
from mneme.core import trash
from mneme.web import server


class RouteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name).resolve()
        for module, name, value in (
                (core, "ROOT", self.data), (core, "WORKS_ROOT", self.data / "obras"),
                (core, "CATALOG_PATH", self.data / "catalogo.json"),
                (server, "META_FILE", self.data / "mneme_metadados.json"),
                (server, "READ_FILE", self.data / "mneme_leitura.json"),
                (server, "QUEUE_FILE", self.data / "fila_tarefas.json"),
                (server, "COVERS", self.data / "covers"), (server, "WORKS", [])):
            patcher = mock.patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("a", "b"):
            work = {"id": name, "slug": name, "nome": name, "pasta": name, "fonte": "illusia",
                    "url": "https://illusia.com.br/story/" + name, "mneme_id": "id-" + name}
            core.save_map({**work, "capitulos": [{"id": name + "1", "numero": 1}]})
            server.WORKS.append(work)
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        self.base = f"http://127.0.0.1:{http.server_port}"
        http.hosts = {f"127.0.0.1:{http.server_port}"}
        http.origin_hosts = {self.base}
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)

    def call(self, path, body=None, token=True):
        headers = {"Content-Type": "application/json", "Origin": self.base}
        if token:
            headers["X-Token"] = server.TOKEN
        request = urllib.request.Request(
            self.base + path, None if body is None else json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_post_sem_token_e_recusado(self):
        status, _ = self.call("/api/leitura/marcar", {"obra": "id-a", "numero": "1", "lido": True}, token=False)
        self.assertEqual(403, status)

    def test_identificador_nao_muda_quando_outra_obra_sai(self):
        self.assertEqual(200, self.call("/api/obras/remover", {"obra": "id-a", "confirmacao": "a"})[0])
        status, _ = self.call("/api/leitura/marcar", {"obra": "id-b", "numero": "1", "lido": True})
        self.assertEqual(200, status)
        works = self.call("/api/estado")[1]["obras"]
        self.assertEqual([("id-b", 1)], [(w["i"], w["lidos"]) for w in works])
        self.assertNotEqual(200, self.call("/api/obra/id-a")[0])
        self.assertNotEqual(200, self.call("/api/obras/remover", {"obra": "0", "confirmacao": "b"})[0])

    def test_apagar_obra_vai_para_a_lixeira_e_volta(self):
        self.call("/api/leitura/marcar", {"obra": "id-a", "numero": "1", "lido": True})
        self.assertEqual(200, self.call("/api/obras/apagar", {"obra": "id-a", "confirmacao": "a"})[0])
        self.assertFalse((self.data / "obras" / "a").exists())
        [(name, info)] = trash.entries(self.data)
        self.assertEqual("a", info["descricao"])
        trash.restore(self.data, name)
        self.assertTrue((self.data / "obras" / "a" / "capitulos.json").is_file())
        self.assertIn("id-a", [w["mneme_id"] for w in json.loads(core.CATALOG_PATH.read_text("utf-8") if core.CATALOG_PATH.exists() else "[]")])
        self.assertIn("1", json.dumps(json.loads(server.READ_FILE.read_text("utf-8"))))

    def test_apagar_capitulo_pode_ser_desfeito(self):
        folder = self.data / "obras" / "a" / "001"
        folder.mkdir()
        (folder / "texto.json").write_text("{}", encoding="utf-8")
        self.assertEqual(200, self.call("/api/capitulos/apagar", {"obra": "id-a", "numero": "1"})[0])
        self.assertFalse(folder.exists())
        [(name, _)] = trash.entries(self.data)
        trash.restore(self.data, name)
        self.assertTrue((folder / "texto.json").is_file())

    def test_lixeira_so_esvazia_o_que_venceu(self):
        folder = self.data / "obras" / "a"
        trash.discard(self.data, [folder], {"tipo": "capitulo"})
        self.assertEqual(0, trash.purge(self.data))
        self.assertEqual(1, trash.purge(self.data, days=0))

    def test_fila_adiciona_e_limpa(self):
        with mock.patch.object(server, "_ensure_queue_worker"):
            status, body = self.call("/api/fila/adicionar", {"obra": "id-a", "inicio": 1, "fim": 1})
        self.assertEqual(200, status, body)
        tasks = q.load_queue(server.QUEUE_FILE, recover=False)["tasks"]
        self.assertEqual(["a"], [t["slug"] for t in tasks])
        self.assertEqual(200, self.call("/api/fila/limpar", {})[0])
        self.assertEqual([], q.load_queue(server.QUEUE_FILE, recover=False)["tasks"])


if __name__ == "__main__":
    unittest.main()
