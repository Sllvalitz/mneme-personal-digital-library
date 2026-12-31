# -*- coding: utf-8 -*-
"""Utilidades compartilhadas pelos adaptadores de fonte.

Busca de HTML (requisição nativa ou navegador visível), detecção de bloqueio
ou desafio, e extração de título e metadados de páginas de obra. Nada aqui
conhece um site específico: cada adaptador passa o seu módulo de infraestrutura.
"""
from __future__ import annotations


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


from mneme.core import browser as browser_factory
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


def _block_marker(html):
    """Indício de desafio ou bloqueio na página, ou None."""
    import re
    low = (html or "").casefold()
    # Anúncios carregam reCAPTCHA em iframes e scripts de páginas normais; para a
    # palavra genérica "captcha", vale só o que sobra fora deles.
    without_embedded = re.sub(r"<(script|iframe)\b[^>]*>.*?</\1\s*>", " ", low, flags=re.S)
    for marker in ("cf-chl-", "captcha", "verify you are human", "checking your browser", "access denied"):
        if marker in (without_embedded if marker == "captcha" else low):
            return marker
    return None


def _browser_html(module, url, params=None, timeout=30000):
    """Obtém HTML usando Edge Playwright visível; não tenta contornar recusas do site."""
    from urllib.parse import urlencode
    owner = module if hasattr(module, "sync_playwright") else getattr(module, "core", module)
    factory = getattr(owner, "sync_playwright", None)
    if factory is None:
        raise RuntimeError("Playwright não está instalado para esta fonte.")
    target = str(url)
    if params:
        target += ("&" if "?" in target else "?") + urlencode(params)
    manager = factory(); browser = None
    try:
        pw = manager.start()
        browser = browser_factory.launch(pw)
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
        marker = _block_marker(html)
        if marker:
            error_message = RuntimeError("A fonte apresentou um desafio ou bloqueio de acesso; o navegador não tentará contorná-lo.")
            pos = low.find(marker)
            error_message.diagnostics = {"indicador": marker, "http_status": status, "url": target,
                                "trecho": " ".join(html[max(0, pos - 100):pos + 140].split())}
            raise error_message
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
    owner = module if hasattr(module, "requests") else getattr(module, "core", module)
    ctrl = getattr(module, "REQUEST_CONTROLLER", None)
    if ctrl is None and hasattr(module, "controller"): ctrl=module.controller()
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
    if hasattr(module, "_check_challenge"): module._check_challenge(html, ctrl)
    low=(html or "").casefold()
    if any(marker in low for marker in ("confirmar que você tem 18", "confirme que você tem 18", "tenho mais de 18", "idade mínima", "age verification", "are you over 18")):
        raise RuntimeError("A fonte exige confirmação de idade; nenhuma confirmação será simulada ou aceita automaticamente.")
    parser=_SearchHTMLParser(); parser.feed(html); parser.close()
    return parser.links


def _fetch_page_metadata(module, url, timeout=18):
    """Busca metadados canônicos da obra por HTTP convencional."""
    owner = module if hasattr(module, "requests") else getattr(module, "core", module)
    headers=getattr(owner, "HEADERS", {"User-Agent":"Mozilla/5.0 (compatible; Mneme/1.0)"})
    ctrl=module.controller() if hasattr(module, "controller") else getattr(module, "REQUEST_CONTROLLER", None)
    request=lambda: owner.requests.get(url, headers=headers, timeout=timeout)
    response=ctrl.execute("detalhe_obra", request) if ctrl is not None else request()
    if response.status_code in (403,429,503):
        raise RuntimeError(f"A fonte recusou a página da obra (HTTP {response.status_code}).")
    response.raise_for_status()
    return _parse_metadata_html(url, response.text or "")
