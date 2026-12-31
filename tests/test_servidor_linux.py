import unittest
from unittest import mock

from mneme.core import browser
from mneme.web import server


class SettingsTests(unittest.TestCase):
    def test_padrao_fica_so_neste_computador(self):
        host, ports, extra = server.server_settings({})
        self.assertEqual(("127.0.0.1", 8765, []), (host, ports[0], extra))

    def test_rede_exige_autorizacao_explicita(self):
        with self.assertRaises(SystemExit):
            server.server_settings({"MNEME_HOST": "0.0.0.0"})
        host, ports, _ = server.server_settings(
            {"MNEME_HOST": "0.0.0.0", "MNEME_PORT": "9000", "MNEME_ALLOW_NO_AUTH": "1"})
        self.assertEqual(("0.0.0.0", [9000]), (host, ports))

    def test_nome_externo_vale_com_https(self):
        hosts, origins = server.allowed_names(8765, ["casa.exemplo.ts.net"])
        self.assertIn("casa.exemplo.ts.net", hosts)
        self.assertIn("https://casa.exemplo.ts.net", origins)


class BrowserTests(unittest.TestCase):
    def launched(self, platform, env):
        playwright = mock.Mock()
        with mock.patch.object(browser.sys, "platform", platform), mock.patch.dict("os.environ", env, clear=True):
            browser.launch(playwright)
        return playwright.chromium.launch.call_args.kwargs

    def test_windows_continua_com_edge_visivel(self):
        self.assertEqual({"headless": False, "channel": "msedge"}, self.launched("win32", {}))

    def test_linux_usa_chromium_sem_janela(self):
        self.assertEqual({"headless": True}, self.launched("linux", {}))


if __name__ == "__main__":
    unittest.main()
