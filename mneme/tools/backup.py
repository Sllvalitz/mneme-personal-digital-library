"""Backup e restauração do acervo.

    python -m mneme.tools.backup criar D:\\backup-mneme
    python -m mneme.tools.backup restaurar D:\\backup-mneme C:\\mneme-restaurado

Feche o Mnḗmē antes de `criar`. Nada é apagado no destino: arquivos que mudaram
têm a versão antiga movida para `versoes/<data>`.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from mneme.core import layout

SKIP = {"backups", "logs", "api_cache", "lixeira"}


def _stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def snapshot_state(data_dir, keep=14):
    """Copia só os registros (JSON), sem imagens, para `data/backups/estado`."""
    data_dir = Path(data_dir)
    root = data_dir / "backups" / "estado"
    files = [p for p in data_dir.rglob("*")
             if p.is_file() and p.suffix in (".json", ".jsonl")
             and not SKIP.intersection(p.relative_to(data_dir).parts)]
    database = data_dir / "mneme.db"
    if not files and not database.is_file():
        return None
    destination = root / _stamp()
    if database.is_file():
        destination.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(database)) as source_db, closing(sqlite3.connect(destination / "mneme.db")) as copy:
            source_db.backup(copy)
    for source in files:
        target = destination / source.relative_to(data_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for old in sorted(p for p in root.iterdir() if p.is_dir())[:-keep]:
        shutil.rmtree(old)
    return destination


def create(destination, base=None):
    data = Path(base) / "data" if base else layout.DATA_DIR
    config = Path(base) if base else layout.CONFIG_DIR
    data, destination = data.resolve(), Path(destination).resolve()
    if not data.is_dir():
        raise SystemExit(f"Pasta de dados não encontrada: {data}")
    if destination == data or data in destination.parents:
        raise SystemExit("O destino do backup precisa ficar fora da pasta data.")
    sources = [p for p in data.rglob("*") if p.is_file() and p.suffix not in (".tmp", ".part")
               and p.relative_to(data).parts[0] != "lixeira"]
    configs = [p for p in (config / "config.json", config / "config_fontes.json") if p.is_file()]
    # No backup a estrutura é sempre data/ + ajustes, onde quer que as pastas estejam.
    names = [(p, Path("data") / p.relative_to(data)) for p in sources]
    names += [(p, Path(p.name)) for p in configs]
    mirror, versions = destination / "arquivos", destination / "versoes" / _stamp()
    copied = 0
    for source, relative in names:
        target = mirror / relative
        if target.is_file():
            a, b = source.stat(), target.stat()
            if a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) < 2:
                continue
            old = versions / relative
            old.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(target), str(old))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied += 1
    return copied, len(names)


def restore(origin, destination):
    """Restaura para uma pasta vazia; nunca grava por cima de um acervo."""
    mirror, destination = Path(origin) / "arquivos", Path(destination)
    if not mirror.is_dir():
        raise SystemExit(f"Backup não encontrado em {origin}")
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit("A pasta de destino precisa estar vazia.")
    shutil.copytree(mirror, destination, dirs_exist_ok=True)
    return sum(1 for p in destination.rglob("*") if p.is_file())


def main(argv=None):
    parser = argparse.ArgumentParser(description="Backup do Mneme")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("criar").add_argument("destino")
    command = sub.add_parser("restaurar")
    command.add_argument("origem")
    command.add_argument("destino")
    args = parser.parse_args(argv)
    if args.command == "criar":
        copied, total = create(args.destino)
        print(f"Backup concluído: {copied} arquivo(s) copiado(s) de {total}.")
    else:
        print(f"Restaurados {restore(args.origem, args.destino)} arquivo(s).")


if __name__ == "__main__":
    sys.exit(main())
