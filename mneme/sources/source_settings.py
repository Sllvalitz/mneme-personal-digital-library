# -*- coding: utf-8 -*-
"""Tempos de cada fonte editáveis pela interface, com piso de segurança."""
import json
import math
import os

from mneme.core import engine as g
from .builtin import illusia

MAXIMO = 600.0

# (seção, chave, rótulo, mínimo, recomendado, explicação)
CAMPOS = {
    "lycantoons": [
        ("requests", "min_interval_seconds", "Intervalo entre requisições (s)", 5.0, 10.0,
         "Vale para buscas, mapa, API e imagens. Menor que isso aumenta o risco de HTTP 429 ou bloqueio."),
        ("download", "page_interval_seconds", "Pausa após cada página (s)", 1.0, 2.0,
         "Soma-se ao intervalo entre requisições. Páginas em sequência rápida pesam no servidor."),
        ("download", "chapter_interval_seconds", "Pausa entre capítulos (s)", 3.0, 5.0,
         "Dá um respiro entre capítulos, principalmente em lotes grandes."),
    ],
    "illusia": [
        ("illusia", "min_interval_seconds", "Intervalo entre requisições (s)", 3.0, 5.0,
         "Vale para todas as consultas à fonte. Menor que isso aumenta o risco de recusa de acesso."),
    ],
}
NOMES = {"lycantoons": "Lycan Toons", "illusia": "Illusia"}


def _dados(fonte):
    return g.CONFIG if fonte == "lycantoons" else illusia.carregar_config_fontes()


def _limites(fonte):
    c = g.CONFIG["limits"] if fonte == "lycantoons" else _dados(fonte)["illusia"]
    return (f"Limites fixos desta tela: {c['daily_chapter_limit']} capítulos por dia e "
            f"{c['rolling_window_chapter_limit']} a cada {c['rolling_window_hours']} horas.")


def ler():
    return [{"id": fonte, "nome": NOMES[fonte], "limites": _limites(fonte), "campos": [
        {"secao": s, "chave": k, "rotulo": r, "minimo": mi, "recomendado": rec, "ajuda": a,
         "valor": _dados(fonte)[s][k], "maximo": MAXIMO}
        for s, k, r, mi, rec, a in campos]} for fonte, campos in CAMPOS.items()]


def salvar(fonte, valores):
    """Valida tudo antes de gravar; aplica sem reiniciar o servidor."""
    if fonte not in CAMPOS:
        raise ValueError("Fonte sem configurações editáveis.")
    novos = {}
    for _secao, chave, rotulo, minimo, *_ in CAMPOS[fonte]:
        try:
            v = float(valores[chave])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{rotulo}: informe um número.")
        if not math.isfinite(v) or not minimo <= v <= MAXIMO:
            raise ValueError(f"{rotulo}: use um valor entre {minimo:g} e {MAXIMO:g}.")
        novos[chave] = v
    dados = json.loads(json.dumps(_dados(fonte)))
    for secao, chave, *_ in CAMPOS[fonte]:
        dados[secao][chave] = novos[chave]
    caminho = g.CONFIG_PATH if fonte == "lycantoons" else illusia.CONFIG_FONTES_PATH
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporario, caminho)
    if fonte == "lycantoons":
        for secao, chave, *_ in CAMPOS[fonte]:
            g.CONFIG[secao][chave] = novos[chave]
        g.REQUEST_CONTROLLER.min_interval_seconds = novos["min_interval_seconds"]
    else:
        illusia.config()["min_interval_seconds"] = novos["min_interval_seconds"]
        illusia._EST["ctrl"].min_interval_seconds = novos["min_interval_seconds"]
