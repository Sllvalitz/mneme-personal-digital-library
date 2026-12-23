import tempfile
import unittest
from pathlib import Path

from mneme.core import engine
from mneme.sources import runtime


class _Core:
    """Núcleo mínimo gravando em pasta temporária."""
    def __init__(self, root):
        self.ROOT, self.CONFIG = Path(root), engine.CONFIG
        self.RequestController = engine.RequestController
        self.DailyChapterBudget = engine.DailyChapterBudget


class SourceRuntimeTests(unittest.TestCase):
    def test_each_source_has_its_own_limits_and_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = _Core(tmp)
            one, two = runtime.SourceRuntime(core, "uma"), runtime.SourceRuntime(core, "outra")
            one.update({"daily_chapter_limit": 7, "min_interval_seconds": 6.0})
            self.assertEqual(one.budget().daily_limit, 7)
            self.assertEqual(two.budget().daily_limit, runtime.DEFAULTS["daily_chapter_limit"])
            self.assertNotEqual(one.budget().state_path, two.budget().state_path)
            self.assertNotEqual(one.controller().state_path, two.controller().state_path)
            self.assertIs(runtime.ScopedCore(core, one).REQUEST_CONTROLLER, one.controller())
            self.assertEqual(runtime.SourceRuntime(core, "uma").settings()["daily_chapter_limit"], 7)


if __name__ == "__main__":
    unittest.main()
