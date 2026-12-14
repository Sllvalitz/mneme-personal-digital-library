# -*- coding: utf-8 -*-
"""Organizador interno da pasta local do Μνήμη.

Uso: python organizar_mneme.py [--dry-run]
A execução normal move dados legados para data/ sem sobrescrever destinos.
"""
import argparse
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import estrutura


def main():
    parser = argparse.ArgumentParser(description="Organiza os dados locais do Μνήμη.")
    parser.add_argument("--dry-run", action="store_true", help="Mostra o que seria organizado, sem mover nada.")
    args = parser.parse_args()
    if args.dry_run:
        base = estrutura.BASE_DIR
        print("Prévia da organização (nenhum arquivo será movido):")
        for name in sorted(estrutura.DATA_FILES):
            if (base / name).exists(): print(f"  {name} -> data/{name}")
        for name in sorted(estrutura.DATA_DIRS):
            if (base / name).exists(): print(f"  {name}/ -> data/{name}/")
        for item in sorted(base.glob("capitulos_*.json")):
            print(f"  {item.name} -> data/imports/{item.name}")
        if (base / "LEIA-ME_Mneme.txt").exists(): print("  LEIA-ME_Mneme.txt -> data/archive/LEIA-ME_Mneme.txt")
        if (base / "__pycache__").exists(): print("  __pycache__/ -> data/cache/python/")
        for item in sorted(base.iterdir(), key=lambda p: p.name.casefold()):
            if estrutura._is_work_dir(item): print(f"  {item.name}/ -> data/obras/{item.name}/")
        return
    report = estrutura.prepare_layout()
    print("Organização do Μνήμη concluída." if report else "Estrutura já organizada; nenhuma movimentação necessária.")
    for line in report: print(" -", line)
    print(f"\nDados: {estrutura.DATA_DIR}")
    print(f"Obras: {estrutura.WORKS_DIR}")
    if any("CONFLITO" in x for x in report):
        print("\nAtenção: conflitos foram preservados na origem. Resolva-os manualmente após conferir os arquivos.")

if __name__ == "__main__":
    main()
