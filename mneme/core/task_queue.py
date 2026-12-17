# -*- coding: utf-8 -*-
"""Fila local e persistente de tarefas do Mneme. Não realiza rede."""
from __future__ import annotations
import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

VALID_STATUSES = {"pending", "running", "completed", "failed", "interrupted", "paused_limit", "cancelled"}


def _utc_timestamp():
    return datetime.now(timezone.utc).isoformat()


def load_queue(path, recover=True):
    """recover=True marca tarefas "running" como "interrupted" (use só na inicialização do programa)."""
    path = Path(path)
    if not path.exists():
        return {"version": 1, "updated_at": _utc_timestamp(), "tasks": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Arquivo da fila inválido; nenhuma alteração foi feita: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("tasks"), list):
        raise ValueError("Estrutura da fila inválida; arquivo preservado.")
    for task in data["tasks"]:
        if not isinstance(task, dict) or task.get("status") not in VALID_STATUSES:
            raise ValueError("Há uma tarefa inválida na fila; arquivo preservado.")
    changed = False
    for task in (data["tasks"] if recover else []):
        if task["status"] == "running":
            task["status"] = "interrupted"
            task["updated_at"] = _utc_timestamp()
            changed = True
    if changed:
        save_queue(path, data)
    return data


def save_queue(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(data)
    payload["updated_at"] = _utc_timestamp()
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def add_task(data, work, run_mode, start_value=None, end=None):
    if run_mode not in {"obra_inteira", "intervalo"}:
        raise ValueError("Modo de tarefa inválido.")
    if run_mode == "intervalo":
        if start_value is None or end is None or float(start_value) > float(end):
            raise ValueError("Intervalo inválido: capítulo inicial deve ser menor ou igual ao final.")
        start_value, end = str(start_value), str(end)
    else:
        start_value = end = None
    task = {
        "id": uuid.uuid4().hex[:12],
        "work_id": str(work.get("id", "")),
        "source_id": str(work.get("fonte", "lycantoons") or "lycantoons"),
        "slug": str(work.get("slug", "")),
        "work_name": str(work.get("nome", work.get("slug", "Obra"))),
        "mode": run_mode,
        "start": start_value,
        "end": end,
        "status": "pending",
        "created_at": _utc_timestamp(),
        "updated_at": _utc_timestamp(),
        "last_result": None,
    }
    data["tasks"].append(task)
    return task


def update_status(data, task_id, status, result=None):
    if status not in VALID_STATUSES:
        raise ValueError("Status de tarefa inválido.")
    for task in data["tasks"]:
        if task.get("id") == task_id:
            task["status"] = status
            task["updated_at"] = _utc_timestamp()
            task["last_result"] = result
            return task
    raise KeyError(task_id)


def pending_tasks_of(data):
    return [t for t in data["tasks"] if t["status"] in {"pending", "interrupted", "paused_limit"}]


def clear_finished(data):
    """Tira da fila o que já terminou ou foi cancelado; devolve quantas saíram."""
    before_state = len(data["tasks"])
    data["tasks"] = [t for t in data["tasks"] if t["status"] not in {"completed", "cancelled"}]
    return before_state - len(data["tasks"])
