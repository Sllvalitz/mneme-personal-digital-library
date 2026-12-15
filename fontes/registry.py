# -*- coding: utf-8 -*-
"""Registro e contrato comum dos adaptadores de fontes.

Os conectores legados continuam responsáveis por HTTP, parsing, limites,
bloqueios e integridade. O registry apenas padroniza o despacho da aplicação.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from urllib.parse import urlparse


@dataclass
class SourceAdapter:
    source_id: str
    display_name: str
    content_kind: str
    supports_comments: bool
    _module: object
    _controller_getter: object
    _budget_getter: object
    _url_detector: object
    _work_detector: object
    _map_getter: object
    _download: object
    _verify: object
    _reconcile: object
    text_filename: str | None = None
    comments_filename: str | None = None
    _search_catalog: object = None
    _metadata_getter: object = None

    def combina_obra(self, work: dict) -> bool:
        if self._work_detector:
            return bool(self._work_detector(work))
        return str((work or {}).get("fonte") or "lycantoons").casefold() == self.source_id

    def combina_url(self, url: str) -> bool:
        return bool(self._url_detector(url))

    def controlador(self): return self._controller_getter()
    def orcamento(self): return self._budget_getter()
    def obter_mapa(self, url: str, engine="native", fallback_playwright=True):
        try:
            return self._map_getter(url, engine=engine, fallback_playwright=fallback_playwright)
        except TypeError as exc:
            if "unexpected keyword" in str(exc):
                raise RuntimeError(f"O adaptador {self.source_id} não implementa mecanismo/fallback para leitura do mapa.") from exc
            raise
    @property
    def supports_catalog_search(self):
        return callable(self._search_catalog)

    def pesquisar_catalogo(self, query: str, engine="native", fallback_playwright=True):
        if not self._search_catalog:
            raise NotImplementedError(f"A fonte {self.source_id} não implementa pesquisa de catálogo.")
        try:
            results = self._search_catalog(query, engine=engine, fallback_playwright=fallback_playwright)
        except TypeError as exc:
            if "unexpected keyword" in str(exc):
                raise RuntimeError(f"O adaptador {self.source_id} ainda não implementa a política de mecanismo/fallback por operação.") from exc
            raise
        if not isinstance(results, (list, tuple)):
            raise TypeError(f"A pesquisa de {self.source_id} precisa retornar uma lista.")
        clean = []
        for item in results[:30]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("nome") or "").strip()[:300]
            url = str(item.get("url") or "").strip()
            if not title or not url or not self.combina_url(url):
                continue
            clean.append({**item, "title": title, "url": url, "source_id": self.source_id,
                          "source_name": self.display_name})
        return clean
    def obter_metadados(self, work: dict, engine="native", fallback_playwright=True):
        if not self._metadata_getter:
            raise NotImplementedError(f"A fonte {self.source_id} não implementa metadados.")
        try:
            return self._metadata_getter(work, engine=engine, fallback_playwright=fallback_playwright)
        except TypeError as exc:
            if "unexpected keyword" in str(exc):
                raise RuntimeError(f"O adaptador {self.source_id} não implementa mecanismo/fallback para metadados.") from exc
            raise
    def baixar(self, work: dict, intervalo=None, engine="native", fallback_playwright=True):
        try:
            return self._download(work, intervalo, engine=engine, fallback_playwright=fallback_playwright)
        except TypeError as exc:
            if "unexpected keyword" in str(exc):
                raise RuntimeError(f"O adaptador {self.source_id} não implementa mecanismo/fallback para downloads.") from exc
            raise
    def verificar_obra(self, work: dict, detalhado=True): return self._verify(work, detalhado=detalhado)
    def reconciliar_obra(self, work: dict, aplicar=False): return self._reconcile(work, aplicar=aplicar)

    def validar_texto(self, folder):
        if self.content_kind != "text": raise TypeError("Esta fonte não fornece capítulos textuais.")
        return self._module.validar_texto(folder)

    def ler_texto(self, folder):
        if self.content_kind != "text": raise TypeError("Esta fonte não fornece capítulos textuais.")
        return self._module.ler_texto(folder)

    def ler_comentarios(self, folder):
        if not self.supports_comments: return None
        return self._module.ler_comentarios(folder)


class SourceRegistry:
    def __init__(self): self._by_id = {}; self._adapters = []

    def register(self, adapter: SourceAdapter):
        key = adapter.source_id.casefold()
        if not key or key in self._by_id:
            raise ValueError(f"Identificador de fonte vazio ou duplicado: {key!r}")
        self._by_id[key] = adapter
        self._adapters.append(adapter)
        return adapter

    def by_id(self, source_id: str) -> SourceAdapter:
        key = str(source_id or "lycantoons").casefold()
        try: return self._by_id[key]
        except KeyError as exc: raise LookupError(f"Fonte não registrada: {source_id}") from exc

    def for_work(self, work: dict) -> SourceAdapter:
        source_id = str((work or {}).get("fonte") or "").casefold()
        if source_id:
            return self.by_id(source_id)
        # Compatibilidade com registros antigos que ainda não tinham `fonte`:
        # tenta inferir pelo domínio antes de aplicar o fallback legado.
        work_url = str((work or {}).get("url") or "")
        if work_url:
            try:
                return self.for_url(work_url)
            except (ValueError, LookupError):
                pass
        return self.by_id("lycantoons")

    def for_url(self, url: str) -> SourceAdapter:
        parsed = urlparse(str(url or ""))
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Informe uma URL HTTP/HTTPS válida da página inicial de uma obra.")
        matches = [a for a in self._adapters if a.combina_url(url)]
        if len(matches) != 1:
            raise LookupError("Nenhum adaptador compatível foi registrado para este domínio.")
        return matches[0]

    def all(self): return tuple(self._adapters)

    def load_plugins(self, directory, context=None):
        """Carrega adaptadores Python locais que exportem create_adapter(context).

        Plugins são código executável com as permissões do usuário. Só coloque
        aqui arquivos de adaptadores que você revisou e confia.
        """
        directory = Path(directory)
        loaded, errors = [], []
        if not directory.exists():
            return {"loaded": loaded, "errors": errors}
        for path in sorted(directory.glob("*.py"), key=lambda p: p.name.casefold()):
            if path.name.startswith("_"):
                continue
            module_name = f"mneme_source_plugin_{path.stem}"
            try:
                spec = spec_from_file_location(module_name, path)
                if not spec or not spec.loader:
                    raise ImportError("Não foi possível preparar o módulo.")
                module = module_from_spec(spec)
                spec.loader.exec_module(module)
                factory = getattr(module, "create_adapter", None)
                if not callable(factory):
                    raise TypeError("O plugin precisa exportar create_adapter(context).")
                adapter = factory(context or {})
                if not isinstance(adapter, SourceAdapter):
                    raise TypeError("create_adapter(context) deve retornar SourceAdapter.")
                self.register(adapter)
                loaded.append(adapter.source_id)
            except Exception as exc:
                errors.append({"file": path.name, "error": f"{type(exc).__name__}: {exc}"})
        return {"loaded": loaded, "errors": errors}


class _SearchHTMLParser(__import__("html.parser", fromlist=["HTMLParser"]).HTMLParser):
    """Extrai links de catálogo sem confundir texto de cards com o nome da obra."""
    def __init__(self):
        super().__init__(convert_charrefs=True); self.links=[]; self._active=[]
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag == "a" and attrs.get("href"):
            item={"url":attrs["href"],"text":"","image":"","alt":"",
                  "title":attrs.get("title") or ""}
            self.links.append(item); self._active.append(item)
        elif tag in {"img", "source"} and self._active:
            item=self._active[-1]
            candidates=[]
            for key in ("data-src", "data-lazy-src", "data-original", "data-original-src", "data-image", "data-lazy", "src"):
                value=attrs.get(key)
                if value and not value.startswith("data:image/"):
                    candidates.append(value)
            for key in ("data-srcset", "srcset"):
                srcset=attrs.get(key) or ""
                for entry in srcset.split(","):
                    value=entry.strip().split(" ",1)[0]
                    if value and not value.startswith("data:image/"):
                        candidates.append(value)
            # Guarda a melhor candidata disponível; atributos lazy costumam preceder placeholder.
            if candidates:
                item["image"] = candidates[0]
            item["alt"] = attrs.get("alt") or attrs.get("title") or item["alt"]
    def handle_data(self, data):
        for item in self._active:
            item["text"] += data
    def handle_endtag(self, tag):
        if tag == "a" and self._active:
            self._active.pop()


class _PageMetadataParser(__import__("html.parser", fromlist=["HTMLParser"]).HTMLParser):
    """Metadados de página com título semântico e capa real, inclusive lazy-load."""
    def __init__(self):
        super().__init__(convert_charrefs=True); self.meta={}; self.title=""; self._in_title=False
        self.h1_name=""; self._in_name_h1=False; self.images=[]
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag == "meta":
            key=(attrs.get("property") or attrs.get("name") or "").casefold()
            if key and attrs.get("content"): self.meta[key]=attrs["content"].strip()
        elif tag == "title": self._in_title=True
        elif tag == "h1" and "name" in (attrs.get("itemprop") or "").split(): self._in_name_h1=True
        elif tag == "img":
            for key in ("data-src", "data-lazy-src", "data-original", "data-original-src", "data-image", "src"):
                value=attrs.get(key)
                if value and not value.startswith("data:image/"):
                    self.images.append(value)
            for key in ("data-srcset", "srcset"):
                for entry in (attrs.get(key) or "").split(","):
                    value=entry.strip().split(" ",1)[0]
                    if value and not value.startswith("data:image/"): self.images.append(value)
    def handle_endtag(self, tag):
        if tag == "title": self._in_title=False
        elif tag == "h1": self._in_name_h1=False
    def handle_data(self, data):
        if self._in_title: self.title += data
        if self._in_name_h1: self.h1_name += data

def _clean_catalog_title(value):
    import re
    title=re.sub(r"\s+", " ", str(value or "")).strip(" \t\r\n-|·")
    # Alguns cartões do Illusia usam o rótulo da imagem como título do link.
    title=re.sub(r"\s+(?:[-|·:]\s*)?capa\s*$", "", title, flags=re.I).strip()
    title=re.sub(r"\s*[|·-]\s*(?:Illusia|LycanToons)\s*$", "", title, flags=re.I).strip()
    # Evita classificar idade, nota e contagem como nome de obra.
    if not title or re.fullmatch(r"(?:(?:18\+?|L|14|16)\s*)?(?:[0-5](?:[.,]\d+)?)?", title, re.I) or re.fullmatch(r"(?:18\+?|L|14|16)\s+[0-5](?:[.,]\d+)?", title, re.I):
        return ""
    if len(title) < 2 or len(title) > 300: return ""
    return title

def _marcador_de_bloqueio(html):
    """Indício de desafio ou bloqueio na página, ou None."""
    import re
    low = (html or "").casefold()
    # Anúncios carregam reCAPTCHA em iframes e scripts de páginas normais; para a
    # palavra genérica "captcha", vale só o que sobra fora deles.
    sem_embutidos = re.sub(r"<(script|iframe)\b[^>]*>.*?</\1\s*>", " ", low, flags=re.S)
    for marker in ("cf-chl-", "captcha", "verify you are human", "checking your browser", "access denied"):
        if marker in (sem_embutidos if marker == "captcha" else low):
            return marker
    return None

def _browser_html(module, url, params=None, timeout=30000):
    """Obtém HTML usando Edge Playwright visível; não tenta contornar recusas do site."""
    from urllib.parse import urlencode
    owner = module if hasattr(module, "sync_playwright") else getattr(module, "g", module)
    factory = getattr(owner, "sync_playwright", None)
    if factory is None:
        raise RuntimeError("Playwright não está instalado para esta fonte.")
    target = str(url)
    if params:
        target += ("&" if "?" in target else "?") + urlencode(params)
    manager = factory(); browser = None
    try:
        pw = manager.start()
        browser = pw.chromium.launch(channel="msedge", headless=False)
        page = browser.new_page(user_agent=getattr(owner, "UA", None))
        response = page.goto(target, wait_until="domcontentloaded", timeout=timeout)
        status = response.status if response else None
        if status in (403, 429, 503):
            raise RuntimeError(f"HTTP {status}: a fonte recusou o acesso pelo navegador; fallback interrompido.")
        if status and status >= 400:
            raise RuntimeError(f"HTTP {status}: página não disponível pelo navegador.")
        if hasattr(page, "locator"):
            try:
                if params and ("search" in params or "s" in params):
                    page.locator('a[href*="/series/"], a[href*="/story/"]').first.wait_for(state="attached", timeout=8000)
                elif "/series/" in target or "/story/" in target:
                    page.locator('h1[itemprop="name"]').first.wait_for(state="attached", timeout=5000)
            except Exception:
                pass
        html = page.content()
        low = (html or "").casefold()
        marker = _marcador_de_bloqueio(html)
        if marker:
            erro = RuntimeError("A fonte apresentou um desafio ou bloqueio de acesso; o navegador não tentará contorná-lo.")
            pos = low.find(marker)
            erro.diagnostico = {"indicador": marker, "http_status": status, "url": target,
                                "trecho": " ".join(html[max(0, pos - 100):pos + 140].split())}
            raise erro
        if any(marker in low for marker in ("confirmar que você tem 18", "confirme que você tem 18", "tenho mais de 18", "idade mínima", "age verification", "are you over 18")):
            raise RuntimeError("A fonte exige confirmação de idade; nenhuma confirmação será simulada ou aceita automaticamente.")
        return html
    finally:
        if browser is not None:
            browser.close()
        try: manager.stop()
        except Exception: pass


def _is_access_denial(exc):
    msg = str(exc).casefold()
    return any(token in msg for token in ("http 403", "http 429", "http 503", "persistentblockerror", "siteblockederror", "challenge", "captcha", "confirmação de idade", "age verification"))


def _fetch_metadata_with_engine(module, url, engine="native", fallback_playwright=True):
    if engine == "playwright":
        html = _browser_html(module, url)
        result = _parse_metadata_html(url, html)
        if not result.get("title"):
            raise RuntimeError("O navegador não encontrou o título semântico da obra.")
        return result
    try:
        result = _fetch_page_metadata(module, url)
        if not result.get("title"):
            raise RuntimeError("O HTML convencional não trouxe o título semântico da obra.")
        return result
    except Exception as exc:
        if not fallback_playwright or _is_access_denial(exc):
            raise
        html = _browser_html(module, url)
        result = _parse_metadata_html(url, html)
        if not result.get("title"):
            raise RuntimeError("O navegador também não encontrou o título semântico da obra.")
        return result


def _parse_metadata_html(url, html):
    from urllib.parse import urljoin
    low=(html or "").casefold()
    age_gate=any(term in low for term in ("confirmar que você tem 18", "confirme que você tem 18", "tenho mais de 18", "idade mínima", "age verification", "are you over 18"))
    parser=_PageMetadataParser(); parser.feed(html or ""); parser.close()
    meta=parser.meta
    title=_clean_catalog_title(parser.h1_name or meta.get("og:title") or meta.get("twitter:title") or parser.title)
    description=(meta.get("og:description") or meta.get("description") or "").strip()
    cover=meta.get("og:image") or meta.get("twitter:image") or (parser.images[0] if parser.images else "")
    return {"title":title,"description":description,"cover_url":urljoin(url,cover) if cover else "","requires_age_confirmation":bool(age_gate)}


def _fetch_search(module, url, params, timeout=18):
    owner = module if hasattr(module, "requests") else getattr(module, "g", module)
    ctrl = getattr(module, "REQUEST_CONTROLLER", None)
    if ctrl is None and hasattr(module, "controlador"): ctrl=module.controlador()
    if ctrl is not None: ctrl.ensure_allowed()
    request = lambda: owner.requests.get(url, params=params, headers=getattr(owner, "HEADERS", {"User-Agent":"Mozilla/5.0 (compatible; Mneme/1.0)"}), timeout=timeout)
    if ctrl is not None and hasattr(ctrl, "execute_with_retry"):
        response = ctrl.execute_with_retry("pesquisa_catalogo", request,
            retryable_exceptions=getattr(owner, "RETRYABLE_NETWORK_ERRORS", ()))
    else:
        response = request()
    if response.status_code in (403,429,503):
        if ctrl is not None: ctrl.activate_block("pesquisa_catalogo", response.status_code, "A fonte recusou a pesquisa remota.")
        raise RuntimeError(f"A fonte recusou a pesquisa (HTTP {response.status_code}); nenhuma tentativa de contorno foi feita.")
    response.raise_for_status()
    html=response.text
    if hasattr(module, "_checar_desafio"): module._checar_desafio(html, ctrl)
    low=(html or "").casefold()
    if any(marker in low for marker in ("confirmar que você tem 18", "confirme que você tem 18", "tenho mais de 18", "idade mínima", "age verification", "are you over 18")):
        raise RuntimeError("A fonte exige confirmação de idade; nenhuma confirmação será simulada ou aceita automaticamente.")
    parser=_SearchHTMLParser(); parser.feed(html); parser.close()
    return parser.links


def _fetch_page_metadata(module, url, timeout=18):
    """Busca metadados canônicos da obra por HTTP convencional."""
    owner = module if hasattr(module, "requests") else getattr(module, "g", module)
    headers=getattr(owner, "HEADERS", {"User-Agent":"Mozilla/5.0 (compatible; Mneme/1.0)"})
    response=owner.requests.get(url, headers=headers, timeout=timeout)
    if response.status_code in (403,429,503):
        raise RuntimeError(f"A fonte recusou a página da obra (HTTP {response.status_code}).")
    response.raise_for_status()
    return _parse_metadata_html(url, response.text or "")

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
        page = browser.new_page(user_agent=getattr(owner, "UA", None))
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
    from urllib.parse import urljoin, urlparse, urlencode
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


def _search_illusia(module, query, engine="native", fallback_playwright=True):
    """Pesquisa histórias WordPress; fallback navegador por fonte, sem consentimento implícito."""
    import re
    from urllib.parse import urljoin, urlparse
    base=module.SITE.rstrip("/") + "/"
    if engine == "playwright":
        html=_browser_html(module,base,{"s":query,"post_type":"fcn_story"})
        parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
    else:
        try:
            links=_fetch_search(module,base,{"s":query,"post_type":"fcn_story"})
        except Exception as exc:
            if not fallback_playwright or _is_access_denial(exc): raise
            html=_browser_html(module,base,{"s":query,"post_type":"fcn_story"})
            parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
        if not any("/story/" in str(x.get("url") or "") for x in links) and fallback_playwright:
            html=_browser_html(module,base,{"s":query,"post_type":"fcn_story"})
            parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
    out=[]; seen=set()
    for item in links:
        url=urljoin(base,item.get("url") or "")
        parsed=urlparse(url); parts=[x for x in parsed.path.split("/") if x]
        if parsed.hostname not in {"illusia.com.br","www.illusia.com.br"} or len(parts)<2 or parts[0]!="story": continue
        canonical=f"https://illusia.com.br/story/{parts[1]}/"
        if canonical in seen: continue
        seen.add(canonical)
        raw_title=item.get("text") or item.get("alt") or item.get("title")
        title=_clean_catalog_title(raw_title); cover=item.get("image") or ""; description=""; age=False
        if not title or not cover or re.search(r"\bcapa\s*$",str(raw_title or ""),re.I):
            try:
                detail=_fetch_metadata_with_engine(module,canonical,engine,fallback_playwright)
                title=detail.get("title") or title; cover=cover or detail.get("cover_url") or ""
                description=detail.get("description") or ""; age=bool(detail.get("requires_age_confirmation"))
                if age and not title: continue
            except Exception as exc:
                if _is_access_denial(exc): raise
        if not title: continue
        out.append({"title":title,"url":canonical,"cover_url":urljoin(canonical,cover) if cover else None,"description":description or None,"requires_age_confirmation":age,"content_type":"novel"})
    return out[:30]

def build_registry(lycantoons_module, illusia_module) -> SourceRegistry:
    registry = SourceRegistry()

    def lycan_url(url):
        host = (urlparse(str(url)).hostname or "").lower()
        return host in {"lycantoons.com", "www.lycantoons.com"}

    def lycan_map(url, engine="native", fallback_playwright=True):
        normalized, slug = lycantoons_module.normalizar_link(str(url))
        ctrl = lycantoons_module.REQUEST_CONTROLLER
        def parse(html):
            obj, chapters = lycantoons_module.extrair_series(html)
            return {"id": str(obj["id"]), "slug": slug,
                    "nome": str(obj.get("nome") or obj.get("titulo") or slug),
                    "url": f"{lycantoons_module.SITE}/series/{slug}", "capitulos": chapters}
        if engine == "playwright":
            return parse(_browser_html(lycantoons_module, normalized))
        ctrl.ensure_allowed()
        try:
            response = ctrl.execute_with_retry(
                "mapa_da_obra",
                lambda: lycantoons_module.requests.get(normalized, headers=lycantoons_module.HEADERS,
                    timeout=lycantoons_module.CONFIG["timeouts"]["http_seconds"]),
                retryable_exceptions=lycantoons_module.RETRYABLE_NETWORK_ERRORS)
            if response.status_code in (403,429,503):
                ctrl.activate_block("mapa_da_obra", response.status_code, "A fonte recusou a leitura do mapa.")
                raise RuntimeError(f"HTTP {response.status_code}: acesso recusado.")
            response.raise_for_status()
            return parse(response.text)
        except Exception as exc:
            if not fallback_playwright or _is_access_denial(exc): raise
            try:
                return parse(_browser_html(lycantoons_module, normalized))
            except Exception as erro_navegador:
                erro_navegador.erro_nativo = f"{type(exc).__name__}: {exc}"
                raise

    def lycan_metadata(work, engine="native", fallback_playwright=True):
        return _fetch_metadata_with_engine(lycantoons_module, str((work or {}).get("url") or ""), engine, fallback_playwright)

    def illusia_metadata(work, engine="native", fallback_playwright=True):
        return illusia_module.obter_mapa(str((work or {}).get("url") or ""), engine=engine,
                                         fallback_playwright=fallback_playwright)["metadados"]

    registry.register(SourceAdapter(
        source_id="lycantoons", display_name="LycanToons", content_kind="images",
        supports_comments=False, _module=lycantoons_module,
        _controller_getter=lambda: lycantoons_module.REQUEST_CONTROLLER,
        _budget_getter=lambda: lycantoons_module.DAILY_BUDGET,
        _url_detector=lycan_url,
        _work_detector=lambda work: str((work or {}).get("fonte") or "lycantoons").casefold() == "lycantoons",
        _map_getter=lycan_map, _download=lambda work, interval, **kw: lycantoons_module.baixar_obra(work, intervalo=interval, **kw),
        _verify=lambda work, detalhado=True: lycantoons_module.verificar_obra(work, detalhado=detalhado),
        _reconcile=lambda work, aplicar=False: lycantoons_module.reconciliar_obra(work, aplicar=aplicar),
        _search_catalog=lambda query, **kw: _search_lycantoons(lycantoons_module, query, **kw),
        _metadata_getter=lycan_metadata))

    registry.register(SourceAdapter(
        source_id="illusia", display_name="Illusia", content_kind="text",
        supports_comments=True, _module=illusia_module,
        _controller_getter=illusia_module.controlador, _budget_getter=illusia_module.orcamento,
        _url_detector=illusia_module.eh_link_illusia,
        _work_detector=illusia_module.eh_obra_illusia,
        _map_getter=illusia_module.obter_mapa,
        _download=lambda work, interval, **kw: illusia_module.baixar_obra(work, intervalo=interval, **kw),
        _verify=lambda work, detalhado=True: illusia_module.verificar_obra(work, detalhado=detalhado),
        _reconcile=lambda work, aplicar=False: illusia_module.reconciliar_obra(work, aplicar=aplicar),
        text_filename=illusia_module.ARQ_TEXTO, comments_filename=illusia_module.ARQ_COMENTARIOS,
        _search_catalog=lambda query, **kw: _search_illusia(illusia_module, query, **kw),
        _metadata_getter=illusia_metadata))
    return registry
