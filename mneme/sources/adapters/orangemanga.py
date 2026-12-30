# -*- coding: utf-8 -*-
"""Adaptador OrangeManga (orangemanga.com): catálogo e capítulos em imagens.

Integração baseada nos endpoints observados no relatório técnico e na
requisição de pesquisa confirmada no navegador: /api/catalog/mangas?search=...
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode, urljoin, urlparse

from mneme.core import storage
from mneme.sources.registry import SourceAdapter

SITE = "https://orangemanga.com"
API = "https://api.orangemanga.com/api/catalog"
SOURCE_ID = "orangemanga"
HOSTS = {"orangemanga.com", "www.orangemanga.com"}


def matches_url(url: str) -> bool:
    parsed = urlparse(str(url or ""))
    return (parsed.scheme in {"http", "https"} and
            (parsed.hostname or "").lower() in HOSTS and
            parsed.path.startswith("/obra/"))


def _slug_from_url(url: str) -> str:
    parsed = urlparse(str(url or ""))
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[0] == "obra":
        if parts[1] == "reading" and len(parts) >= 3:
            return parts[2]
        return parts[1]
    raise ValueError("O link precisa apontar para uma obra do OrangeManga.")


def _request(core, url, label):
    ctrl = core.REQUEST_CONTROLLER
    ctrl.ensure_allowed()
    response = ctrl.execute_with_retry(
        label,
        lambda: core.requests.get(url, headers=core.HEADERS,
                                  timeout=core.CONFIG["timeouts"]["http_seconds"]),
        retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS,
    )
    if response.status_code in (403, 429, 503):
        ctrl.activate_block(label, response.status_code,
                            "O OrangeManga recusou a requisição; a operação foi interrompida.")
        raise RuntimeError(f"OrangeManga: HTTP {response.status_code}; acesso recusado.")
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, (dict, list)):
        raise RuntimeError("A API do OrangeManga retornou uma estrutura inesperada.")
    return data


def fetch_map(core, url, engine="native", fallback_playwright=True):
    slug = _slug_from_url(url)
    data = _request(core, f"{API}/mangas/{slug}", "orangemanga_mapa")
    manga = data.get("manga") if isinstance(data, dict) else None
    chapters = data.get("chapters") if isinstance(data, dict) else None
    if not isinstance(manga, dict) or not isinstance(chapters, list):
        raise RuntimeError("A API do OrangeManga não retornou manga e chapters válidos.")
    normalized = []
    for item in chapters:
        if not isinstance(item, dict) or item.get("number") is None:
            continue
        try:
            number = float(item["number"])
            number = int(number) if number.is_integer() else number
        except (TypeError, ValueError):
            continue
        normalized.append({
            "id": str(number), "numero": number,
            "titulo": item.get("title"), "pageCount": item.get("pageCount"),
            "publishedAt": item.get("publishedAt"),
        })
    normalized = list({item["numero"]: item for item in normalized}.values())
    normalized.sort(key=lambda item: item["numero"])
    if not normalized:
        raise RuntimeError("A obra não possui capítulos reconhecíveis na API.")
    return {
        "id": str(manga.get("id") or slug), "slug": str(manga.get("slug") or slug),
        "nome": str(manga.get("title") or slug),
        "url": f"{SITE}/obra/{manga.get('slug') or slug}",
        "capitulos": normalized,
        "metadados": {
            "title": manga.get("title"),
            "cover_url": urljoin("https://orangemanga-storage.rocketstudio.tech/", str(manga["coverUrl"])) if manga.get("coverUrl") else None,
            "description": manga.get("synopsis"), "origin": manga.get("origin"),
            "status": manga.get("status"), "genres": manga.get("genres") or [],
            "author": manga.get("author"), "artist": manga.get("artist"),
            "release_year": manga.get("releaseYear"),
        },
    }


def fetch_metadata(core, work, engine="native", fallback_playwright=True):
    result = fetch_map(core, str((work or {}).get("url") or ""), engine, fallback_playwright)
    return dict(result["metadados"])


def api_pages(core, chapter, root_dir, page=None):
    """Obtém páginas do capítulo e mantém o JSON no cache padrão do núcleo."""
    chapter_number = chapter.get("numero", chapter.get("id"))
    slug = str(chapter.get("slug") or "")
    # O provedor é ligado à obra pelo closure em create_adapter.
    if not slug:
        raise ValueError("Capítulo sem slug da obra para consultar as páginas.")
    cache_path = Path(root_dir) / "api_cache" / f"{chapter.get('id')}.json"
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = _request(core, f"{API}/mangas/{slug}/chapters/{chapter_number}",
                        "orangemanga_paginas")
        storage.write_json(cache_path, data)
    pages = data.get("chapter", {}).get("pages") if isinstance(data, dict) else None
    if not isinstance(pages, list) or not pages:
        raise RuntimeError(f"A API não retornou páginas para o capítulo {chapter_number}.")
    result = []
    for item in sorted(pages, key=lambda p: int(p.get("order", 0))):
        image_url = item.get("url") or item.get("key")
        if image_url:
            if image_url.startswith("/"):
                image_url = "https://orangemanga-storage.rocketstudio.tech" + image_url
            result.append(str(image_url))
    if not result:
        raise RuntimeError(f"Nenhuma URL de imagem válida no capítulo {chapter_number}.")
    return result


def search_catalog(core, query, engine="native", fallback_playwright=True):
    """Pesquisa diretamente no catálogo completo disponibilizado pela API."""
    query = str(query or "").strip()
    if not query:
        return []

    # pageSize=24 é o parâmetro observado na requisição real do site.
    params = urlencode({"search": query, "pageSize": 24})
    data = _request(core, f"{API}/mangas?{params}", "orangemanga_busca_catalogo")
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise RuntimeError("A API de pesquisa do OrangeManga não retornou uma lista 'items'.")

    results, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        slug = str(item.get("slug") or "").strip()
        if not title or not slug or slug in seen:
            continue
        seen.add(slug)
        cover = item.get("coverUrl")
        if cover:
            cover = urljoin("https://orangemanga-storage.rocketstudio.tech/", str(cover))
        results.append({
            "title": title,
            "url": f"{SITE}/obra/{slug}",
            "cover_url": cover,
            "description": item.get("synopsis"),
            "content_type": "comics",
            "external_id": item.get("id"),
            "language": "pt-BR",
            "genres": item.get("genres") or [],
            "status": item.get("status"),
            "latest_chapter_number": item.get("latestChapterNumber"),
        })
    return results[:30]


def create_adapter(context):
    core = context.get("core") if isinstance(context, dict) else context
    if core is None:
        raise ValueError("create_adapter precisa receber context['core'].")
    module = SimpleNamespace(validate_text=None, read_text_content=None, read_comments=None)

    # A obra em execução é definida antes do download; não há estado global compartilhado.
    def download(work, interval=None, engine="native", fallback_playwright=True):
        url = str((work or {}).get("url") or "")
        slug = _slug_from_url(url)
        def provider(chapter, root_dir, page=None):
            return api_pages(core, {**chapter, "slug": slug}, root_dir, page)
        return core.download_work(work, interval=interval, pages_provider=provider,
                                  engine=engine, fallback_playwright=fallback_playwright)

    return SourceAdapter(
        source_id=SOURCE_ID, display_name="OrangeManga", base_url=SITE, content_kind="images",
        supports_comments=False, _module=module, image_hosts=("orangemanga-storage.rocketstudio.tech",),
        _controller_getter=lambda: core.REQUEST_CONTROLLER,
        _budget_getter=lambda: core.DAILY_BUDGET,
        _url_detector=matches_url,
        _work_detector=lambda work: str((work or {}).get("fonte") or "").casefold() == SOURCE_ID,
        _map_getter=lambda url, engine="native", fallback_playwright=True:
            fetch_map(core, url, engine, fallback_playwright),
        _download=download,
        _verify=lambda work, detailed=True: core.verify_work(work, detailed=detailed),
        _reconcile=lambda work, apply=False: core.reconcile_work(work, apply=apply),
        _search_catalog=lambda query, **kw: search_catalog(core, query, **kw),
        _metadata_getter=lambda work, engine="native", fallback_playwright=True:
            fetch_metadata(core, work, engine, fallback_playwright),
    )
