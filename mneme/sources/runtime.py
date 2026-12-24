# -*- coding: utf-8 -*-
"""Limites, esperas e bloqueio isolados para cada adaptador de `sources/adapters`.

Cada fonte tem o próprio controlador de requisições, a própria cota (dia e janela de 6 h)
e o próprio estado de bloqueio. O adaptador não precisa fazer nada: o `core` que ele
recebe em `create_adapter(context)` já é o `ScopedCore` da fonte.
"""
from __future__ import annotations

import json
import os

DEFAULTS = {
    "min_interval_seconds": 10.0,
    "page_interval_seconds": 2.0,
    "chapter_interval_seconds": 5.0,
    "daily_chapter_limit": 60,
    "rolling_window_chapter_limit": 30,
    "rolling_window_hours": 6,
}
_RUNTIMES: dict = {}


class SourceRuntime:
    def __init__(self, core, source_id: str):
        self.core, self.source_id, self.name = core, source_id, source_id
        self._controller = self._budget = None

    @property
    def path(self):
        return self.core.ROOT / "limites_fontes.json"

    def _read_all(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}

    def settings(self) -> dict:
        stored = self._read_all().get(self.source_id) or {}
        return {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}

    def controller(self):
        if self._controller is None:
            retry = self.core.CONFIG["retry"]
            self._controller = self.core.RequestController(
                min_interval_seconds=self.settings()["min_interval_seconds"],
                state_path=self.core.ROOT / f"session_state_{self.source_id}.json",
                randomize=True,
                retry_base_seconds=retry["base_delay_seconds"],
                retry_max_attempts=retry["max_attempts"],
                retry_max_delay_seconds=retry["max_delay_seconds"])
        return self._controller

    def budget(self):
        if self._budget is None:
            s = self.settings()
            self._budget = self.core.DailyChapterBudget(
                self.core.ROOT / f"quota_state_{self.source_id}.json", s["daily_chapter_limit"],
                s["rolling_window_chapter_limit"], s["rolling_window_hours"])
        return self._budget

    def update(self, values: dict):
        data = self._read_all()
        data[self.source_id] = {**self.settings(), **values}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, self.path)
        current = data[self.source_id]
        self.controller().min_interval_seconds = float(current["min_interval_seconds"])
        self.budget().daily_limit = current["daily_chapter_limit"]
        self.budget().rolling_limit = current["rolling_window_chapter_limit"]


class ScopedCore:
    """O núcleo visto por um adaptador: igual ao real, mas com os limites da própria fonte."""

    def __init__(self, core, runtime: SourceRuntime):
        self._core, self._runtime = core, runtime

    def __getattr__(self, name):
        return getattr(self._core, name)

    @property
    def REQUEST_CONTROLLER(self):
        return self._runtime.controller()

    @property
    def DAILY_BUDGET(self):
        return self._runtime.budget()

    def download_work(self, work, **kwargs):
        kwargs.setdefault("controller", self._runtime.controller())
        kwargs.setdefault("quota", self._runtime.budget())
        kwargs.setdefault("options", self._runtime.settings())
        return self._core.download_work(work, **kwargs)


def runtime_for(core, source_id: str) -> SourceRuntime:
    runtime = _RUNTIMES.get(source_id)
    if runtime is None or runtime.core is not core:
        runtime = _RUNTIMES[source_id] = SourceRuntime(core, source_id)
    return runtime


def loaded_runtimes() -> dict:
    return dict(_RUNTIMES)
