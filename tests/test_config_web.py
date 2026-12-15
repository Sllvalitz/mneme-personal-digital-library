import unittest

from fontes import config_web


class ConfigWebTests(unittest.TestCase):
    def test_recusa_valor_abaixo_do_minimo_sem_gravar(self):
        with self.assertRaisesRegex(ValueError, "entre 5"):
            config_web.salvar("lycantoons", {"min_interval_seconds": 1, "page_interval_seconds": 2,
                                             "chapter_interval_seconds": 5})

    def test_recusa_fonte_desconhecida(self):
        with self.assertRaises(ValueError):
            config_web.salvar("outra", {})


if __name__ == "__main__":
    unittest.main()
