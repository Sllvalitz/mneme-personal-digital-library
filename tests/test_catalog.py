import unittest
from mneme.sources.catalog import normalize_title, group_candidates

class CatalogTests(unittest.TestCase):
    def test_normalize_title_ignores_case_accents_and_punctuation(self):
        self.assertEqual(normalize_title("Lorde dos Mistérios!"), normalize_title("lorde dos misterios"))
    def test_groups_same_title_but_preserves_source_candidates(self):
        groups = group_candidates([
            {"title":"Solo Leveling", "source_id":"a", "source_name":"A", "url":"https://a.example/1"},
            {"title":"solo-leveling", "source_id":"b", "source_name":"B", "url":"https://b.example/2"},
        ])
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]["candidates"]), 2)

if __name__ == "__main__": unittest.main()
