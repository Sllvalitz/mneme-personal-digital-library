"""Gravação atômica e leitura que nunca troca um arquivo ilegível por um vazio."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

_LOCK = threading.RLock()


class CorruptFileError(RuntimeError):
    """O arquivo existe, não pode ser lido e não há cópia anterior válida."""


def _replace(source, destination):
    # No Windows, antivírus e leitores podem segurar o destino por um instante.
    for attempt in range(10):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.05 * (attempt + 1))


def write_bytes(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        _replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _backup_path(path):
    return path.with_name(path.name + ".bak")


def _parse(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    """Grava o JSON e mantém a versão anterior válida em `<nome>.bak`."""
    path = Path(path)
    content = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with _LOCK:
        if path.is_file():
            try:
                _parse(path)
            except (OSError, ValueError):
                pass  # não substitui uma cópia boa por um arquivo estragado
            else:
                write_bytes(_backup_path(path), path.read_bytes())
        write_bytes(path, content)


def read_json(path, default, expected=None):
    path = Path(path)
    with _LOCK:
        if not path.exists():
            return default
        try:
            data = _parse(path)
            if expected and not isinstance(data, expected):
                raise ValueError("formato inesperado")
            return data
        except (OSError, ValueError) as error:
            _preserve(path)
            backup = _backup_path(path)
            if backup.is_file():
                try:
                    data = _parse(backup)
                    if not expected or isinstance(data, expected):
                        print(f"AVISO: {path.name} ilegível. Usando a cópia anterior.")
                        return data
                except (OSError, ValueError):
                    pass
            raise CorruptFileError(
                f"O arquivo {path} está ilegível e não foi sobrescrito. Restaure um backup.") from error


def _preserve(path):
    """Guarda uma única cópia do arquivo estragado para recuperação manual."""
    if any(path.parent.glob(path.name + ".corrompido-*")):
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    try:
        shutil.copy2(path, path.with_name(f"{path.name}.corrompido-{stamp}"))
    except OSError:
        pass
