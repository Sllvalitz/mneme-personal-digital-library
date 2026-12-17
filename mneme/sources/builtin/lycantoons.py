# -*- coding: utf-8 -*-
"""Adaptador do LycanToons (lycantoons.com): quadrinhos em imagens.

Tudo o que é específico do site fica neste módulo: endereços, formato da página
da obra, API de páginas dos capítulos, busca no catálogo e reconhecimento de
obras locais. A infraestrutura compartilhada (limites de requisição, orçamento
diário, catálogo, download e verificação de integridade) vem do núcleo, que é
recebido em `create_adapter(core)`.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from mneme.sources.registry import SourceAdapter
from mneme.sources.web_fetch import (
    _SearchHTMLParser, _browser_html, _clean_catalog_title, _fetch_metadata_with_engine,
    _fetch_search, _is_access_denial,
)

SITE = "https://lycantoons.com"
API = SITE + "/api/chapters/{id}/view-pages"
SOURCE_ID = "lycantoons"
HOSTS = {"lycantoons.com", "www.lycantoons.com"}


def extract_series(html):
    parts_list = re.findall(r'self\.__next_f\.push\(\[1,\s*"((?:[^"\\]|\\.)*)"\]\)', html)
    text = ""
    for part in parts_list:
        try: text += json.loads('"' + part + '"')
        except ValueError: pass
    m = re.search(r'"seriesData":', text)
    if not m: raise RuntimeError("Não encontrei os dados da obra no HTML. O formato da página pode ter mudado.")
    obj, _ = json.JSONDecoder().raw_decode(text, m.end())
    if not isinstance(obj, dict) or not obj.get("id") or not isinstance(obj.get("capitulos"), list):
        raise RuntimeError("Os dados da obra vieram em formato inesperado.")
    caps = sorted(obj["capitulos"], key=lambda c: float(c["numero"]))
    if not caps: raise RuntimeError("A obra não possui capítulos listados.")
    return obj, caps


def normalize_link(link):
    link = link.strip()
    p = urlparse(link)
    if p.scheme not in ("http", "https") or p.netloc.lower() not in ("lycantoons.com", "www.lycantoons.com"):
        raise ValueError("Cole um link válido de uma obra em lycantoons.com.")
    parts_list = [x for x in p.path.split("/") if x]
    if len(parts_list) < 2 or parts_list[0] != "series":
        raise ValueError("O link precisa apontar para /series/SLUG (ou /series/SLUG/1).")
    slug = parts_list[1]
    return f"{SITE}/series/{slug}/1", slug


def api_pages(core, c, root_dir, page=None):
    cache = root_dir / "api_cache" / f"{c['id']}.json"
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8-sig"))
    elif page is not None:
        r = core.REQUEST_CONTROLLER.execute_with_retry("api_capitulo", lambda: page.goto(API.format(id=c["id"]), wait_until="domcontentloaded", timeout=core.CONFIG["timeouts"]["browser_navigation_ms"]), retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS)
        if r is None or r.status != 200:
            status = r.status if r else "sem resposta"
            raise RuntimeError(f"API não disponível (HTTP {status}).")
        ct = (r.headers.get("content-type") or "").lower()
        if "json" not in ct: raise RuntimeError(f"A API não retornou JSON (Content-Type: {ct}).")
        data = r.json()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        response = core.REQUEST_CONTROLLER.execute_with_retry("api_capitulo_http", lambda: core.requests.get(API.format(id=c["id"]), headers=core.HEADERS, timeout=core.CONFIG["timeouts"]["http_seconds"]), retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS)
        if response.status_code in (403,429,503):
            core.REQUEST_CONTROLLER.activate_block("api_capitulo_http", response.status_code, "A fonte recusou o acesso à API do capítulo.")
            raise RuntimeError(f"HTTP {response.status_code}: acesso recusado.")
        response.raise_for_status()
        if "json" not in (response.headers.get("content-type") or "").lower():
            raise RuntimeError("A API não retornou JSON.")
        data=response.json()
        cache.parent.mkdir(parents=True,exist_ok=True)
        cache.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list) or not data["pages"]:
        raise RuntimeError("Resposta da API inválida ou sem páginas.")
    return data["pages"]


def discover_local_works(works_root):
    """Reconhece mapas já existentes na raiz sem mover nem alterar seus arquivos."""
    found_works = []
    known_works = {
        "necromante_catastrofico": {
            "slug": "necromante-catastrofico",
            "nome": "Necromante Catastrófico",
            # ID da série já identificado na configuração do downloader anterior.
            "id": "24",
        }
    }
    works_root.mkdir(parents=True, exist_ok=True)
    for folder_path in sorted(works_root.iterdir(), key=lambda x: x.name.casefold()):
        if not folder_path.is_dir() or folder_path.name.startswith("."):
            continue
        chapter_map = folder_path / "capitulos.json"
        ids = folder_path / "ids.json"
        if not chapter_map.is_file() or not ids.is_file():
            continue
        try:
            caps = json.loads(chapter_map.read_text(encoding="utf-8-sig"))
            id_map = json.loads(ids.read_text(encoding="utf-8-sig"))
            if not isinstance(caps, list) or not caps or not isinstance(id_map, dict):
                continue
            if not all(isinstance(c, dict) and "id" in c and "numero" in c for c in caps):
                continue
        except (OSError, json.JSONDecodeError, TypeError):
            continue

        data = known_works.get(folder_path.name.casefold(), {})
        slug = data.get("slug") or folder_path.name.casefold().replace("_", "-").replace(" ", "-")
        name_value = data.get("nome") or re.sub(r"[_-]+", " ", folder_path.name).strip().title()
        series_id = data.get("id") or f"local:{slug}"
        found_works.append({
            "id": str(series_id), "slug": slug, "nome": name_value,
            "url": f"{SITE}/series/{slug}", "fonte": "lycantoons", "pasta": folder_path.name,
            "diretorio": str(folder_path.resolve()),
            "adicionada_em": datetime.now(timezone.utc).isoformat(),
            "origem_importacao": "mapa local existente",
        })
    return found_works


def _fetch_lycantoons_rendered(module, query):
    """Fallback para o catálogo renderizado por JavaScript no navegador."""
    from urllib.parse import urlencode
    playwright_factory = getattr(module, "sync_playwright", None)
    if playwright_factory is None:
        raise RuntimeError("O catálogo do LycanToons não veio no HTML inicial e o Playwright não está disponível para renderizar a pesquisa.")
    url = module.SITE.rstrip("/") + "/series?" + urlencode({"search": query})
    manager = playwright_factory()
    browser = None
    try:
        pw = manager.start()
        browser = pw.chromium.launch(channel="msedge", headless=False)
        page = browser.new_page(user_agent=getattr(module, "UA", None))
        page.goto(url, wait_until="domcontentloaded", timeout=25000)
        try:
            page.locator('a[href*="/series/"]').first.wait_for(state="attached", timeout=10000)
        except Exception:
            # Ainda lê o DOM: páginas sem resultados também podem ter carregado.
            pass
        html = page.content()
        parser = _SearchHTMLParser(); parser.feed(html); parser.close()
        return parser.links
    finally:
        if browser is not None:
            browser.close()
        try:
            manager.stop()
        except Exception:
            pass


def _search_lycantoons(module, query, engine="native", fallback_playwright=True):
    """Pesquisa e lê metadados usando o mecanismo selecionado por fonte."""
    from urllib.parse import urljoin, urlparse
    base = module.SITE.rstrip("/") + "/series"
    if engine == "playwright":
        html = _browser_html(module, base, {"search": query})
        parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
    else:
        try:
            links=_fetch_search(module, base, {"search":query})
        except Exception as exc:
            if not fallback_playwright or _is_access_denial(exc): raise
            html=_browser_html(module,base,{"search":query})
            parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
        if not any("/series/" in str(x.get("url") or "") for x in links) and fallback_playwright:
            html=_browser_html(module,base,{"search":query})
            parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
    out=[]; seen=set()
    for item in links:
        url=urljoin(module.SITE.rstrip("/")+"/",item.get("url") or "")
        parsed=urlparse(url); parts=[x for x in parsed.path.split("/") if x]
        if parsed.hostname not in {"lycantoons.com","www.lycantoons.com"} or len(parts)<2 or parts[0]!="series": continue
        canonical=f"{module.SITE.rstrip('/')}/series/{parts[1]}"
        if canonical in seen: continue
        seen.add(canonical); title=""; cover=""; description=""
        try:
            detail=_fetch_metadata_with_engine(module,canonical,engine,fallback_playwright)
            title=detail.get("title") or ""; cover=detail.get("cover_url") or ""; description=detail.get("description") or ""
        except Exception as exc:
            if _is_access_denial(exc): raise
            fallback=item.get("alt") or item.get("title") or ""
            fallback=_clean_catalog_title(fallback)
            if fallback and not re.search(r"(?i)(?:cap\.?\s*\d|★|há\s+\d|sem\s+cap)",fallback): title=fallback
            cover=item.get("image") or ""
        if not title: continue
        out.append({"title":title,"url":canonical,"cover_url":urljoin(canonical+"/",cover) if cover else None,"description":description or None,"content_type":"comics"})
    return out[:30]


class _SiteModule:
    """Visão do núcleo acrescida das constantes do site.

    Os helpers de busca e de navegador esperam um objeto com `SITE`, `requests`,
    `HEADERS`, `REQUEST_CONTROLLER` etc.; o que não é do site vem do núcleo.
    """
    def __init__(self, core, **extra):
        self._core = core
        self.__dict__.update(extra)

    def __getattr__(self, name):
        return getattr(self._core, name)


def matches_url(url):
    host = (urlparse(str(url)).hostname or "").lower()
    return host in HOSTS


def fetch_map(site, url, engine="native", fallback_playwright=True):
    normalized, slug = normalize_link(str(url))
    ctrl = site.REQUEST_CONTROLLER

    def parse(html):
        obj, chapters = extract_series(html)
        return {"id": str(obj["id"]), "slug": slug,
                "nome": str(obj.get("nome") or obj.get("titulo") or slug),
                "url": f"{SITE}/series/{slug}", "capitulos": chapters}

    if engine == "playwright":
        return parse(_browser_html(site, normalized))
    ctrl.ensure_allowed()
    try:
        response = ctrl.execute_with_retry(
            "mapa_da_obra",
            lambda: site.requests.get(normalized, headers=site.HEADERS,
                                      timeout=site.CONFIG["timeouts"]["http_seconds"]),
            retryable_exceptions=site.RETRYABLE_NETWORK_ERRORS)
        if response.status_code in (403, 429, 503):
            ctrl.activate_block("mapa_da_obra", response.status_code, "A fonte recusou a leitura do mapa.")
            raise RuntimeError(f"HTTP {response.status_code}: acesso recusado.")
        response.raise_for_status()
        return parse(response.text)
    except Exception as exc:
        if not fallback_playwright or _is_access_denial(exc):
            raise
        try:
            return parse(_browser_html(site, normalized))
        except Exception as browser_error:
            browser_error.native_error = f"{type(exc).__name__}: {exc}"
            raise


def fetch_metadata(site, work, engine="native", fallback_playwright=True):
    return _fetch_metadata_with_engine(site, str((work or {}).get("url") or ""), engine, fallback_playwright)


def create_adapter(core):
    """Cria o adaptador do LycanToons sobre o núcleo `core` (mneme.core.engine)."""
    site = _SiteModule(core, SITE=SITE)
    core.register_local_importer(discover_local_works)

    def pages_provider(chapter, root, page=None):
        return api_pages(site, chapter, root, page)

    return SourceAdapter(
        source_id=SOURCE_ID, display_name="LycanToons", content_kind="images",
        supports_comments=False, _module=site,
        _controller_getter=lambda: core.REQUEST_CONTROLLER,
        _budget_getter=lambda: core.DAILY_BUDGET,
        _url_detector=matches_url,
        _work_detector=lambda work: str((work or {}).get("fonte") or SOURCE_ID).casefold() == SOURCE_ID,
        _map_getter=lambda url, engine="native", fallback_playwright=True: fetch_map(
            site, url, engine=engine, fallback_playwright=fallback_playwright),
        _download=lambda work, interval, **kw: core.download_work(
            work, interval=interval, pages_provider=pages_provider, **kw),
        _verify=lambda work, detailed=True: core.verify_work(work, detailed=detailed),
        _reconcile=lambda work, apply=False: core.reconcile_work(work, apply=apply),
        _search_catalog=lambda query, **kw: _search_lycantoons(site, query, **kw),
        _metadata_getter=lambda work, engine="native", fallback_playwright=True: fetch_metadata(
            site, work, engine=engine, fallback_playwright=fallback_playwright))
