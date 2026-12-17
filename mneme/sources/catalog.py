# -*- coding: utf-8 -*-
"""Normalização e agrupamento de resultados de catálogo entre fontes."""
from __future__ import annotations
import re
import unicodedata

def normalize_title(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()

def group_candidates(results):
    groups = {}
    for item in results:
        title = str(item.get("title") or "").strip()
        key = normalize_title(title)
        if not key:
            continue
        group = groups.setdefault(key, {"key": key, "title": title, "candidates": []})
        candidate = {k: item.get(k) for k in ("source_id", "source_name", "title", "url", "language", "content_type", "cover_url", "description", "external_id") if item.get(k) is not None}
        if not any(x.get("source_id") == candidate.get("source_id") and x.get("url") == candidate.get("url") for x in group["candidates"]):
            group["candidates"].append(candidate)
    return sorted(groups.values(), key=lambda x: normalize_title(x["title"]))
