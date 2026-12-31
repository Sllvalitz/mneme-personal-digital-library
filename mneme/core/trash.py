"""Lixeira: o que é apagado fica guardado por 30 dias antes de sumir de vez."""
from __future__ import annotations

import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mneme.core import storage

KEEP_DAYS = 30


def root_of(data_dir):
    return Path(data_dir) / "lixeira"


def discard(data_dir, paths, info):
    """Move `paths` (dentro de data_dir) para uma entrada nova da lixeira."""
    data_dir = Path(data_dir).resolve()
    now = datetime.now(timezone.utc)
    entry = root_of(data_dir) / f"{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    relative = [Path(p).resolve().relative_to(data_dir).as_posix() for p in paths if Path(p).exists()]
    storage.write_json(entry / "info.json", {**info, "apagado_em": now.isoformat(), "itens": relative})
    for item in relative:
        target = entry / "arquivos" / item
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(data_dir / item), str(target))
    return entry.name


def entries(data_dir):
    root = root_of(data_dir)
    if not root.is_dir():
        return []
    found = []
    for entry in sorted(root.iterdir()):
        info = storage.read_json(entry / "info.json", None, dict)
        if info:
            found.append((entry.name, info))
    return found


def purge(data_dir, days=KEEP_DAYS):
    limit = datetime.now(timezone.utc) - timedelta(days=days)
    removed = 0
    for name, info in entries(data_dir):
        if datetime.fromisoformat(info["apagado_em"]) <= limit:
            shutil.rmtree(root_of(data_dir) / name)
            removed += 1
    return removed


def restore(data_dir, name):
    data_dir = Path(data_dir).resolve()
    info = dict(entries(data_dir)).get(name)
    if info is None:
        raise ValueError("Item não encontrado na lixeira.")
    entry = root_of(data_dir) / name
    busy = [item for item in info["itens"]
            if (data_dir / item).exists() and (entry / "arquivos" / item).exists()]
    # Uma pasta de capítulo recriada vazia pela fila não impede a restauração.
    for item in list(busy):
        target = data_dir / item
        if target.is_dir() and not any(target.iterdir()):
            target.rmdir()
            busy.remove(item)
    if busy:
        raise ValueError("Já existe conteúdo novo em: " + ", ".join(busy))
    for item in info["itens"]:
        source = entry / "arquivos" / item
        if source.exists():
            (data_dir / item).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(data_dir / item))
    work = info.get("obra")
    if info.get("tipo") == "obra" and work:
        catalog = data_dir / "catalogo.json"
        works = storage.read_json(catalog, [], list)
        if not any(w.get("mneme_id") == work.get("mneme_id") for w in works):
            storage.write_json(catalog, works + [work])
        for filename, key in (("mneme_metadados.json", "metadados"), ("mneme_leitura.json", "leitura")):
            if info.get(key):
                current = storage.read_json(data_dir / filename, {}, dict)
                storage.write_json(data_dir / filename, {**info[key], **current})
    shutil.rmtree(entry)
