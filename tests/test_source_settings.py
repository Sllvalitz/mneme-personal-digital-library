import unittest

from mneme.sources import source_settings


class ConfigWebTests(unittest.TestCase):
    def test_rejects_value_below_minimum_without_writing(self):
        with self.assertRaisesRegex(ValueError, "entre 5"):
            source_settings.save_settings("lycantoons", {"min_interval_seconds": 1, "page_interval_seconds": 2,
                                             "chapter_interval_seconds": 5})

    def test_rejects_unknown_source(self):
        with self.assertRaises(ValueError):
            source_settings.save_settings("outra", {})


if __name__ == "__main__":
    unittest.main()
