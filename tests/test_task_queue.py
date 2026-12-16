import unittest
from mneme.core.task_queue import adicionar_tarefa


class SourceAwareQueueTests(unittest.TestCase):
    def test_task_persists_source_id(self):
        data = {"tasks": []}
        task = adicionar_tarefa(data, {"id": "7", "slug": "obra", "nome": "Obra", "fonte": "illusia"}, "obra_inteira")
        self.assertEqual(task["source_id"], "illusia")

    def test_legacy_work_defaults_to_lycantoons(self):
        data = {"tasks": []}
        task = adicionar_tarefa(data, {"id": "7", "slug": "obra", "nome": "Obra"}, "obra_inteira")
        self.assertEqual(task["source_id"], "lycantoons")


if __name__ == "__main__":
    unittest.main()
