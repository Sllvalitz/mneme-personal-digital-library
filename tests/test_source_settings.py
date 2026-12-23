import unittest

from mneme.sources import source_settings


class ConfigWebTests(unittest.TestCase):
    def test_rejects_value_below_minimum_without_writing(self):
        with self.assertRaisesRegex(ValueError, "entre 5"):
            source_settings.save_settings("lycantoons", {"min_interval_seconds": 1, "page_interval_seconds": 2,
                                             "chapter_interval_seconds": 5})

    def test_rejects_invalid_chapter_limit_without_writing(self):
        values = {"min_interval_seconds": 10, "page_interval_seconds": 2, "chapter_interval_seconds": 5}
        for bad in (0, 1.5, 100000):
            with self.assertRaisesRegex(ValueError, "Capítulos por dia"):
                source_settings.save_settings("lycantoons", {**values, "daily_chapter_limit": bad})

    def test_lists_limits_for_each_source(self):
        for source in source_settings.list_settings():
            keys = {field["chave"] for field in source["campos"]}
            self.assertLessEqual({"daily_chapter_limit", "rolling_window_chapter_limit"}, keys)

    def test_rejects_unknown_source(self):
        with self.assertRaises(ValueError):
            source_settings.save_settings("outra", {})


if __name__ == "__main__":
    unittest.main()
