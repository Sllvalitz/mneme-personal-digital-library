import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mneme.core import download_control as dc
from mneme.core import engine


class _Quota:
    def reserve(self, *_):
        return {"used": 1, "limit": 9, "window_used": 1, "window_limit": 9}


class _Response:
    status_code = 200
    headers = {"content-type": "image/png"}
    content = b"\x89PNG\r\n\x1a\n" + b"0" * 600

    def raise_for_status(self):
        pass


class DownloadControlTests(unittest.TestCase):
    def test_page_order_is_complete_and_never_has_four_in_a_row(self):
        for total in (1, 2, 3, 4, 7, 20, 150):
            order = dc.page_order(total)
            self.assertEqual(sorted(order), list(range(1, total + 1)))
            if total > 3:
                self.assertLessEqual(dc._longest_run(order), 3)

    def test_random_wait_never_exceeds_the_limit(self):
        for _ in range(500):
            wait = dc.random_wait(5)
            self.assertTrue(1.0 <= wait <= 5, wait)
            self.assertEqual(wait, round(wait, 3))
        self.assertEqual(dc.random_wait(0), 0.0)

    def test_missing_page_is_recorded_and_the_others_are_kept(self):
        def get(url, **_):
            if url.endswith("/3"):
                raise ValueError("arquivo removido")
            return _Response()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller = engine.RequestController(0, state_path=root / "state.json")
            chapter = {"id": "a", "numero": 1}
            with mock.patch.object(engine, "load_chapters", return_value=[chapter]), \
                    mock.patch.object(engine, "work_root", return_value=root), \
                    mock.patch.object(engine.requests, "get", side_effect=get), \
                    contextlib.redirect_stdout(io.StringIO()):
                result = engine.download_work(
                    {"nome": "Teste", "id": "t"}, engine="native", fallback_playwright=False,
                    pages_provider=lambda *_: [f"https://x/{n}" for n in range(1, 7)],
                    controller=controller, quota=_Quota(),
                    options={"page_interval_seconds": 0, "chapter_interval_seconds": 0})
            folder = root / engine.chapter_folder_name(1)
            self.assertEqual(engine.chapter_pages(folder), (6, [3]))
            self.assertFalse((folder / ".ok").exists())
            self.assertEqual(result["pages_downloaded"], 5)


if __name__ == "__main__":
    unittest.main()
