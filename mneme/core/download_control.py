# -*- coding: utf-8 -*-
"""Controle de cada download (pausar e cancelar) e o ritmo variável das requisições.

Cada download roda em sua própria thread e tem o próprio controle. O código de
download continua usando `core.CANCEL_DOWNLOAD`, que aqui enxerga só o download
da thread atual, e chama `checkpoint()` nos pontos em que pode pausar.
"""
from __future__ import annotations

import random
import threading
import time

MAX_SEQUENTIAL = 3


class DownloadControl:
    def __init__(self):
        self.cancel = threading.Event()
        self.paused = threading.Event()


_LOCAL = threading.local()
_DEFAULT = DownloadControl()


def set_retry_listener(listener):
    """Quem quer saber das novas tentativas do download desta thread (None desliga)."""
    _LOCAL.on_retry = listener


def notify_retry(attempt: int, maximum: int, delay: float):
    listener = getattr(_LOCAL, "on_retry", None)
    if listener:
        listener(attempt, maximum, delay)


def bind(control: DownloadControl | None):
    _LOCAL.control = control


def current() -> DownloadControl:
    return getattr(_LOCAL, "control", None) or _DEFAULT


class CancelSignal:
    """Mesma interface de um `threading.Event`, apontando para o download da thread."""
    def is_set(self): return current().cancel.is_set()
    def set(self): current().cancel.set()
    def clear(self): current().cancel.clear()


def checkpoint() -> bool:
    """Espera enquanto o download estiver pausado. Retorna True se foi cancelado."""
    control = current()
    while control.paused.is_set() and not control.cancel.is_set():
        time.sleep(0.2)
    return control.cancel.is_set()


def random_wait(limit: float, floor_ratio: float = 0.2) -> float:
    """Sorteia uma espera até `limit` (nunca acima), com 3 casas decimais."""
    limit = float(limit)
    if limit <= 0:
        return 0.0
    return min(limit, round(random.uniform(limit * floor_ratio, limit), 3))


def pause_up_to(limit: float):
    """Pausa sorteada, interrompida na hora se o download for cancelado."""
    wait = random_wait(limit)
    if wait:
        current().cancel.wait(wait)


def _longest_run(order) -> int:
    best = run = 1
    for before, after in zip(order, order[1:]):
        run = run + 1 if after == before + 1 else 1
        best = max(best, run)
    return best


def page_order(total: int) -> list[int]:
    """Páginas 1..total em ordem sorteada, sem repetir e com no máximo 3 seguidas."""
    order = list(range(1, total + 1))
    if total <= MAX_SEQUENTIAL:
        random.shuffle(order)
        return order
    while True:
        random.shuffle(order)
        if _longest_run(order) <= MAX_SEQUENTIAL:
            return order
