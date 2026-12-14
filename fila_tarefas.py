# -*- coding: utf-8 -*-
"""Fila local e persistente de tarefas do Lycantoons V6. Não realiza rede."""
from __future__ import annotations
import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

STATUS_VALIDOS = {"pending", "running", "completed", "failed", "interrupted", "paused_limit", "cancelled"}


def _agora():
    return datetime.now(timezone.utc).isoformat()


def carregar_fila(path, recuperar=True):
    """recuperar=True marca tarefas "running" como "interrupted" (use só na inicialização do programa)."""
    path = Path(path)
    if not path.exists():
        return {"version": 1, "updated_at": _agora(), "tasks": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Arquivo da fila inválido; nenhuma alteração foi feita: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("tasks"), list):
        raise ValueError("Estrutura da fila inválida; arquivo preservado.")
    for task in data["tasks"]:
        if not isinstance(task, dict) or task.get("status") not in STATUS_VALIDOS:
            raise ValueError("Há uma tarefa inválida na fila; arquivo preservado.")
    changed = False
    for task in (data["tasks"] if recuperar else []):
        if task["status"] == "running":
            task["status"] = "interrupted"
            task["updated_at"] = _agora()
            changed = True
    if changed:
        salvar_fila(path, data)
    return data


def salvar_fila(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(data)
    payload["updated_at"] = _agora()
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


def adicionar_tarefa(data, obra, modo, inicio=None, fim=None):
    if modo not in {"obra_inteira", "intervalo"}:
        raise ValueError("Modo de tarefa inválido.")
    if modo == "intervalo":
        if inicio is None or fim is None or float(inicio) > float(fim):
            raise ValueError("Intervalo inválido: capítulo inicial deve ser menor ou igual ao final.")
        inicio, fim = str(inicio), str(fim)
    else:
        inicio = fim = None
    task = {
        "id": uuid.uuid4().hex[:12],
        "work_id": str(obra.get("id", "")),
        "source_id": str(obra.get("fonte", "lycantoons") or "lycantoons"),
        "slug": str(obra.get("slug", "")),
        "work_name": str(obra.get("nome", obra.get("slug", "Obra"))),
        "mode": modo,
        "start": inicio,
        "end": fim,
        "status": "pending",
        "created_at": _agora(),
        "updated_at": _agora(),
        "last_result": None,
    }
    data["tasks"].append(task)
    return task


def atualizar_status(data, task_id, status, result=None):
    if status not in STATUS_VALIDOS:
        raise ValueError("Status de tarefa inválido.")
    for task in data["tasks"]:
        if task.get("id") == task_id:
            task["status"] = status
            task["updated_at"] = _agora()
            task["last_result"] = result
            return task
    raise KeyError(task_id)


def tarefas_pendentes(data):
    return [t for t in data["tasks"] if t["status"] in {"pending", "interrupted", "paused_limit"}]


def limpar_encerradas(data):
    """Tira da fila o que já terminou ou foi cancelado; devolve quantas saíram."""
    antes = len(data["tasks"])
    data["tasks"] = [t for t in data["tasks"] if t["status"] not in {"completed", "cancelled"}]
    return antes - len(data["tasks"])
