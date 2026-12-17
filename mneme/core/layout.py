# -*- coding: utf-8 -*-
"""Layout de armazenamento do Μνήμη e migração local segura.

Código e assets permanecem na raiz do projeto. Dados persistentes ficam em
`data/`; cada obra fica em `data/obras/`. A migração nunca sobrescreve destinos.
"""
from __future__ import annotations
import json
import os
import sys
import shutil
sys.dont_write_bytecode = True
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
WORKS_DIR = DATA_DIR / "obras"

DATA_FILES = {
    "catalogo.json", "fila_tarefas.json",
    "quota_state.json", "session_state.json", "quota_state_illusia.json",
    "session_state_illusia.json", "lycantoons_leitura.json",
    "lycantoons_metadados.json", "mneme_leitura.json", "mneme_metadados.json",
}
DATA_DIRS = {"logs", "covers", "cache", "backups", "quarentena"}
RENAMED_DATA_FILES = {
    "lycantoons_leitura.json": "mneme_leitura.json",
    "lycantoons_metadados.json": "mneme_metadados.json",
}


def _is_work_dir(path: Path) -> bool:
    return path.is_dir() and (path / "capitulos.json").is_file() and (path / "ids.json").is_file()


def _move_no_overwrite(src: Path, dst: Path, report: list[str]) -> None:
    if not src.exists():
        return
    if dst.exists():
        report.append(f"CONFLITO preservado (não sobrescrito): {src.name} -> {dst}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    report.append(f"Movido: {src.name} -> {dst.relative_to(BASE_DIR)}")


def prepare_layout() -> list[str]:
    """Organiza arquivos legados de forma idempotente e sem apagar dados."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WORKS_DIR.mkdir(parents=True, exist_ok=True)
    report: list[str] = []

    for name in sorted(DATA_FILES):
        _move_no_overwrite(BASE_DIR / name, DATA_DIR / name, report)
    for name in sorted(DATA_DIRS):
        _move_no_overwrite(BASE_DIR / name, DATA_DIR / name, report)

    # Arquivos de dados que ainda levavam o nome do site de origem passam a usar o do projeto.
    for old, new in sorted(RENAMED_DATA_FILES.items()):
        _move_no_overwrite(DATA_DIR / old, DATA_DIR / new, report)

    # Mapas JSON auxiliares antigos, fora do formato padrão de pasta de obra.
    imports_dir = DATA_DIR / "imports"
    for item in sorted(BASE_DIR.glob("capitulos_*.json"), key=lambda p: p.name.casefold()):
        _move_no_overwrite(item, imports_dir / item.name, report)
    legacy_readme = BASE_DIR / "LEIA-ME_Mneme.txt"
    if legacy_readme.exists():
        _move_no_overwrite(legacy_readme, DATA_DIR / "archive" / legacy_readme.name, report)
    old_pycache = BASE_DIR / "__pycache__"
    if old_pycache.exists():
        # É só cache do Python (recriado quando necessário): pode ser apagado.
        shutil.rmtree(old_pycache, ignore_errors=True)

    # Pastas de obras: somente diretórios reconhecidos por seus dois mapas.
    for item in sorted(BASE_DIR.iterdir(), key=lambda p: p.name.casefold()):
        if item.name in {"data", ".git", ".venv", "venv", "__pycache__"}:
            continue
        if _is_work_dir(item):
            _move_no_overwrite(item, WORKS_DIR / item.name, report)

    # Corrige caminhos absolutos antigos no catálogo após mover as obras.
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
