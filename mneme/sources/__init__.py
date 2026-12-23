"""Camada de adaptadores de fontes do Μνήμη."""
from pathlib import Path

from .registry import SourceRegistry

__all__ = ["SourceRegistry", "build_registry", "ADAPTERS_DIR"]

ADAPTERS_DIR = Path(__file__).resolve().parent / "adapters"


def build_registry(core):
    """Carrega todos os adaptadores de `mneme/sources/adapters`.

    `core` é a infraestrutura compartilhada (mneme.core.engine). O resultado do
    carregamento, com os erros de cada arquivo, fica em `registry.load_report`.
    """
    registry = SourceRegistry()
    registry.load_report = registry.load_plugins(ADAPTERS_DIR, {"core": core})
    return registry
