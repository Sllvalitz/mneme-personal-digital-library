# -*- coding: utf-8 -*-
"""Tempos de cada fonte editáveis pela interface, com piso de segurança."""
import json
import math
import os

from mneme.core import engine as g
from . import runtime
from .adapters import illusia

MAXIMUM = 600.0

# (seção, chave, rótulo, mínimo, recomendado, explicação)
FIELDS = {
    "lycantoons": [
        ("requests", "min_interval_seconds", "Espera entre acessos ao site", 5.0, 10.0,
         "Teto da espera antes de cada pedido; o valor real é sorteado entre a metade e este número."),
        ("download", "page_interval_seconds", "Pausa após cada página", 1.0, 2.0,
         "Teto da pausa após cada imagem; o valor real é sorteado até este número."),
        ("download", "chapter_interval_seconds", "Pausa entre capítulos", 3.0, 5.0,
         "Teto do descanso entre capítulos; o valor real é sorteado até este número."),
    ],
    "illusia": [
        ("illusia", "min_interval_seconds", "Espera entre acessos ao site", 3.0, 5.0,
         "Teto da espera antes de cada pedido; o valor real é sorteado entre a metade e este número."),
    ],
}
NAMES = {"lycantoons": "Lycan Toons", "illusia": "Illusia"}

# Limites de quantidade: (chave, rótulo, recomendado, máximo, explicação)
LIMIT_SECTION = {"lycantoons": "limits", "illusia": "illusia"}
LIMIT_FIELDS = {
    "lycantoons": [
        ("daily_chapter_limit", "Capítulos por dia", 60, 1000, "Total de capítulos que podem ser baixados em um dia."),
        ("rolling_window_chapter_limit", "Capítulos a cada 6 horas", 30, 500, "Total permitido em qualquer intervalo de 6 horas."),
    ],
    "illusia": [
        ("daily_chapter_limit", "Capítulos por dia", 120, 1000, "Total de capítulos que podem ser baixados em um dia."),
        ("rolling_window_chapter_limit", "Capítulos a cada 6 horas", 40, 500, "Total permitido em qualquer intervalo de 6 horas."),
    ],
}


# Fontes instaladas como adaptador usam os mesmos campos, cada uma com os próprios valores.
PLUGIN_FIELDS = [(None,) + field[1:] for field in FIELDS["lycantoons"]]
PLUGIN_LIMITS = LIMIT_FIELDS["lycantoons"]


def _fields_for(source_key):
    if source_key in FIELDS:
        return FIELDS[source_key], LIMIT_FIELDS[source_key], None
    plugin = runtime.loaded_runtimes().get(source_key)
    if plugin is None:
        raise ValueError("Fonte desconhecida.")
    return PLUGIN_FIELDS, PLUGIN_LIMITS, plugin


def _source_data(source_key):
    return g.CONFIG if source_key == "lycantoons" else illusia.load_source_config()


def list_settings():
    result = []
    for source_key in [*FIELDS, *sorted(runtime.loaded_runtimes())]:
        fields, limit_fields, plugin = _fields_for(source_key)
        data = plugin.settings() if plugin else _source_data(source_key)
        limits = [{"tipo": "limite", "chave": k, "rotulo": r, "minimo": 1, "recomendado": rec, "maximo": mx,
                   "ajuda": a, "valor": data[k] if plugin else data[LIMIT_SECTION[source_key]][k]}
                  for k, r, rec, mx, a in limit_fields]
        times = [{"tipo": "tempo", "secao": s, "chave": k, "rotulo": r, "minimo": mi, "recomendado": rec,
                  "ajuda": a, "valor": data[k] if plugin else data[s][k], "maximo": MAXIMUM}
                 for s, k, r, mi, rec, a in fields]
        result.append({"id": source_key, "nome": plugin.name if plugin else NAMES[source_key],
                       "campos": limits + times})
    return result


def save_settings(source_key, new_values):
    """Valida tudo antes de gravar; aplica sem reiniciar o servidor."""
    fields, limit_fields, plugin = _fields_for(source_key)
    new_entries = {}
    for _section, field_key, label_text, min_value, *_ in fields:
        try:
            v = float(new_values[field_key])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{label_text}: informe um número.")
        if not math.isfinite(v) or not min_value <= v <= MAXIMUM:
            raise ValueError(f"{label_text}: use um valor entre {min_value:g} e {MAXIMUM:g}.")
        new_entries[field_key] = v
    new_limits = {}
    for limit_key, label_text, _rec, max_value, _help in limit_fields:
        if limit_key not in new_values:
            continue
        try:
            v = float(new_values[limit_key])
        except (TypeError, ValueError):
            raise ValueError(f"{label_text}: informe um número inteiro.")
        if not math.isfinite(v) or v != int(v) or not 1 <= v <= max_value:
            raise ValueError(f"{label_text}: use um número inteiro entre 1 e {max_value}.")
        new_limits[limit_key] = int(v)
    if plugin:
        plugin.update({**new_entries, **new_limits})
        return
    data = json.loads(json.dumps(_source_data(source_key)))
    data[LIMIT_SECTION[source_key]].update(new_limits)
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
    # Aplica os limites sem reiniciar.
    if new_limits:
        if source_key == "lycantoons":
            g.CONFIG["limits"].update(new_limits)
            budget = g.DAILY_BUDGET
        else:
            illusia.config().update(new_limits)
            budget = illusia.budget()
        budget.daily_limit = new_limits.get("daily_chapter_limit", budget.daily_limit)
        budget.rolling_limit = new_limits.get("rolling_window_chapter_limit", budget.rolling_limit)
