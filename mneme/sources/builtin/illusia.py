#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fonte Illusia (illusia.com.br) para novels em texto.

Diferente dos quadrinhos, o conteúdo aqui é texto: cada capítulo é uma única
página HTML. O HTML é lido em memória, o texto é extraído e sanitizado por lista
de tags permitidas, e somente o resultado limpo (texto.json) é gravado em disco.
O HTML bruto não é guardado.

Reaproveita do mneme.core.engine: RequestController (intervalo, retry e
bloqueio persistente), DailyChapterBudget (limites), validações e quarentena.
Esta fonte tem controlador, orçamento e bloqueio PRÓPRIOS (session_state_illusia.json
e quota_state_illusia.json): um bloqueio aqui não trava o LycanToons e vice-versa.
Não contorna bloqueios, desafios ou autenticação.
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import re
import sys
import threading
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from mneme.core import engine as g
from mneme.sources.registry import SourceAdapter
from mneme.sources import web_fetch as _web
from mneme.sources.web_fetch import (
    _SearchHTMLParser, _clean_catalog_title, _fetch_metadata_with_engine, _fetch_search, _is_access_denial,
)

FONTE = "illusia"
SITE = "https://illusia.com.br"
HOSTS = {"illusia.com.br", "www.illusia.com.br"}
CONFIG_FONTES_PATH = g.BASE / "config_fontes.json"
ARQ_TEXTO = "texto.json"
ARQ_COMENTARIOS = "comentarios.json"
ARQ_COMENTARIOS_RAW = "comentarios_raw.html"

PADRAO_CONFIG = {
    "illusia": {
        "min_interval_seconds": 5.0,
        "daily_chapter_limit": 120,
        "rolling_window_chapter_limit": 40,
        "rolling_window_hours": 6,
        "comments_wait_ms": 20000,
    }
}


# --------------------------------------------------------------------------- #
# Configuração própria da fonte (config.json do projeto não é alterado)
# --------------------------------------------------------------------------- #
def carregar_config_fontes(path=CONFIG_FONTES_PATH):
    """Carrega config_fontes.json; cria os padrões se o arquivo não existir."""
    path = Path(path)
    if not path.exists():
        dados = json.loads(json.dumps(PADRAO_CONFIG))
        path.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return dados
    try:
        dados = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Não foi possível ler {path.name}: {exc}. Corrija o arquivo; nenhum padrão será aplicado em silêncio.") from exc
    if not isinstance(dados, dict) or not set(PADRAO_CONFIG).issubset(dados):
        raise RuntimeError("config_fontes.json: seção obrigatória ausente: illusia.")
    # Outras fontes podem manter suas próprias opções sem invalidar o bloco legado.
    for fonte_id, opcoes in dados.items():
        if fonte_id not in PADRAO_CONFIG and (not isinstance(opcoes, dict) or not all(isinstance(k, str) for k in opcoes)):
            raise RuntimeError(f"config_fontes.json: configuração inválida para a fonte {fonte_id!r}.")
    for secao, padrao in PADRAO_CONFIG.items():
        valor = dados[secao]
        if not isinstance(valor, dict) or set(valor) != set(padrao):
            raise RuntimeError(f"config_fontes.json: chaves inválidas na seção '{secao}'.")
        for chave, ref in padrao.items():
            item = valor[chave]
            ok = isinstance(item, (int, float)) and not isinstance(item, bool)
            if isinstance(ref, int) and not isinstance(ref, bool) and ok:
                ok = isinstance(item, int)
            if not ok or item < 0:
                raise RuntimeError(f"config_fontes.json: '{secao}.{chave}' inválido.")
    v = dados["illusia"]
    if (v["daily_chapter_limit"] < 1 or v["rolling_window_chapter_limit"] < 1
            or v["rolling_window_hours"] <= 0 or v["comments_wait_ms"] < 1000):
        raise RuntimeError("config_fontes.json: limites precisam ser maiores que zero.")
    return dados


_LOCK = threading.Lock()
_EST = {}


def _inicializar():
    with _LOCK:
        if "ctrl" in _EST:
            return
        cfg = carregar_config_fontes()["illusia"]
        _EST["cfg"] = cfg
        _EST["ctrl"] = g.RequestController(
            min_interval_seconds=cfg["min_interval_seconds"],
            state_path=g.ROOT / "session_state_illusia.json",
            retry_base_seconds=g.CONFIG["retry"]["base_delay_seconds"],
            retry_max_attempts=g.CONFIG["retry"]["max_attempts"],
            retry_max_delay_seconds=g.CONFIG["retry"]["max_delay_seconds"],
        )
        _EST["budget"] = g.DailyChapterBudget(
            g.ROOT / "quota_state_illusia.json", cfg["daily_chapter_limit"],
            cfg["rolling_window_chapter_limit"], cfg["rolling_window_hours"])


def config():
    _inicializar(); return _EST["cfg"]


def controlador():
    _inicializar(); return _EST["ctrl"]


def orcamento():
    _inicializar(); return _EST["budget"]


def eh_obra_illusia(obra):
    return str((obra or {}).get("fonte", "")).lower() == FONTE


def eh_link_illusia(link):
    try:
        return urlparse(str(link).strip()).netloc.lower() in HOSTS
    except ValueError:
        return False


# --------------------------------------------------------------------------- #
# Mini-DOM (somente biblioteca padrão; o projeto não ganha dependências)
# --------------------------------------------------------------------------- #
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_IGNORAR = {"script", "style", "template", "noscript", "svg", "button", "form", "iframe"}


class No:
    __slots__ = ("tag", "attrs", "filhos", "pai")

    def __init__(self, tag, attrs=None, pai=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.filhos = []
        self.pai = pai

    def classes(self):
        return (self.attrs.get("class") or "").split()


class _Construtor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.raiz = No("#raiz")
        self.atual = self.raiz

    def handle_starttag(self, tag, attrs):
        n = No(tag, [(k, v or "") for k, v in attrs], self.atual)
        self.atual.filhos.append(n)
        if tag not in _VOID:
            self.atual = n

    def handle_startendtag(self, tag, attrs):
        self.atual.filhos.append(No(tag, [(k, v or "") for k, v in attrs], self.atual))

    def handle_endtag(self, tag):
        p = self.atual
        while p is not None and p.tag != tag:
            p = p.pai
        if p is not None and p is not self.raiz:
            self.atual = p.pai

    def handle_data(self, data):
        self.atual.filhos.append(data)


def parse_dom(texto_html):
    c = _Construtor()
    c.feed(texto_html)
    c.close()
    return c.raiz


def varrer(raiz):
    pilha = [raiz]
    while pilha:
        n = pilha.pop()
        yield n
        pilha.extend(f for f in reversed(n.filhos) if isinstance(f, No))


def _casa(n, tag=None, classe=None, id_=None, contem=None):
    if tag and n.tag != tag:
        return False
    if id_ and n.attrs.get("id") != id_:
        return False
    if classe and classe not in n.classes():
        return False
    if contem and not any(contem in c for c in n.classes()):
        return False
    return True


def achar(raiz, **kw):
    for n in varrer(raiz):
        if n is not raiz and _casa(n, **kw):
            return n
    return None


def achar_todos(raiz, **kw):
    return [n for n in varrer(raiz) if n is not raiz and _casa(n, **kw)]


def texto(no):
    partes = []
    pilha = [no]
    while pilha:
        n = pilha.pop()
        if isinstance(n, str):
            partes.append(n)
            continue
        if n.tag in _IGNORAR and n is not no:
            continue
        pilha.extend(reversed(n.filhos))
    return re.sub(r"\s+", " ", "".join(partes)).strip()


def _meta(raiz, **attrs):
    for n in varrer(raiz):
        if n.tag == "meta" and all(n.attrs.get(k) == v for k, v in attrs.items()):
            return n.attrs.get("content", "")
    return ""


def _link_rel(raiz, rel):
    for n in varrer(raiz):
        if n.tag == "link" and n.attrs.get("rel") == rel:
            return n.attrs.get("href", "")
    return ""


def _checar_desafio(texto_html, ctrl=None):
    amostra = texto_html[:6000]
    if re.search(r"<title>\s*(Just a moment|Attention Required|Um momento)", amostra, re.I) or "cf-chl" in amostra:
        if ctrl is not None:
            ctrl.activate_block("desafio_verificacao", 403, "Página de verificação detectada (HTTP 200)")
        raise g.SiteBlockedError("O site apresentou uma página de verificação. A operação foi interrompida sem tentar contorná-la.")


def _agora():
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- #
# Mapa da obra (página /story/SLUG/)
# --------------------------------------------------------------------------- #
def normalizar_link(link):
    link = str(link).strip()
    p = urlparse(link)
    if p.scheme not in ("http", "https") or p.netloc.lower() not in HOSTS:
        raise ValueError("Cole um link válido de uma obra em illusia.com.br.")
    partes = [x for x in p.path.split("/") if x]
    if len(partes) < 2 or partes[0] != "story":
        raise ValueError("O link precisa apontar para /story/SLUG/ (página da obra ou de um capítulo).")
    slug = partes[1]
    return f"{SITE}/story/{slug}/", slug


def _inteiro(s):
    d = re.sub(r"\D", "", str(s or ""))
    return int(d) if d else 0


def _iso_de_unix(valor):
    try:
        return datetime.fromtimestamp(int(valor), timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def parse_mapa(texto_html, slug=None):
    """Extrai metadados e a lista completa de capítulos da página da obra."""
    raiz = parse_dom(texto_html)
    canon = _link_rel(raiz, "canonical")
    m = re.search(r"/story/([^/]+)/?$", urlparse(canon).path) if canon else None
    slug = (m.group(1) if m else None) or slug
    if not slug:
        raise RuntimeError("Não consegui identificar o endereço (slug) da obra no HTML.")

    itens = [n for n in achar_todos(raiz, tag="li", classe="chapter-group__list-item") if n.attrs.get("data-post-id")]
    if not itens:
        raise RuntimeError("Não encontrei a lista de capítulos no HTML. O formato da página pode ter mudado.")

    story_id = ""
    for n in varrer(raiz):
        for c in n.classes():
            mm = re.fullmatch(r"_story-(\d+)", c)
            if mm:
                story_id = mm.group(1)
                break
        if story_id:
            break
    if not story_id:
        story_id = _inteiro(urlparse(_link_rel(raiz, "shortlink")).query.replace("p=", "")) or ""
    if not story_id:
        raise RuntimeError("Não consegui identificar o ID da obra no HTML.")

    caps, vistos = [], set()
    for li in itens:
        a = achar(li, tag="a", classe="chapter-group__list-item-link")
        if a is None or not a.attrs.get("href"):
            continue
        titulo = texto(a)
        marc = achar(li, classe="illusia-ch-marker__num")
        numero_txt = texto(marc) if marc is not None else ""
        if not re.fullmatch(r"\d+(\.\d+)?", numero_txt):
            mn = re.search(r"Cap[ií]tulo\s+(\d+(?:\.\d+)?)", titulo, re.I)
            numero_txt = mn.group(1) if mn else ""
        if not numero_txt:
            continue
        numero = g.chave(numero_txt)
        pid = str(li.attrs["data-post-id"])
        if numero in vistos or pid in {c["id"] for c in caps[-3:]}:
            continue
        vistos.add(numero)
        tm = achar(li, tag="time")
        pal = achar(li, classe="chapter-group__list-item-words")
        caps.append({"id": pid, "numero": numero, "titulo": titulo, "url": a.attrs["href"],
                     "data": _iso_de_unix(tm.attrs.get("datetime")) if tm is not None else None,
                     "palavras": _inteiro(texto(pal)) if pal is not None else 0, "idioma": "pt-BR"})
    if not caps:
        raise RuntimeError("A lista de capítulos veio vazia.")
    caps.sort(key=lambda c: float(c["numero"]))

    h1 = achar(raiz, classe="illusia-single-story__title")
    titulo_obra = texto(h1) if h1 is not None else ""
    if not titulo_obra:
        t = achar(raiz, tag="title")
        titulo_obra = re.sub(r"\s*[–-]\s*Illusia\s*$", "", texto(t)) if t is not None else slug
    cred1 = achar(raiz, classe="illusia-single-story__credits-primary")
    cred2 = achar(raiz, classe="illusia-single-story__credits-secondary")
    status = achar(raiz, classe="story__status")
    desc = achar(raiz, classe="illusia-single-story__description")
    descricao = "\n\n".join(t for t in (texto(p) for p in achar_todos(desc, tag="p")) if t) if desc is not None else ""
    generos = [texto(a) for a in achar_todos(raiz, tag="a", contem="tag-pill") if "_taxonomy-genre" in a.classes()]
    nacion = [texto(a) for a in achar_todos(raiz, tag="a", contem="tag-pill") if "_taxonomy-fandom" in a.classes()]
    ano = None
    if caps[0].get("data"):
        ano = caps[0]["data"][:4]

    aviso = None
    ultimo = float(caps[-1]["numero"])
    if ultimo > len(caps) * 1.05 + 5:
        aviso = (f"A lista tem {len(caps)} capítulos, mas o último é o {caps[-1]['numero']}. "
                 "A página pode ter vindo parcial; confira antes de baixar tudo.")

    return {
        "id": str(story_id), "slug": slug, "nome": titulo_obra or slug, "url": f"{SITE}/story/{slug}",
        "capitulos": caps, "aviso": aviso,
        "fonte": FONTE, "content_type": "novel", "idioma_padrao": "pt-BR", "baixar_comentarios": False,
        "metadados": {
            "provider": "illusia", "provider_id": str(story_id), "title": titulo_obra,
            "description": descricao, "cover_url": _meta(raiz, property="og:image"),
            "genres": generos, "year": ano, "chapters": len(caps),
            "author": (texto(achar(cred1, tag="a")) if cred1 is not None and achar(cred1, tag="a") is not None else ""),
            "artist": "", "source_url": f"{SITE}/story/{slug}/", "content_type": "novel",
            "category": "web_novel", "default_language": "pt-BR",
            "format": "Web novel", "country": nacion[0] if nacion else "",
            "translator": (texto(achar(cred2, tag="a")) if cred2 is not None and achar(cred2, tag="a") is not None else ""),
            "status": re.sub(r"\s+", " ", texto(status)) if status is not None else "",
        },
    }


def _browser_html(url):
    """Lê uma página pelo Edge Playwright visível, sem contornar recusas."""
    if g.sync_playwright is None:
        raise RuntimeError("Playwright não está instalado para a fonte Illusia.")
    manager=g.sync_playwright(); browser=None
    try:
        pw=manager.start(); browser=pw.chromium.launch(channel="msedge",headless=False)
        page=browser.new_page(user_agent=getattr(g,"UA",None))
        response=page.goto(url,wait_until="domcontentloaded",timeout=g.CONFIG["timeouts"]["browser_navigation_ms"])
        status=response.status if response else None
        if status in (403,429,503):
            raise RuntimeError(f"HTTP {status}: a fonte recusou o acesso pelo navegador; nenhuma tentativa de contorno será feita.")
        if status and status>=400: raise RuntimeError(f"HTTP {status}: página não disponível.")
        corpo=page.content(); _checar_desafio(corpo,controlador())
        return corpo
    finally:
        if browser is not None: browser.close()
        try: manager.stop()
        except Exception: pass


def _falha_recuperavel(exc):
    msg=str(exc).casefold()
    return not any(x in msg for x in ("http 403","http 429","http 503","persistentblockerror","siteblockederror","captcha","challenge","idade mínima","age verification"))


def obter_mapa(link, engine="native", fallback_playwright=True):
    """Obtém mapa pelo mecanismo configurado; navegador é fallback em falhas recuperáveis."""
    url, slug = normalizar_link(link)
    ctrl = controlador()
    if engine == "playwright":
        return parse_mapa(_browser_html(url), slug)
    ctrl.ensure_allowed()
    try:
        r = ctrl.execute_with_retry(
            "mapa_da_obra_illusia",
            lambda: g.requests.get(url, headers=g.HEADERS, timeout=g.CONFIG["timeouts"]["http_seconds"]),
            retryable_exceptions=g.RETRYABLE_NETWORK_ERRORS)
        if r.status_code in (403,429,503):
            ctrl.activate_block("mapa_da_obra_illusia",r.status_code,"A fonte recusou a leitura do mapa.")
            raise RuntimeError(f"HTTP {r.status_code}: acesso recusado.")
        r.raise_for_status()
        corpo = r.content.decode("utf-8", "replace")
        _checar_desafio(corpo, ctrl)
        return parse_mapa(corpo, slug)
    except Exception as exc:
        if not fallback_playwright or not _falha_recuperavel(exc): raise
        return parse_mapa(_browser_html(url), slug)


# --------------------------------------------------------------------------- #
# Capítulo: extração e sanitização do texto
# --------------------------------------------------------------------------- #
_INLINE = {"em": "em", "i": "em", "strong": "strong", "b": "strong", "u": "u", "s": "s",
           "del": "s", "strike": "s", "sub": "sub"}
_TITULOS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _num_nota(no):
    a = achar(no, tag="a")
    href = a.attrs.get("href", "") if a is not None else ""
    m = re.search(r"fn-(\d+)", href)
    if m:
        return int(m.group(1))
    return _inteiro(texto(no)) or None


def _inline(no, saida):
    for f in no.filhos:
        if isinstance(f, str):
            saida.append(_html.escape(f, quote=False))
            continue
        t = f.tag
        if t in _IGNORAR:
            continue
        if t == "br":
            saida.append("<br>")
        elif t == "sup" and ("illusia-fn-sup" in f.classes() or achar(f, classe="illusia-fn-ref") is not None):
            n = _num_nota(f)
            if n:
                saida.append(f'<sup data-fn="{n}">{n}</sup>')
        elif t in _INLINE:
            tag = _INLINE[t]
            saida.append(f"<{tag}>")
            _inline(f, saida)
            saida.append(f"</{tag}>")
        else:
            _inline(f, saida)


def html_inline(no):
    s = []
    _inline(no, s)
    out = re.sub(r"\s+", " ", "".join(s)).strip()
    out = re.sub(r"<(em|strong|u|s|sub)>\s*</\1>", "", out)
    return re.sub(r"\s*<br>\s*$", "", out)


def _texto_puro(h):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", "", h))).strip()


def _blocos(no, saida):
    for f in no.filhos:
        if isinstance(f, str):
            continue
        t = f.tag
        cls = f.classes()
        if t in _IGNORAR or t == "aside" or any(c.startswith("illusia-fn") for c in cls):
            continue
        if t == "p":
            h = html_inline(f)
            if _texto_puro(h) or "<br>" in h:
                saida.append({"t": "p", "h": h})
        elif t in _TITULOS:
            h = html_inline(f)
            if _texto_puro(h):
                saida.append({"t": "h", "h": h})
        elif t == "hr":
            saida.append({"t": "hr"})
        elif t == "blockquote":
            ps = achar_todos(f, tag="p")
            for p in (ps or [f]):
                h = html_inline(p)
                if _texto_puro(h):
                    saida.append({"t": "q", "h": h})
        elif t in ("ul", "ol"):
            for i, li in enumerate(achar_todos(f, tag="li"), 1):
                h = html_inline(li)
                if _texto_puro(h):
                    saida.append({"t": "p", "h": (f"{i}. " if t == "ol" else "• ") + h})
        elif t in ("div", "section", "article", "figure", "center", "main"):
            _blocos(f, saida)
        else:
            h = html_inline(f)
            if _texto_puro(h):
                saida.append({"t": "p", "h": h})


def parse_capitulo(texto_html, url=None):
    """Extrai título, texto e notas de rodapé de uma página de capítulo."""
    raiz = parse_dom(texto_html)
    sec = achar(raiz, tag="section", id_="chapter-content") or achar(raiz, id_="chapter-content")
    if sec is None:
        raise RuntimeError("Não encontrei o texto do capítulo (#chapter-content). O formato da página pode ter mudado.")
    blocos = []
    _blocos(sec, blocos)
    notas = []
    for li in achar_todos(sec, tag="li", contem="illusia-fn-item"):
        m = re.search(r"fn-(\d+)", li.attrs.get("id", ""))
        c = achar(li, classe="illusia-fn-content")
        h = html_inline(c if c is not None else li)
        if _texto_puro(h):
            notas.append({"n": int(m.group(1)) if m else len(notas) + 1, "h": h})
    if not blocos:
        raise RuntimeError("O capítulo veio sem parágrafos de texto.")

    h1 = achar(raiz, classe="chapter__title")
    titulo = texto(h1) if h1 is not None else ""
    if not titulo:
        t = achar(raiz, tag="title")
        titulo = re.sub(r"\s*[–-]\s*Illusia\s*$", "", texto(t)) if t is not None else ""
    c1 = achar(raiz, classe="chapter__credits-primary")
    c2 = achar(raiz, classe="chapter__credits-secondary")
    com = achar(raiz, id_="comments")
    html_tag = next((n for n in raiz.filhos if isinstance(n, No) and n.tag == "html"), None)
    idioma = (html_tag.attrs.get("lang") if html_tag is not None else "") or "pt-BR"
    plano = " ".join(_texto_puro(b.get("h", "")) for b in blocos)
    return {
        "titulo": titulo, "autor": texto(achar(c1, tag="a")) if c1 is not None and achar(c1, tag="a") is not None else "",
        "tradutor": texto(achar(c2, tag="a")) if c2 is not None and achar(c2, tag="a") is not None else "",
        "idioma": "pt-BR" if idioma.lower().replace("_", "-") in ("pt-br", "pt") else idioma,
        "post_id": (com.attrs.get("data-post-id") if com is not None else "") or "",
        "url_origem": _meta(raiz, property="og:url") or url or "",
        "blocos": blocos, "notas": notas, "palavras": len(re.findall(r"\w+", plano)),
    }


# --------------------------------------------------------------------------- #
# Comentários (página renderizada; heurístico, ver README)
# --------------------------------------------------------------------------- #
def _id_comentario(n):
    m = re.fullmatch(r"(?:div-)?comment-(\d+)", n.attrs.get("id", ""))
    return m.group(1) if m else None


def _proprios(no, conjunto):
    pilha = list(reversed([f for f in no.filhos if isinstance(f, No)]))
    while pilha:
        n = pilha.pop()
        if id(n) in conjunto:
            continue
        yield n
        pilha.extend(reversed([f for f in n.filhos if isinstance(f, No)]))


def _primeiro_com(nos, padroes, exclui=("avatar",)):
    for p in padroes:
        for n in nos:
            if any(p in c.lower() and not any(x in c.lower() for x in exclui) for c in n.classes()):
                t = texto(n)
                if t:
                    return n, t
    return None, ""


def parse_comentarios(texto_html, limite=2000):
    """Interpreta o HTML renderizado de #comments. Devolve (lista_aninhada, total)."""
    raiz = parse_dom(texto_html)
    cont = achar(raiz, id_="comments") or raiz
    candidatos = [n for n in varrer(cont) if _id_comentario(n)]
    por_id = {}
    for n in candidatos:  # prefere o elemento mais externo de cada comentário
        cid = _id_comentario(n)
        if cid not in por_id:
            por_id[cid] = n
    nos = {cid: n for cid, n in por_id.items()}
    conj = {id(n) for n in nos.values()}
    ordem = list(nos)[:limite]
    itens = {}
    for cid in ordem:
        n = nos[cid]
        proprios = list(_proprios(n, conj))
        _, autor = _primeiro_com(proprios, ["comment__author", "comment-author", "author-name", "author"])
        tm = next((x for x in proprios if x.tag == "time"), None)
        data = None
        if tm is not None:
            dt = tm.attrs.get("datetime", "")
            data = _iso_de_unix(dt) if dt.isdigit() else (dt or texto(tm))
        if not data:
            _, data = _primeiro_com(proprios, ["date", "time"])
        corpo, _ = _primeiro_com(proprios, ["comment__content", "comment-content", "comment__body", "comment-body", "comment-text", "content"])
        paragrafos = []
        if corpo is not None:
            ps = [x for x in _proprios(corpo, conj) if x.tag == "p"]
            paragrafos = [texto(p) for p in ps if texto(p)] or ([texto(corpo)] if texto(corpo) else [])
        else:
            paragrafos = [texto(x) for x in proprios if x.tag == "p" and texto(x)]
        likes_no, likes_txt = _primeiro_com(proprios, ["like"])
        spoiler = any("spoiler" in c.lower() for x in ([corpo] if corpo is not None else []) + (list(_proprios(corpo, conj)) if corpo is not None else []) for c in x.classes())
        itens[cid] = {"id": cid, "autor": (autor or "Anônimo")[:120], "data": data or None,
                      "texto": [p[:6000] for p in paragrafos][:80], "spoiler": bool(spoiler),
                      "likes": _inteiro(likes_txt) if likes_txt and _inteiro(likes_txt) < 10**7 else None,
                      "respostas": []}
    raizes = []
    for cid in ordem:
        pai = nos[cid].pai
        pid = None
        while pai is not None:
            if id(pai) in conj:
                pid = next((k for k in ordem if nos[k] is pai), None)
                break
            pai = pai.pai
        (itens[pid]["respostas"] if pid in itens else raizes).append(itens[cid])
    return [c for c in raizes if c["texto"]], len([c for c in itens.values() if c["texto"]])


# --------------------------------------------------------------------------- #
# Armazenamento local
# --------------------------------------------------------------------------- #
def _json_atomico(path, dados):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def _ultimo_hash_manifesto(pasta, arquivo=ARQ_TEXTO):
    mf = Path(pasta) / "manifesto.jsonl"
    ultimo = None
    if mf.is_file():
        for linha in mf.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                reg = json.loads(linha)
            except ValueError:
                continue
            if reg.get("arquivo") == arquivo:
                ultimo = reg.get("sha256")
    return ultimo


def validar_texto(pasta):
    """(ok, motivo). Confere JSON, blocos e SHA-256 do manifesto quando existir."""
    arq = Path(pasta) / ARQ_TEXTO
    if not arq.is_file() or arq.stat().st_size < 20:
        return False, "texto.json ausente"
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "texto.json ilegível"
    if not isinstance(dados, dict) or not dados.get("blocos"):
        return False, "texto.json sem conteúdo"
    esperado = _ultimo_hash_manifesto(pasta)
    if esperado and esperado != _sha(arq):
        return False, "hash divergente do manifesto"
    return True, ""


def ler_texto(pasta):
    arq = Path(pasta) / ARQ_TEXTO
    return json.loads(arq.read_text(encoding="utf-8"))


def ler_comentarios(pasta):
    arq = Path(pasta) / ARQ_COMENTARIOS
    if not arq.is_file():
        return None
    return json.loads(arq.read_text(encoding="utf-8"))


def salvar_texto(pasta, cap, parsed, metodo):
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    dados = {
        "versao": 1, "fonte": FONTE, "numero": cap["numero"], "id": str(cap["id"]),
        "titulo": cap.get("titulo") or parsed.get("titulo") or f"Capítulo {cap['numero']}",
        "titulo_pagina": parsed.get("titulo"), "autor": parsed.get("autor"), "tradutor": parsed.get("tradutor"),
        "idioma": parsed.get("idioma") or "pt-BR", "url_origem": cap.get("url") or parsed.get("url_origem"),
        "palavras": parsed["palavras"], "coletado_em_utc": _agora(),
        "blocos": parsed["blocos"], "notas": parsed["notas"],
    }
    arq = pasta / ARQ_TEXTO
    _json_atomico(arq, dados)
    reg = {"arquivo": ARQ_TEXTO, "url_origem": dados["url_origem"], "bytes": arq.stat().st_size,
           "sha256": _sha(arq), "coletado_em_utc": dados["coletado_em_utc"], "metodo_coleta": metodo}
    with (pasta / "manifesto.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    (pasta / ".ok").touch()
    return dados


def salvar_comentarios(pasta, post_id, html_renderizado):
    pasta = Path(pasta)
    lista, total = parse_comentarios(html_renderizado)
    aviso = None
    if total == 0:
        bruto = texto(parse_dom(html_renderizado))
        if len(bruto) > 400:
            (pasta / ARQ_COMENTARIOS_RAW).write_text(html_renderizado[:2_000_000], encoding="utf-8")
            aviso = "estrutura de comentários não reconhecida; HTML salvo em comentarios_raw.html para análise"
    _json_atomico(pasta / ARQ_COMENTARIOS, {"versao": 1, "fonte": FONTE, "post_id": post_id,
                                            "coletado_em_utc": _agora(), "total": total,
                                            "aviso": aviso, "comentarios": lista})
    return total, aviso


# --------------------------------------------------------------------------- #
# Integridade (versão em texto das verificações do gerenciador)
# --------------------------------------------------------------------------- #
def verificar_obra(obra, detalhado=True):
    raiz = g.raiz_obra(obra)
    completos = incompletos = sem_dados = 0
    for c in g.carregar_caps(obra):
        n = g.chave(c["numero"])
        pasta = raiz / g.pasta_cap(n)
        ok, motivo = validar_texto(pasta)
        if ok and (pasta / ".ok").exists():
            completos += 1
        elif not (pasta / ARQ_TEXTO).exists():
            incompletos += 1
            if detalhado:
                print(f"  Cap. {n}: sem texto local")
        else:
            incompletos += 1
            if detalhado:
                print(f"  Cap. {n}: {motivo or 'sem marcador .ok'}")
    print(f"Obra: {obra['nome']} | Completos: {completos} | Incompletos: {incompletos}")
    return completos, incompletos, sem_dados


def reconciliar_obra(obra, aplicar=False):
    """Devolve [(numero, {'faltantes_ou_invalidos': [...]}, erro)] no formato esperado pela interface."""
    raiz = g.raiz_obra(obra)
    resultado = []
    for c in g.carregar_caps(obra):
        n = g.chave(c["numero"])
        pasta = raiz / g.pasta_cap(n)
        if not pasta.is_dir():
            continue
        ok, motivo = validar_texto(pasta)
        tem_ok = (pasta / ".ok").exists()
        problemas = []
        try:
            if (pasta / ARQ_TEXTO).exists() and not ok:
                problemas.append(motivo)
                if aplicar:
                    g._mover_para_quarentena(pasta / ARQ_TEXTO, pasta)
                    (pasta / ".ok").unlink(missing_ok=True)
            elif ok and not tem_ok and aplicar:
                (pasta / ".ok").touch()
            elif tem_ok and not (pasta / ARQ_TEXTO).exists():
                problemas.append(".ok sem texto")
                if aplicar:
                    (pasta / ".ok").unlink(missing_ok=True)
            for tmp in pasta.glob("*.part"):
                problemas.append(f"temporário {tmp.name}")
                if aplicar:
                    g._mover_para_quarentena(tmp, pasta)
            resultado.append((n, {"faltantes_ou_invalidos": problemas}, None))
        except Exception as e:  # relatório por capítulo, sem interromper a obra
            resultado.append((n, None, str(e)))
    return resultado


# --------------------------------------------------------------------------- #
# Download
# --------------------------------------------------------------------------- #
def _buscar_http(ctrl, url):
    r = ctrl.execute_with_retry(
        "capitulo_novel", lambda: g.requests.get(url, headers=g.HEADERS, timeout=g.CONFIG["timeouts"]["http_seconds"]),
        retryable_exceptions=g.RETRYABLE_NETWORK_ERRORS)
    if r.status_code in (403, 429, 503):
        ctrl.activate_block("capitulo_novel", r.status_code, "A fonte recusou o acesso ao capítulo.")
        raise RuntimeError(f"HTTP {r.status_code}: acesso recusado.")
    if r.status_code in (404, 410):
        raise RuntimeError(f"HTTP {r.status_code}: capítulo não encontrado na fonte.")
    r.raise_for_status()
    corpo = r.content.decode("utf-8", "replace")
    _checar_desafio(corpo, ctrl)
    return corpo


def _buscar_navegador(page, ctrl, url, espera_ms):
    """Uma navegação: devolve (HTML bruto do servidor, HTML renderizado de #comments ou None)."""
    resp = ctrl.execute_with_retry(
        "capitulo_novel_navegador",
        lambda: page.goto(url, wait_until="domcontentloaded", timeout=g.CONFIG["timeouts"]["browser_navigation_ms"]),
        retryable_exceptions=g.RETRYABLE_NETWORK_ERRORS)
    if resp is None or resp.status != 200:
        raise RuntimeError(f"HTTP {resp.status if resp else 'sem resposta'}; download interrompido sem contornar bloqueios.")
    # No modo navegador, a fonte dos dados é o DOM efetivamente carregado.
    bruto = page.content()
    _checar_desafio(bruto, ctrl)
    com = None
    try:
        page.wait_for_selector("#comments", timeout=espera_ms)
        # o tema carrega os comentários só quando a seção entra na tela
        page.evaluate("() => { const c = document.querySelector('#comments'); if (c) c.scrollIntoView({block: 'center'}); }")
        page.wait_for_function(
            "() => { const c = document.querySelector('#comments'); return !!c && !c.querySelector('.comments-skeleton'); }",
            timeout=espera_ms)
        com = page.eval_on_selector("#comments", "e => e.outerHTML")
    except g.PlaywrightTimeoutError:
        com = None
    return bruto, com


def baixar_obra(obra, intervalo=None, engine="native", fallback_playwright=True):
    """Baixa capítulos usando o mecanismo selecionado, com fallback recuperável."""
    g.CANCEL_DOWNLOAD.clear()
    cfg, ctrl, orc = config(), controlador(), orcamento()
    caps = g.filtrar_capitulos_intervalo(g.carregar_caps(obra), intervalo)
    raiz = g.raiz_obra(obra)
    if not caps:
        print("Nenhum capítulo encontrado no intervalo informado.")
        return {"status": "failed", "reason": "empty_interval", "chapters": 0}
    quer_com = bool(obra.get("baixar_comentarios"))
    if (engine == "playwright" or quer_com or fallback_playwright) and g.sync_playwright is None:
        if engine == "playwright":
            return {"status":"failed","reason":"playwright_unavailable","chapters":0}
        print("AVISO: Playwright não instalado; fallback/comentários indisponíveis.")
        quer_com = False
        fallback_playwright = False
    usar_browser = engine == "playwright"
    work_id = str(obra.get("id", obra.get("slug", "obra")))
    print(f"\nObra: {obra['nome']} (Illusia) | comentários: {'sim' if quer_com else 'não'} | {len(caps)} capítulo(s) no intervalo")
    g.log_event("info", "download_session_started", "Sessão de download iniciada", work_id=work_id,
                work_name=obra.get("nome"), operation="download_novel")

    manager = pw = browser = page = None
    processados = erros = textos = comentarios = 0
    motivo_parada = "completed"
    try:
        for pos, c in enumerate(caps, 1):
            if g.CANCEL_DOWNLOAD.is_set():
                motivo_parada = "cancelled"
                break
            n = g.chave(c["numero"])
            pasta = raiz / g.pasta_cap(n)
            pasta.mkdir(parents=True, exist_ok=True)
            texto_ok = (pasta / ".ok").exists() and validar_texto(pasta)[0]
            com_ok = (pasta / ARQ_COMENTARIOS).exists()
            if texto_ok and (not quer_com or com_ok):
                continue
            if (pasta / ".ok").exists() and not texto_ok:
                (pasta / ".ok").unlink(missing_ok=True)
            try:
                b = orc.reserve(work_id, c["id"])
            except (g.DailyLimitReached, g.RollingWindowLimitReached) as e:
                print(f"\nLIMITE: {e}")
                motivo_parada = "paused_limit"
                break
            print(f"[{pos}/{len(caps)}] Capítulo {n} — {'texto + comentários' if quer_com else 'texto'} "
                  f"(dia: {b['used']}/{b['limit']} | {b['window_hours']:g}h: {b['window_used']}/{b['window_limit']})")
            g.log_event("info", "chapter_started", "Processamento do capítulo iniciado", work_id=work_id,
                        work_name=obra.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n))
            try:
                url = c.get("url") or ""
                if urlparse(url).netloc.lower() not in HOSTS:
                    raise RuntimeError("URL do capítulo fora do domínio esperado; ignorado.")
                com_html = None
                if usar_browser:
                    if page is None:
                        manager = g.sync_playwright()
                        pw = manager.start()
                        browser = pw.chromium.launch(channel="msedge", headless=False)
                        page = browser.new_page()
                    bruto, com_html = _buscar_navegador(page, ctrl, url, cfg["comments_wait_ms"] if quer_com else 1000)
                    metodo = "Playwright/Microsoft Edge"
                else:
                    try:
                        bruto = _buscar_http(ctrl, url) if not texto_ok else None
                        com_html = bruto if quer_com else None
                        metodo = "requests"
                    except Exception as native_exc:
                        if not fallback_playwright or not _falha_recuperavel(native_exc):
                            raise
                        if page is None:
                            manager = g.sync_playwright(); pw = manager.start()
                            browser = pw.chromium.launch(channel="msedge", headless=False); page = browser.new_page()
                        bruto, com_html = _buscar_navegador(page, ctrl, url, 1000)
                        metodo = "Playwright/Microsoft Edge (fallback)"
                post_id = ""
                if not texto_ok:
                    try:
                        parsed = parse_capitulo(bruto, url)
                    except Exception as parse_exc:
                        if engine != "native" or not fallback_playwright or not _falha_recuperavel(parse_exc):
                            raise
                        if page is None:
                            manager = g.sync_playwright(); pw = manager.start()
                            browser = pw.chromium.launch(channel="msedge", headless=False); page = browser.new_page()
                        bruto, com_html = _buscar_navegador(page, ctrl, url, cfg["comments_wait_ms"] if quer_com else 1000)
                        metodo = "Playwright/Microsoft Edge (fallback de extração)"
                        parsed = parse_capitulo(bruto, url)
                    post_id = parsed.get("post_id") or str(c["id"])
                    dados = salvar_texto(pasta, c, parsed, metodo)
                    textos += 1
                    print(f"  TEXTO SALVO: {dados['palavras']} palavras, {len(dados['notas'])} nota(s).")
                    g.log_event("info", "chapter_completed", "Capítulo concluído", work_id=work_id,
                                work_name=obra.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n),
                                pages_total=1, pages_downloaded=1)
                if quer_com:
                    if quer_com and com_html:
                        total, aviso = salvar_comentarios(pasta, post_id or str(c["id"]), com_html)
                        comentarios += 1
                        print(f"  COMENTÁRIOS: {total}" + (f" — {aviso}" if aviso else ""))
                    elif quer_com:
                        print("  Comentários não carregaram a tempo; o texto foi mantido. Rode o capítulo de novo para tentar outra vez.")
                processados += 1
            except Exception as e:
                erros += 1
                print(f"  ERRO: {e}")
                g.log_event("error", "chapter_failed", "Falha no processamento do capítulo", work_id=work_id,
                            work_name=obra.get("nome"), chapter_id=str(c.get("id", "")), chapter_number=str(n),
                            error_type=type(e).__name__)
                with (raiz / "falhas.txt").open("a", encoding="utf-8") as f:
                    f.write(f"Capítulo {n}: {e}\n")
                msg = str(e)
                if isinstance(e, (g.SiteBlockedError, g.PersistentBlockError)) or any(k in msg for k in ("HTTP 403", "HTTP 429", "HTTP 503")):
                    print("\nAcesso recusado ou bloqueio persistente. O download foi encerrado para não gerar novas requisições.")
                    motivo_parada = "blocked"
                    break
        print(f"\nSessão encerrada. Capítulos tentados: {processados}; textos salvos: {textos}; "
              f"comentários coletados: {comentarios}; falhas: {erros}.")
        g.log_event("info", "download_session_finished", "Sessão de download encerrada", work_id=work_id,
                    work_name=obra.get("nome"), operation="download_novel", attempt=processados,
                    error_type="none" if erros == 0 else "chapter_errors")
        status = motivo_parada if motivo_parada != "completed" else ("failed" if erros else "completed")
        return {"status": status, "chapters": processados, "errors": erros, "texts_saved": textos,
                "comments_saved": comentarios, "pages_downloaded": textos}
    finally:
        try:
            if browser is not None:
                browser.close()
        finally:
            if pw is not None:
                pw.stop()


def _search_illusia(module, query, engine="native", fallback_playwright=True):
    """Pesquisa histórias WordPress; fallback navegador por fonte, sem consentimento implícito."""
    import re
    from urllib.parse import urljoin, urlparse
    base=module.SITE.rstrip("/") + "/"
    if engine == "playwright":
        html=_web._browser_html(module,base,{"s":query,"post_type":"fcn_story"})
        parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
    else:
        try:
            links=_fetch_search(module,base,{"s":query,"post_type":"fcn_story"})
        except Exception as exc:
            if not fallback_playwright or _is_access_denial(exc): raise
            html=_web._browser_html(module,base,{"s":query,"post_type":"fcn_story"})
            parser=_SearchHTMLParser(); parser.feed(html); parser.close(); links=parser.links
        if not any("/story/" in str(x.get("url") or "") for x in links) and fallback_playwright:
            html=_web._browser_html(module,base,{"s":query,"post_type":"fcn_story"})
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


def create_adapter(core=None):
    """Cria o adaptador do Illusia. O núcleo já é importado por este módulo; `core` existe
    apenas para manter a mesma assinatura dos demais adaptadores."""
    module = sys.modules[__name__]

    def metadata(work, engine="native", fallback_playwright=True):
        return obter_mapa(str((work or {}).get("url") or ""), engine=engine,
                          fallback_playwright=fallback_playwright)["metadados"]

    return SourceAdapter(
        source_id=FONTE, display_name="Illusia", content_kind="text",
        supports_comments=True, _module=module,
        _controller_getter=controlador, _budget_getter=orcamento,
        _url_detector=eh_link_illusia, _work_detector=eh_obra_illusia,
        _map_getter=obter_mapa,
        _download=lambda work, interval, **kw: baixar_obra(work, intervalo=interval, **kw),
        _verify=lambda work, detalhado=True: verificar_obra(work, detalhado=detalhado),
        _reconcile=lambda work, aplicar=False: reconciliar_obra(work, aplicar=aplicar),
        text_filename=ARQ_TEXTO, comments_filename=ARQ_COMENTARIOS,
        _search_catalog=lambda query, **kw: _search_illusia(module, query, **kw),
        _metadata_getter=metadata)
