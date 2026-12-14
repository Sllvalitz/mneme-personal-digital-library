# -*- coding: utf-8 -*-
"""Compatibilidade retroativa para imports antigos de `fonte_illusia`.

A implementação foi movida para `fontes.illusia` para manter os conectores
agrupados. Novos módulos devem importar o adaptador pelo pacote `fontes`.
"""
from fontes.illusia import *  # noqa: F401,F403
