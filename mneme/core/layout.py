# -*- coding: utf-8 -*-
"""Layout de armazenamento do Μνήμη.

Código e assets ficam fora de `data/`. Dados persistentes ficam em `data/`;
cada obra fica em `data/obras/`. Nenhum destino existente é sobrescrito.
"""
from __future__ import annotations
import json
import os
import sys
import shutil
sys.dont_write_bytecode = True
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


def _directory(variable, default):
    value = os.environ.get(variable, "").strip()
    return Path(value).expanduser().resolve() if value else default


DATA_DIR = _directory("MNEME_DATA_DIR", BASE_DIR / "data")
CONFIG_DIR = _directory("MNEME_CONFIG_DIR", BASE_DIR)
WORKS_DIR = DATA_DIR / "obras"

RENAMED_DATA_FILES = {
    "lycantoons_leitura.json": "mneme_leitura.json",
    "lycantoons_metadados.json": "mneme_metadados.json",
}


def _move_no_overwrite(src: Path, dst: Path, report: list[str]) -> None:
    if not src.exists():
        return
    if dst.exists():
        report.append(f"CONFLITO preservado (não sobrescrito): {src.name} -> {dst}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    report.append(f"Movido: {src.name} -> {dst}")


def prepare_layout() -> list[str]:
    """Cria as pastas de dados e atualiza nomes e caminhos, sem apagar dados."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WORKS_DIR.mkdir(parents=True, exist_ok=True)
    report: list[str] = []

    # Arquivos de dados que ainda levavam o nome do site de origem passam a usar o do projeto.
    # Migração recente: pode ser removida numa fase futura.
    for old, new in sorted(RENAMED_DATA_FILES.items()):
        _move_no_overwrite(DATA_DIR / old, DATA_DIR / new, report)

    old_pycache = BASE_DIR / "__pycache__"
    if old_pycache.exists():
        # É só cache do Python (recriado quando necessário): pode ser apagado.
        shutil.rmtree(old_pycache, ignore_errors=True)

    # Corrige caminhos absolutos no catálogo (ex.: a pasta do projeto mudou de lugar).
    catalog = DATA_DIR / "catalogo.json"
    if catalog.is_file():
        try:
            data = json.loads(catalog.read_text(encoding="utf-8-sig"))
            changed = False
            if isinstance(data, list):
                for work in data:
                    if not isinstance(work, dict) or not work.get("pasta"):
                        continue
                    target = WORKS_DIR / str(work["pasta"])
                    if target.exists():
                        new_path = str(target.resolve())
                        if work.get("diretorio") != new_path:
                            work["diretorio"] = new_path
                            changed = True
            if changed:
                tmp = catalog.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                os.replace(tmp, catalog)
                report.append("Atualizados caminhos das obras em data/catalogo.json")
        except (OSError, ValueError, TypeError) as exc:
            report.append(f"AVISO: catálogo não alterado; falha ao atualizar caminhos: {exc}")

    return report
