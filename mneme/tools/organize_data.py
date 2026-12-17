# -*- coding: utf-8 -*-
"""Organizador interno da pasta local do Μνήμη.

Uso: python -m mneme.tools.organize_data [--dry-run]
A execução normal cria as pastas de dados e atualiza nomes e caminhos antigos,
sem sobrescrever destinos.
"""
import argparse
import sys
sys.dont_write_bytecode = True
from mneme.core import layout


def main():
    parser = argparse.ArgumentParser(description="Organiza os dados locais do Μνήμη.")
    parser.add_argument("--dry-run", action="store_true", help="Mostra o que seria organizado, sem mover nada.")
    args = parser.parse_args()
    if args.dry_run:
        print("Prévia da organização (nenhum arquivo será alterado):")
        for old, new in sorted(layout.RENAMED_DATA_FILES.items()):
            if (layout.DATA_DIR / old).exists(): print(f"  data/{old} -> data/{new}")
        if (layout.BASE_DIR / "__pycache__").exists(): print("  __pycache__/ (cache do Python, será apagado)")
        return
    report = layout.prepare_layout()
    print("Organização do Μνήμη concluída." if report else "Estrutura já organizada; nenhuma movimentação necessária.")
    for line in report: print(" -", line)
    print(f"\nDados: {layout.DATA_DIR}")
    print(f"Obras: {layout.WORKS_DIR}")
    if any("CONFLITO" in x for x in report):
        print("\nAtenção: os arquivos em conflito foram preservados. Resolva-os manualmente após conferir os arquivos.")

if __name__ == "__main__":
    main()
