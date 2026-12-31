"""Ver e recuperar o que foi apagado. Feche o Mnḗmē antes de restaurar.

    python -m mneme.tools.lixeira listar
    python -m mneme.tools.lixeira restaurar <id>
    python -m mneme.tools.lixeira esvaziar
"""
from __future__ import annotations

import argparse
from pathlib import Path

from mneme.core import trash

DATA = Path(__file__).resolve().parents[2] / "data"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Lixeira do Mneme")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("listar")
    sub.add_parser("restaurar").add_argument("id")
    sub.add_parser("esvaziar")
    args = parser.parse_args(argv)
    if args.command == "listar":
        found = trash.entries(DATA)
        for name, info in found:
            print(f"{name}  {info.get('descricao', '')}")
        if not found:
            print("A lixeira está vazia.")
    elif args.command == "restaurar":
        try:
            trash.restore(DATA, args.id)
        except ValueError as error:
            raise SystemExit(str(error))
        print("Restaurado.")
    else:
        print(f"{trash.purge(DATA, days=0)} item(ns) removido(s) de vez.")


if __name__ == "__main__":
    main()
