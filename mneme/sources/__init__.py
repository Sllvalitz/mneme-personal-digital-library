"""Camada de adaptadores de fontes do Μνήμη."""
from .registry import SourceRegistry

__all__ = ["SourceRegistry", "build_registry"]


def build_registry(core):
    """Cria o registro com os adaptadores que já vêm com o Mneme.

    `core` é o módulo de infraestrutura compartilhada (mneme.core.engine). Cada adaptador
    nativo fica em `mneme/sources/builtin/<site>.py` e exporta `create_adapter`.
    """
    from .builtin import illusia, lycantoons

    registry = SourceRegistry()
    for module in (lycantoons, illusia):
        registry.register(module.create_adapter(core))
    return registry
