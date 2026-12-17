# -*- coding: utf-8 -*-
"""Tempos de cada fonte editáveis pela interface, com piso de segurança."""
import json
import math
import os

from mneme.core import engine as g
from .builtin import illusia

MAXIMUM = 600.0

# (seção, chave, rótulo, mínimo, recomendado, explicação)
FIELDS = {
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
NAMES = {"lycantoons": "Lycan Toons", "illusia": "Illusia"}


def _source_data(source_key):
    return g.CONFIG if source_key == "lycantoons" else illusia.load_source_config()


def _limits(source_key):
    c = g.CONFIG["limits"] if source_key == "lycantoons" else _source_data(source_key)["illusia"]
    return (f"Limites fixos desta tela: {c['daily_chapter_limit']} capítulos por dia e "
            f"{c['rolling_window_chapter_limit']} a cada {c['rolling_window_hours']} horas.")


def list_settings():
    return [{"id": source_key, "nome": NAMES[source_key], "limites": _limits(source_key), "campos": [
        {"secao": s, "chave": k, "rotulo": r, "minimo": mi, "recomendado": rec, "ajuda": a,
         "valor": _source_data(source_key)[s][k], "maximo": MAXIMUM}
        for s, k, r, mi, rec, a in fields]} for source_key, fields in FIELDS.items()]


def save_settings(source_key, new_values):
    """Valida tudo antes de gravar; aplica sem reiniciar o servidor."""
    if source_key not in FIELDS:
        raise ValueError("Fonte sem configurações editáveis.")
    new_entries = {}
    for _section, field_key, label_text, min_value, *_ in FIELDS[source_key]:
        try:
            v = float(new_values[field_key])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{label_text}: informe um número.")
        if not math.isfinite(v) or not min_value <= v <= MAXIMUM:
            raise ValueError(f"{label_text}: use um valor entre {min_value:g} e {MAXIMUM:g}.")
        new_entries[field_key] = v
    data = json.loads(json.dumps(_source_data(source_key)))
    for section_name, field_key, *_ in FIELDS[source_key]:
        data[section_name][field_key] = new_entries[field_key]
    target_path = g.CONFIG_PATH if source_key == "lycantoons" else illusia.SOURCES_CONFIG_PATH
    temp_file = target_path.with_suffix(".tmp")
    temp_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp_file, target_path)
    if source_key == "lycantoons":
        for section_name, field_key, *_ in FIELDS[source_key]:
            g.CONFIG[section_name][field_key] = new_entries[field_key]
        g.REQUEST_CONTROLLER.min_interval_seconds = new_entries["min_interval_seconds"]
    else:
        illusia.config()["min_interval_seconds"] = new_entries["min_interval_seconds"]
        illusia._STATE["ctrl"].min_interval_seconds = new_entries["min_interval_seconds"]
