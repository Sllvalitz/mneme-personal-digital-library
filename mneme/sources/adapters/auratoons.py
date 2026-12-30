# -*- coding: utf-8 -*-
"""Adaptador Aura Toons (auratoons.com): obras em imagens.

Endereços observados no site: /manga/<slug>, /manga/<slug>/capitulo/<id>,
/obras?pagina=N e /api/nxtoons/chapter-pages?chapterId=..&mangaSlug=..
O limite de leitura, o VIP e as recusas do site são respeitados.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

from mneme.sources.registry import SourceAdapter
from mneme.sources.web_fetch import _block_marker, _browser_html, _is_access_denial

SITE = "https://auratoons.com"
SOURCE_ID = "auratoons"
HOSTS = {"auratoons.com", "www.auratoons.com"}
INDEX_TTL_SECONDS = 24 * 3600
INDEX_PAGES_PER_SEARCH = 3
_WORK_PATH = re.compile(r"^/manga/([^/]+)(?:/capitulo/\d+)?/?$")


def _slug_from_url(url: str) -> str:
    parsed = urlparse(str(url or ""))
    match = _WORK_PATH.match(parsed.path)
    if parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in HOSTS and match:
        return match.group(1)
    raise ValueError("O link precisa apontar para uma obra do Aura Toons (/manga/nome-da-obra).")


def matches_url(url: str) -> bool:
    try:
        _slug_from_url(url)
        return True
    except ValueError:
        return False


def direct_cover(url):
    """Endereço da imagem original, como no LycanToons, que aponta direto para o CDN.

    O site entrega a capa como /api/cover?url=<imagem original>.
    """
    if not url:
        return None
    full = urljoin(SITE, str(url))
    parsed = urlparse(full)
    if (parsed.hostname or "").lower() in HOSTS and parsed.path == "/api/cover":
        original = (parse_qs(parsed.query).get("url") or [""])[0]
        if original.startswith("https://"):
            return original
    return full


def _fix_saved_covers(root):
    """Troca, nas obras já cadastradas, o endereço antigo da capa pelo direto."""
    path = Path(root) / "mneme_metadados.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        changed = False
        for meta in data.values():
            url = str(meta.get("cover_url") or "") if isinstance(meta, dict) else ""
            if url.startswith((f"{SITE}/api/cover", "https://www.auratoons.com/api/cover")):
                fixed = direct_cover(url)
                if fixed != url:
                    meta["cover_url"], changed = fixed, True
        if changed:
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temp.replace(path)
    except (OSError, ValueError, AttributeError):
        pass


class _Page(HTMLParser):
    """Separa metatags, links (com texto) e texto visível."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.meta, self.links, self.text = {}, [], []
        self._link, self._skip = None, 0
        self.feed(html or "")
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "meta":
            key = attrs.get("property") or attrs.get("name")
            if key and attrs.get("content"):
                self.meta[key.casefold()] = attrs["content"].strip()
        elif tag == "a":
            self._link = [attrs.get("href") or "", []]
            self.links.append(self._link)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a":
            self._link = None

    def handle_data(self, data):
        value = data.strip()
        if self._skip or not value:
            return
        self.text.append(value)
        if self._link:
            self._link[1].append(value)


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
        ctrl.activate_block(label, response.status_code, "O Aura Toons recusou a requisição.")
        raise RuntimeError(f"Aura Toons: HTTP {response.status_code}; acesso recusado.")
    response.raise_for_status()
    return response


def _browser(core, url, label):
    ctrl = core.REQUEST_CONTROLLER
    ctrl.ensure_allowed()
    return ctrl.execute_with_retry(label, lambda: _browser_html(core, url),
                                   retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS)


def _get_html(core, url, label, engine="native", fallback_playwright=True):
    if engine == "playwright":
        return _browser(core, url, label)
    try:
        response = _request(core, url, label)
        response.encoding = "utf-8"
        html = response.text
        if _block_marker(html):
            raise RuntimeError("Aura Toons apresentou um desafio de acesso (captcha/bloqueio).")
        return html
    except Exception as exc:
        if not fallback_playwright or _is_access_denial(exc):
            raise
        return _browser(core, url, label)


def _flight_arrays(html: str):
    """Listas de objetos embutidas nos scripts do Next.js (self.__next_f)."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,\s*("(?:\\.|[^"\\])*")\]\)', html or "")
    data = "".join(json.loads(chunk) for chunk in chunks)
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\[\{", data):
        try:
            value, _ = decoder.raw_decode(data, match.start())
        except ValueError:
            continue
        if all(isinstance(item, dict) for item in value):
            yield value


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 <= number < 100000:
        return None
    return int(number) if number.is_integer() else number


def _chapters(html: str, page: _Page, slug: str):
    link_re = re.compile(rf"/manga/{re.escape(slug)}/capitulo/(\d+)/?$")
    anchors = {}
    for href, texts in page.links:
        match = link_re.search(urlparse(href).path)
        label = re.search(r"Cap(?:[ií]tulo|\.)\s*(\d+(?:\.\d+)?)", " ".join(texts), re.I)
        if match and label:
            anchors[match.group(1)] = _number(label.group(1))
    found = {number: {"id": cid, "numero": number, "titulo": None, "pageCount": None}
             for cid, number in anchors.items()}

    # A lista completa vem nos scripts. Os nomes dos campos são descobertos
    # conferindo os pares (id, número) com os links visíveis da página.
    best = {}
    for items in _flight_arrays(html):
        keys = set().union(*(item.keys() for item in items)) if items else set()
        for id_key in keys:
            known = [item for item in items if str(item.get(id_key)) in anchors]
            if len(known) < min(2, len(anchors)) or not known:
                continue
            for num_key in keys - {id_key}:
                if all(_number(item.get(num_key)) == anchors[str(item[id_key])] for item in known):
                    candidate = {}
                    for item in items:
                        number, cid = _number(item.get(num_key)), str(item.get(id_key))
                        if number is not None and cid.isdigit():
                            title = item.get("title")
                            candidate[number] = {"id": cid, "numero": number, "pageCount": None,
                                                 "titulo": title if isinstance(title, str) else None}
                    if len(candidate) > len(best):
                        best = candidate
    found.update(best)

    declared = re.search(r"Cap[ií]tulos\s*\(\s*(\d+)\s*\)", "\n".join(page.text))
    if not found:
        raise RuntimeError("Aura Toons: nenhum capítulo reconhecido na página da obra.")
    if declared and len(found) < int(declared.group(1)):
        raise RuntimeError(
            f"Aura Toons: a página informa {declared.group(1)} capítulos, mas só {len(found)} foram "
            "lidos. O mapa não foi salvo para não ficar incompleto; envie o HTML da página da obra.")
    return [found[n] for n in sorted(found)]


def _after(lines, label):
    """Valor logo abaixo de um rótulo da ficha técnica."""
    for index, line in enumerate(lines[:-1]):
        if line == label:
            return lines[index + 1]
    return None


def _metadata(page: _Page, slug: str):
    lines = page.text
    title = re.sub(r"\s*\|\s*Aura Toons\s*$", "", page.meta.get("og:title", "")).strip() or slug
    description = page.meta.get("og:description") or page.meta.get("description") or ""
    if "Sinopse" in lines[:-1]:
        full = lines[lines.index("Sinopse") + 1]
        if len(full) >= len(description):
            description = full
    status = next((m.group(0) for line in lines
                   if (m := re.search(r"Em andamento$|Concluído$|Hiato$|Pausado$|Cancelado$", line))), None)
    genres = _after(lines, "Gênero")
    year = _after(lines, "Ano")
    cover = page.meta.get("og:image")
    return {
        "title": title, "cover_url": direct_cover(cover),
        "description": description, "author": _after(lines, "Autor"), "artist": _after(lines, "Arte"),
        "status": status, "genres": [g.strip() for g in genres.split(",")] if genres else [],
        "release_year": int(year) if year and year.isdigit() else None,
    }


def fetch_map(core, url, engine="native", fallback_playwright=True):
    slug = _slug_from_url(url)
    canonical = f"{SITE}/manga/{slug}"
    html = _get_html(core, canonical, "auratoons_mapa", engine, fallback_playwright)
    page = _Page(html)
    chapters = _chapters(html, page, slug)
    metadata = _metadata(page, slug)
    return {"id": slug, "slug": slug, "nome": metadata["title"], "url": canonical,
            "capitulos": chapters, "metadados": metadata}


def _refusal(data):
    """Motivo pelo qual o site não liberou o capítulo, ou None."""
    if data.get("ok") and data.get("allowed") is not False and data.get("urls"):
        return None
    return str(data.get("licenseBlockReason") or data.get("error") or
               f"limite de leitura, VIP ou login (acesso: {data.get('access') or 'não informado'})")


def api_pages(core, slug, chapter, root_dir, page=None):
    query = urlencode({"chapterId": chapter["id"], "mangaSlug": slug})
    url = f"{SITE}/api/nxtoons/chapter-pages?{query}"
    # As URLs de página podem expirar: sempre consulta de novo.
    if page is None:
        response = _request(core, url, "auratoons_paginas")
        data = response.json()
    else:
        ctrl = core.REQUEST_CONTROLLER
        ctrl.ensure_allowed()
        response = ctrl.execute_with_retry("auratoons_paginas", lambda: page.goto(url),
                                           retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS)
        status = response.status if response else None
        if status in (403, 429, 503):
            ctrl.activate_block("auratoons_paginas", status, "O Aura Toons recusou a requisição.")
        if status != 200:
            raise RuntimeError(f"Aura Toons: HTTP {status} ao listar as páginas.")
        data = response.json()
    if not isinstance(data, dict):
        raise RuntimeError("Aura Toons: resposta inesperada ao listar as páginas.")
    reason = _refusal(data)
    if reason:
        raise core.SiteBlockedError(f"Aura Toons não liberou o capítulo: {reason}")
    urls = [urljoin(SITE, str(item)) for item in data["urls"]]
    cache = Path(root_dir) / "api_cache" / f"{chapter['id']}.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"pages": urls}, ensure_ascii=False), encoding="utf-8")
    return urls, data


def download(core, work, interval=None, engine="native", fallback_playwright=True):
    slug = _slug_from_url(str((work or {}).get("url") or ""))
    state = {"refused": None, "left": None}

    def provider(chapter, root_dir, page=None):
        # Depois de uma recusa, o fallback do núcleo não consulta o site de novo.
        if state["refused"]:
            raise core.SiteBlockedError(state["refused"])
        if state["left"] is not None and state["left"] <= 0:
            state["refused"] = "Aura Toons: o limite de leitura informado pelo site acabou."
            raise core.SiteBlockedError(state["refused"])
        try:
            urls, data = api_pages(core, slug, chapter, root_dir, page)
        except core.SiteBlockedError as exc:
            state["refused"] = str(exc)
            raise
        remaining = data.get("remaining")
        if not data.get("isVip") and isinstance(remaining, int) and remaining >= 0:
            state["left"] = remaining if state["left"] is None else min(state["left"] - 1, remaining)
        return urls

    return core.download_work(work, interval=interval, pages_provider=provider,
                              engine=engine, fallback_playwright=fallback_playwright)


def _fold(text):
    normal = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in normal if not unicodedata.combining(c)).casefold()


def search_catalog(core, query, engine="native", fallback_playwright=True):
    """Pesquisa nos títulos de /obras, guardando o índice por 24 h.

    Cada pesquisa lê no máximo INDEX_PAGES_PER_SEARCH páginas novas (das mais
    lidas para as menos), então o índice vai se completando com o uso.
    """
    words = _fold(query).split()
    if not words:
        return []
    cache = Path(core.ROOT) / "indice_auratoons.json"
    try:
        index = json.loads(cache.read_text(encoding="utf-8"))
        if time.time() - index["created"] > INDEX_TTL_SECONDS:
            raise ValueError("índice antigo")
    except (OSError, ValueError, KeyError, TypeError):
        index = {"created": time.time(), "total": None, "pages": {}}

    def matches():
        found = {}
        for works in index["pages"].values():
            for slug, title in works:
                if all(word in _fold(title) for word in words):
                    found[slug] = {
                        "title": title, "url": f"{SITE}/manga/{slug}", "cover_url": None,
                        "description": None, "content_type": "comics", "language": "pt-BR",
                        "external_id": slug}
        return list(found.values())[:30]

    fetched = 0
    for number in range(1, 101):
        if str(number) in index["pages"]:
            continue
        if fetched >= INDEX_PAGES_PER_SEARCH or (index["total"] and number > index["total"]):
            break
        url = f"{SITE}/obras" + (f"?pagina={number}" if number > 1 else "")
        page = _Page(_get_html(core, url, "auratoons_busca", engine, fallback_playwright))
        works = []
        for href, texts in page.links:
            match = re.match(r"^/manga/([^/]+)/?$", urlparse(href).path)
            title = re.sub(r"^\d+\.\s*", "", " ".join(texts)).strip()
            if match and title:
                works.append([match.group(1), title])
        if not works:
            raise RuntimeError("Aura Toons: a lista de obras não pôde ser lida.")
        total = re.search(r"Página\s*\d+\s*de\s*(\d+)", " ".join(page.text))
        index["total"] = int(total.group(1)) if total else index["total"]
        index["pages"][str(number)] = works
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        fetched += 1
        if matches():
            break
    results = matches()
    _add_covers(core, results, index, cache, engine, fallback_playwright)
    return results


def _add_covers(core, results, index, cache, engine, fallback_playwright):
    """A lista de obras não traz capas: lê a página de até 3 resultados novos por pesquisa."""
    covers, fetched = index.setdefault("covers", {}), 0
    for item in results:
        slug = item["external_id"]
        if slug not in covers and fetched < INDEX_PAGES_PER_SEARCH:
            fetched += 1
            try:
                page = _Page(_get_html(core, item["url"], "auratoons_capa", engine, fallback_playwright))
            except Exception as exc:
                if _is_access_denial(exc):
                    break
                continue
            image = page.meta.get("og:image")
            if image:
                covers[slug] = urljoin(SITE, image)
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        item["cover_url"] = direct_cover(covers.get(slug))


def create_adapter(context):
    core = context.get("core") if isinstance(context, dict) else context
    if core is None:
        raise ValueError("create_adapter precisa receber context['core'].")
    if getattr(core, "ROOT", None):
        _fix_saved_covers(core.ROOT)
    return SourceAdapter(
        source_id=SOURCE_ID, display_name="Aura Toons", base_url=SITE, language="pt-BR",
        content_kind="images", supports_comments=False,
        _module=SimpleNamespace(validate_text=None, read_text_content=None, read_comments=None),
        image_hosts=("auratoons.com", "www.auratoons.com", "img.nx-toons.xyz"),
        _controller_getter=lambda: core.REQUEST_CONTROLLER,
        _budget_getter=lambda: core.DAILY_BUDGET,
        _url_detector=matches_url,
        _work_detector=lambda work: str((work or {}).get("fonte") or "").casefold() == SOURCE_ID,
        _map_getter=lambda url, engine="native", fallback_playwright=True:
            fetch_map(core, url, engine, fallback_playwright),
        _download=lambda work, interval=None, engine="native", fallback_playwright=True:
            download(core, work, interval, engine, fallback_playwright),
        _verify=lambda work, detailed=True: core.verify_work(work, detailed=detailed),
        _reconcile=lambda work, apply=False: core.reconcile_work(work, apply=apply),
        _search_catalog=lambda query, **kw: search_catalog(core, query, **kw),
        _metadata_getter=lambda work, engine="native", fallback_playwright=True:
            fetch_map(core, str((work or {}).get("url") or ""), engine, fallback_playwright)["metadados"],
    )
