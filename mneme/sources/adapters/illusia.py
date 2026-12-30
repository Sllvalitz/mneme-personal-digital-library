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

from mneme.core import engine as core
from mneme.core import storage
from mneme.sources.registry import SourceAdapter
from mneme.sources import web_fetch as _web
from mneme.sources.web_fetch import (
    _SearchHTMLParser, _clean_catalog_title, _fetch_metadata_with_engine, _fetch_search, _is_access_denial,
)

SOURCE_KEY = "illusia"
SITE = "https://illusia.com.br"
HOSTS = {"illusia.com.br", "www.illusia.com.br"}
SOURCES_CONFIG_PATH = core.BASE / "config_fontes.json"
TEXT_FILE = "texto.json"
COMMENTS_FILE = "comentarios.json"
RAW_COMMENTS_FILE = "comentarios_raw.html"

SOURCE_DEFAULTS = {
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
# Usa os limites de config_fontes.json e a contagem própria já existentes.
OWN_LIMITS = True


def load_source_config(path=SOURCES_CONFIG_PATH):
    """Carrega config_fontes.json; cria os padrões se o arquivo não existir."""
    path = Path(path)
    if not path.exists():
        data = json.loads(json.dumps(SOURCE_DEFAULTS))
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return data
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Não foi possível ler {path.name}: {exc}. Corrija o arquivo; nenhum padrão será aplicado em silêncio.") from exc
    if not isinstance(data, dict) or not set(SOURCE_DEFAULTS).issubset(data):
        raise RuntimeError("config_fontes.json: seção obrigatória ausente: illusia.")
    # Outras fontes podem manter suas próprias opções sem invalidar o bloco legado.
    for source_key_id, options in data.items():
        if source_key_id not in SOURCE_DEFAULTS and (not isinstance(options, dict) or not all(isinstance(k, str) for k in options)):
            raise RuntimeError(f"config_fontes.json: configuração inválida para a fonte {source_key_id!r}.")
    for section_name, default_value in SOURCE_DEFAULTS.items():
        value_item = data[section_name]
        if not isinstance(value_item, dict) or set(value_item) != set(default_value):
            raise RuntimeError(f"config_fontes.json: chaves inválidas na seção '{section_name}'.")
        for number_key, ref in default_value.items():
            item = value_item[number_key]
            ok = isinstance(item, (int, float)) and not isinstance(item, bool)
            if isinstance(ref, int) and not isinstance(ref, bool) and ok:
                ok = isinstance(item, int)
            if not ok or item < 0:
                raise RuntimeError(f"config_fontes.json: '{section_name}.{number_key}' inválido.")
    v = data["illusia"]
    if (v["daily_chapter_limit"] < 1 or v["rolling_window_chapter_limit"] < 1
            or v["rolling_window_hours"] <= 0 or v["comments_wait_ms"] < 1000):
        raise RuntimeError("config_fontes.json: limites precisam ser maiores que zero.")
    return data


_LOCK = threading.Lock()
_STATE = {}


def _initialize():
    with _LOCK:
        if "ctrl" in _STATE:
            return
        cfg = load_source_config()["illusia"]
        _STATE["cfg"] = cfg
        _STATE["ctrl"] = core.RequestController(
            min_interval_seconds=cfg["min_interval_seconds"],
            state_path=core.ROOT / "session_state_illusia.json",
            retry_base_seconds=core.CONFIG["retry"]["base_delay_seconds"],
            retry_max_attempts=core.CONFIG["retry"]["max_attempts"],
            retry_max_delay_seconds=core.CONFIG["retry"]["max_delay_seconds"],
        )
        _STATE["budget"] = core.DailyChapterBudget(
            core.ROOT / "quota_state_illusia.json", cfg["daily_chapter_limit"],
            cfg["rolling_window_chapter_limit"], cfg["rolling_window_hours"])


def config():
    _initialize(); return _STATE["cfg"]


def controller():
    _initialize(); return _STATE["ctrl"]


def budget():
    _initialize(); return _STATE["budget"]


def is_illusia_work(work):
    return str((work or {}).get("fonte", "")).lower() == SOURCE_KEY


def is_illusia_link(link):
    try:
        return urlparse(str(link).strip()).netloc.lower() in HOSTS
    except ValueError:
        return False


# --------------------------------------------------------------------------- #
# Mini-DOM (somente biblioteca padrão; o projeto não ganha dependências)
# --------------------------------------------------------------------------- #
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_IGNORED_TAGS = {"script", "style", "template", "noscript", "svg", "button", "form", "iframe"}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.children = []
        self.parent = parent

    def classes(self):
        return (self.attrs.get("class") or "").split()


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root_dir = Node("#raiz")
        self.current = self.root_dir

    def handle_starttag(self, tag, attrs):
        n = Node(tag, [(k, v or "") for k, v in attrs], self.current)
        self.current.children.append(n)
        if tag not in _VOID:
            self.current = n

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, [(k, v or "") for k, v in attrs], self.current))

    def handle_endtag(self, tag):
        p = self.current
        while p is not None and p.tag != tag:
            p = p.parent
        if p is not None and p is not self.root_dir:
            self.current = p.parent

    def handle_data(self, data):
        self.current.children.append(data)


def parse_dom(html_text):
    c = _TreeBuilder()
    c.feed(html_text)
    c.close()
    return c.root_dir


def walk(root_dir):
    stack = [root_dir]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(f for f in reversed(n.children) if isinstance(f, Node))


def _node_matches(n, tag=None, css_class=None, id_=None, contains=None):
    if tag and n.tag != tag:
        return False
    if id_ and n.attrs.get("id") != id_:
        return False
    if css_class and css_class not in n.classes():
        return False
    if contains and not any(contains in c for c in n.classes()):
        return False
    return True


def find_node(root_dir, **kw):
    for n in walk(root_dir):
        if n is not root_dir and _node_matches(n, **kw):
            return n
    return None


def find_all_nodes(root_dir, **kw):
    return [n for n in walk(root_dir) if n is not root_dir and _node_matches(n, **kw)]


def node_text(node):
    parts_list = []
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, str):
            parts_list.append(n)
            continue
        if n.tag in _IGNORED_TAGS and n is not node:
            continue
        stack.extend(reversed(n.children))
    return re.sub(r"\s+", " ", "".join(parts_list)).strip()


def _meta(root_dir, **attrs):
    for n in walk(root_dir):
        if n.tag == "meta" and all(n.attrs.get(k) == v for k, v in attrs.items()):
            return n.attrs.get("content", "")
    return ""


def _link_rel(root_dir, rel):
    for n in walk(root_dir):
        if n.tag == "link" and n.attrs.get("rel") == rel:
            return n.attrs.get("href", "")
    return ""


def _check_challenge(html_text, ctrl=None):
    sample = html_text[:6000]
    if re.search(r"<title>\s*(Just a moment|Attention Required|Um momento)", sample, re.I) or "cf-chl" in sample:
        if ctrl is not None:
            ctrl.activate_block("desafio_verificacao", 403, "Página de verificação detectada (HTTP 200)")
        raise core.SiteBlockedError("O site apresentou uma página de verificação. A operação foi interrompida sem tentar contorná-la.")


def _utc_timestamp():
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- #
# Mapa da obra (página /story/SLUG/)
# --------------------------------------------------------------------------- #
def normalize_link(link):
    link = str(link).strip()
    p = urlparse(link)
    if p.scheme not in ("http", "https") or p.netloc.lower() not in HOSTS:
        raise ValueError("Cole um link válido de uma obra em illusia.com.br.")
    parts_list = [x for x in p.path.split("/") if x]
    if len(parts_list) < 2 or parts_list[0] != "story":
        raise ValueError("O link precisa apontar para /story/SLUG/ (página da obra ou de um capítulo).")
    slug = parts_list[1]
    return f"{SITE}/story/{slug}/", slug


def _to_int(s):
    d = re.sub(r"\D", "", str(s or ""))
    return int(d) if d else 0


def _iso_from_unix(value_item):
    try:
        return datetime.fromtimestamp(int(value_item), timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def parse_map(html_text, slug=None):
    """Extrai metadados e a lista completa de capítulos da página da obra."""
    root_dir = parse_dom(html_text)
    canon = _link_rel(root_dir, "canonical")
    m = re.search(r"/story/([^/]+)/?$", urlparse(canon).path) if canon else None
    slug = (m.group(1) if m else None) or slug
    if not slug:
        raise RuntimeError("Não consegui identificar o endereço (slug) da obra no HTML.")

    entries = [n for n in find_all_nodes(root_dir, tag="li", css_class="chapter-group__list-item") if n.attrs.get("data-post-id")]
    if not entries:
        raise RuntimeError("Não encontrei a lista de capítulos no HTML. O formato da página pode ter mudado.")

    story_id = ""
    for n in walk(root_dir):
        for c in n.classes():
            mm = re.fullmatch(r"_story-(\d+)", c)
            if mm:
                story_id = mm.group(1)
                break
        if story_id:
            break
    if not story_id:
        story_id = _to_int(urlparse(_link_rel(root_dir, "shortlink")).query.replace("p=", "")) or ""
    if not story_id:
        raise RuntimeError("Não consegui identificar o ID da obra no HTML.")

    caps, seen_items = [], set()
    for li in entries:
        a = find_node(li, tag="a", css_class="chapter-group__list-item-link")
        if a is None or not a.attrs.get("href"):
            continue
        title_text = node_text(a)
        marker_node = find_node(li, css_class="illusia-ch-marker__num")
        number_text = node_text(marker_node) if marker_node is not None else ""
        if not re.fullmatch(r"\d+(\.\d+)?", number_text):
            mn = re.search(r"Cap[ií]tulo\s+(\d+(?:\.\d+)?)", title_text, re.I)
            number_text = mn.group(1) if mn else ""
        if not number_text:
            continue
        chapter_num = core.number_key(number_text)
        pid = str(li.attrs["data-post-id"])
        if chapter_num in seen_items or pid in {c["id"] for c in caps[-3:]}:
            continue
        seen_items.add(chapter_num)
        tm = find_node(li, tag="time")
        words_node = find_node(li, css_class="chapter-group__list-item-words")
        caps.append({"id": pid, "numero": chapter_num, "titulo": title_text, "url": a.attrs["href"],
                     "data": _iso_from_unix(tm.attrs.get("datetime")) if tm is not None else None,
                     "palavras": _to_int(node_text(words_node)) if words_node is not None else 0, "idioma": "pt-BR"})
    if not caps:
        raise RuntimeError("A lista de capítulos veio vazia.")
    caps.sort(key=lambda c: float(c["numero"]))

    h1 = find_node(root_dir, css_class="illusia-single-story__title")
    work_title = node_text(h1) if h1 is not None else ""
    if not work_title:
        t = find_node(root_dir, tag="title")
        work_title = re.sub(r"\s*[–-]\s*Illusia\s*$", "", node_text(t)) if t is not None else slug
    cred1 = find_node(root_dir, css_class="illusia-single-story__credits-primary")
    cred2 = find_node(root_dir, css_class="illusia-single-story__credits-secondary")
    status = find_node(root_dir, css_class="story__status")
    desc = find_node(root_dir, css_class="illusia-single-story__description")
    summary = "\n\n".join(t for t in (node_text(p) for p in find_all_nodes(desc, tag="p")) if t) if desc is not None else ""
    genres = [node_text(a) for a in find_all_nodes(root_dir, tag="a", contains="tag-pill") if "_taxonomy-genre" in a.classes()]
    origin_country = [node_text(a) for a in find_all_nodes(root_dir, tag="a", contains="tag-pill") if "_taxonomy-fandom" in a.classes()]
    year = None
    if caps[0].get("data"):
        year = caps[0]["data"][:4]

    notice = None
    last = float(caps[-1]["numero"])
    if last > len(caps) * 1.05 + 5:
        notice = (f"A lista tem {len(caps)} capítulos, mas o último é o {caps[-1]['numero']}. "
                 "A página pode ter vindo parcial; confira antes de baixar tudo.")

    return {
        "id": str(story_id), "slug": slug, "nome": work_title or slug, "url": f"{SITE}/story/{slug}",
        "capitulos": caps, "aviso": notice,
        "fonte": SOURCE_KEY, "content_type": "novel", "idioma_padrao": "pt-BR", "baixar_comentarios": False,
        "metadados": {
            "provider": "illusia", "provider_id": str(story_id), "title": work_title,
            "description": summary, "cover_url": _meta(root_dir, property="og:image"),
            "genres": genres, "year": year, "chapters": len(caps),
            "author": (node_text(find_node(cred1, tag="a")) if cred1 is not None and find_node(cred1, tag="a") is not None else ""),
            "artist": "", "source_url": f"{SITE}/story/{slug}/", "content_type": "novel",
            "category": "web_novel", "default_language": "pt-BR",
            "format": "Web novel", "country": origin_country[0] if origin_country else "",
            "translator": (node_text(find_node(cred2, tag="a")) if cred2 is not None and find_node(cred2, tag="a") is not None else ""),
            "status": re.sub(r"\s+", " ", node_text(status)) if status is not None else "",
        },
    }


def _browser_html(url):
    """Lê uma página pelo Edge Playwright visível, sem contornar recusas."""
    if core.sync_playwright is None:
        raise RuntimeError("Playwright não está instalado para a fonte Illusia.")
    manager=core.sync_playwright(); browser=None
    try:
        pw=manager.start(); browser=pw.chromium.launch(channel="msedge",headless=False)
        page=browser.new_page(user_agent=getattr(core,"UA",None))
        response=page.goto(url,wait_until="domcontentloaded",timeout=core.CONFIG["timeouts"]["browser_navigation_ms"])
        status=response.status if response else None
        if status in (403,429,503):
            raise RuntimeError(f"HTTP {status}: a fonte recusou o acesso pelo navegador; nenhuma tentativa de contorno será feita.")
        if status and status>=400: raise RuntimeError(f"HTTP {status}: página não disponível.")
        body=page.content(); _check_challenge(body,controller())
        return body
    finally:
        if browser is not None: browser.close()
        try: manager.stop()
        except Exception: pass


def _is_recoverable(exc):
    msg=str(exc).casefold()
    return not any(x in msg for x in ("http 403","http 429","http 503","persistentblockerror","siteblockederror","captcha","challenge","idade mínima","age verification"))


def get_map(link, engine="native", fallback_playwright=True):
    """Obtém mapa pelo mecanismo configurado; navegador é fallback em falhas recuperáveis."""
    url, slug = normalize_link(link)
    ctrl = controller()
    if engine == "playwright":
        return parse_map(_browser_html(url), slug)
    ctrl.ensure_allowed()
    try:
        r = ctrl.execute_with_retry(
            "mapa_da_obra_illusia",
            lambda: core.requests.get(url, headers=core.HEADERS, timeout=core.CONFIG["timeouts"]["http_seconds"]),
            retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS)
        if r.status_code in (403,429,503):
            ctrl.activate_block("mapa_da_obra_illusia",r.status_code,"A fonte recusou a leitura do mapa.")
            raise RuntimeError(f"HTTP {r.status_code}: acesso recusado.")
        r.raise_for_status()
        body = r.content.decode("utf-8", "replace")
        _check_challenge(body, ctrl)
        return parse_map(body, slug)
    except Exception as exc:
        if not fallback_playwright or not _is_recoverable(exc): raise
        return parse_map(_browser_html(url), slug)


# --------------------------------------------------------------------------- #
# Capítulo: extração e sanitização do texto
# --------------------------------------------------------------------------- #
_INLINE = {"em": "em", "i": "em", "strong": "strong", "b": "strong", "u": "u", "s": "s",
           "del": "s", "strike": "s", "sub": "sub"}
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _note_number(node):
    a = find_node(node, tag="a")
    href = a.attrs.get("href", "") if a is not None else ""
    m = re.search(r"fn-(\d+)", href)
    if m:
        return int(m.group(1))
    return _to_int(node_text(node)) or None


def _inline(node, output_parts):
    for f in node.children:
        if isinstance(f, str):
            output_parts.append(_html.escape(f, quote=False))
            continue
        t = f.tag
        if t in _IGNORED_TAGS:
            continue
        if t == "br":
            output_parts.append("<br>")
        elif t == "sup" and ("illusia-fn-sup" in f.classes() or find_node(f, css_class="illusia-fn-ref") is not None):
            n = _note_number(f)
            if n:
                output_parts.append(f'<sup data-fn="{n}">{n}</sup>')
        elif t in _INLINE:
            tag = _INLINE[t]
            output_parts.append(f"<{tag}>")
            _inline(f, output_parts)
            output_parts.append(f"</{tag}>")
        else:
            _inline(f, output_parts)


def inline_html(node):
    s = []
    _inline(node, s)
    out = re.sub(r"\s+", " ", "".join(s)).strip()
    out = re.sub(r"<(em|strong|u|s|sub)>\s*</\1>", "", out)
    return re.sub(r"\s*<br>\s*$", "", out)


def _plain_text(h):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", "", h))).strip()


def _blocks(node, output_parts):
    for f in node.children:
        if isinstance(f, str):
            continue
        t = f.tag
        cls = f.classes()
        if t in _IGNORED_TAGS or t == "aside" or any(c.startswith("illusia-fn") for c in cls):
            continue
        if t == "p":
            h = inline_html(f)
            if _plain_text(h) or "<br>" in h:
                output_parts.append({"t": "p", "h": h})
        elif t in _HEADING_TAGS:
            h = inline_html(f)
            if _plain_text(h):
                output_parts.append({"t": "h", "h": h})
        elif t == "hr":
            output_parts.append({"t": "hr"})
        elif t == "blockquote":
            ps = find_all_nodes(f, tag="p")
            for p in (ps or [f]):
                h = inline_html(p)
                if _plain_text(h):
                    output_parts.append({"t": "q", "h": h})
        elif t in ("ul", "ol"):
            for i, li in enumerate(find_all_nodes(f, tag="li"), 1):
                h = inline_html(li)
                if _plain_text(h):
                    output_parts.append({"t": "p", "h": (f"{i}. " if t == "ol" else "• ") + h})
        elif t in ("div", "section", "article", "figure", "center", "main"):
            _blocks(f, output_parts)
        else:
            h = inline_html(f)
            if _plain_text(h):
                output_parts.append({"t": "p", "h": h})


def parse_chapter(html_text, url=None):
    """Extrai título, texto e notas de rodapé de uma página de capítulo."""
    root_dir = parse_dom(html_text)
    sec = find_node(root_dir, tag="section", id_="chapter-content") or find_node(root_dir, id_="chapter-content")
    if sec is None:
        raise RuntimeError("Não encontrei o texto do capítulo (#chapter-content). O formato da página pode ter mudado.")
    block_list = []
    _blocks(sec, block_list)
    note_list = []
    for li in find_all_nodes(sec, tag="li", contains="illusia-fn-item"):
        m = re.search(r"fn-(\d+)", li.attrs.get("id", ""))
        c = find_node(li, css_class="illusia-fn-content")
        h = inline_html(c if c is not None else li)
        if _plain_text(h):
            note_list.append({"n": int(m.group(1)) if m else len(note_list) + 1, "h": h})
    if not block_list:
        raise RuntimeError("O capítulo veio sem parágrafos de texto.")

    h1 = find_node(root_dir, css_class="chapter__title")
    title_text = node_text(h1) if h1 is not None else ""
    if not title_text:
        t = find_node(root_dir, tag="title")
        title_text = re.sub(r"\s*[–-]\s*Illusia\s*$", "", node_text(t)) if t is not None else ""
    c1 = find_node(root_dir, css_class="chapter__credits-primary")
    c2 = find_node(root_dir, css_class="chapter__credits-secondary")
    comments_element = find_node(root_dir, id_="comments")
    html_tag = next((n for n in root_dir.children if isinstance(n, Node) and n.tag == "html"), None)
    language_code = (html_tag.attrs.get("lang") if html_tag is not None else "") or "pt-BR"
    plan = " ".join(_plain_text(b.get("h", "")) for b in block_list)
    return {
        "titulo": title_text, "autor": node_text(find_node(c1, tag="a")) if c1 is not None and find_node(c1, tag="a") is not None else "",
        "tradutor": node_text(find_node(c2, tag="a")) if c2 is not None and find_node(c2, tag="a") is not None else "",
        "idioma": "pt-BR" if language_code.lower().replace("_", "-") in ("pt-br", "pt") else language_code,
        "post_id": (comments_element.attrs.get("data-post-id") if comments_element is not None else "") or "",
        "url_origem": _meta(root_dir, property="og:url") or url or "",
        "blocos": block_list, "notas": note_list, "palavras": len(re.findall(r"\w+", plan)),
    }


# --------------------------------------------------------------------------- #
# Comentários (página renderizada; heurístico, ver README)
# --------------------------------------------------------------------------- #
def _comment_id(n):
    m = re.fullmatch(r"(?:div-)?comment-(\d+)", n.attrs.get("id", ""))
    return m.group(1) if m else None


def _own_nodes(node, node_set):
    stack = list(reversed([f for f in node.children if isinstance(f, Node)]))
    while stack:
        n = stack.pop()
        if id(n) in node_set:
            continue
        yield n
        stack.extend(reversed([f for f in n.children if isinstance(f, Node)]))


def _first_with(nodes, patterns, excluded=("avatar",)):
    for p in patterns:
        for n in nodes:
            if any(p in c.lower() and not any(x in c.lower() for x in excluded) for c in n.classes()):
                t = node_text(n)
                if t:
                    return n, t
    return None, ""


def parse_comments(html_text, limit=2000):
    """Interpreta o HTML renderizado de #comments. Devolve (lista_aninhada, total)."""
    root_dir = parse_dom(html_text)
    container = find_node(root_dir, id_="comments") or root_dir
    candidate_list = [n for n in walk(container) if _comment_id(n)]
    tasks_by_id = {}
    for n in candidate_list:  # prefere o elemento mais externo de cada comentário
        cid = _comment_id(n)
        if cid not in tasks_by_id:
            tasks_by_id[cid] = n
    nodes = {cid: n for cid, n in tasks_by_id.items()}
    id_set = {id(n) for n in nodes.values()}
    order_index = list(nodes)[:limit]
    entries = {}
    for cid in order_index:
        n = nodes[cid]
        own = list(_own_nodes(n, id_set))
        _, author = _first_with(own, ["comment__author", "comment-author", "author-name", "author"])
        tm = next((x for x in own if x.tag == "time"), None)
        data = None
        if tm is not None:
            dt = tm.attrs.get("datetime", "")
            data = _iso_from_unix(dt) if dt.isdigit() else (dt or node_text(tm))
        if not data:
            _, data = _first_with(own, ["date", "time"])
        body, _ = _first_with(own, ["comment__content", "comment-content", "comment__body", "comment-body", "comment-text", "content"])
        paragraphs = []
        if body is not None:
            ps = [x for x in _own_nodes(body, id_set) if x.tag == "p"]
            paragraphs = [node_text(p) for p in ps if node_text(p)] or ([node_text(body)] if node_text(body) else [])
        else:
            paragraphs = [node_text(x) for x in own if x.tag == "p" and node_text(x)]
        likes_no, likes_txt = _first_with(own, ["like"])
        spoiler = any("spoiler" in c.lower() for x in ([body] if body is not None else []) + (list(_own_nodes(body, id_set)) if body is not None else []) for c in x.classes())
        entries[cid] = {"id": cid, "autor": (author or "Anônimo")[:120], "data": data or None,
                      "texto": [p[:6000] for p in paragraphs][:80], "spoiler": bool(spoiler),
                      "likes": _to_int(likes_txt) if likes_txt and _to_int(likes_txt) < 10**7 else None,
                      "respostas": []}
    roots = []
    for cid in order_index:
        parent = nodes[cid].parent
        pid = None
        while parent is not None:
            if id(parent) in id_set:
                pid = next((k for k in order_index if nodes[k] is parent), None)
                break
            parent = parent.parent
        (entries[pid]["respostas"] if pid in entries else roots).append(entries[cid])
    return [c for c in roots if c["texto"]], len([c for c in entries.values() if c["texto"]])


# --------------------------------------------------------------------------- #
# Armazenamento local
# --------------------------------------------------------------------------- #
def _write_json_atomic(path, data):
    storage.write_json(path, data)


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _last_manifest_hash(folder_path, file=TEXT_FILE):
    mf = Path(folder_path) / "manifesto.jsonl"
    last = None
    if mf.is_file():
        for row in mf.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                reg = json.loads(row)
            except ValueError:
                continue
            if reg.get("arquivo") == file:
                last = reg.get("sha256")
    return last


def validate_text(folder_path):
    """(ok, motivo). Confere JSON, blocos e SHA-256 do manifesto quando existir."""
    file_path = Path(folder_path) / TEXT_FILE
    if not file_path.is_file() or file_path.stat().st_size < 20:
        return False, "texto.json ausente"
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "texto.json ilegível"
    if not isinstance(data, dict) or not data.get("blocos"):
        return False, "texto.json sem conteúdo"
    expected = _last_manifest_hash(folder_path)
    if expected and expected != _sha(file_path):
        return False, "hash divergente do manifesto"
    return True, ""


def read_text_content(folder_path):
    file_path = Path(folder_path) / TEXT_FILE
    return json.loads(file_path.read_text(encoding="utf-8"))


def read_comments(folder_path):
    file_path = Path(folder_path) / COMMENTS_FILE
    if not file_path.is_file():
        return None
    return json.loads(file_path.read_text(encoding="utf-8"))


def save_text(folder_path, cap, parsed, method_name):
    folder_path = Path(folder_path)
    folder_path.mkdir(parents=True, exist_ok=True)
    data = {
        "versao": 1, "fonte": SOURCE_KEY, "numero": cap["numero"], "id": str(cap["id"]),
        "titulo": cap.get("titulo") or parsed.get("titulo") or f"Capítulo {cap['numero']}",
        "titulo_pagina": parsed.get("titulo"), "autor": parsed.get("autor"), "tradutor": parsed.get("tradutor"),
        "idioma": parsed.get("idioma") or "pt-BR", "url_origem": cap.get("url") or parsed.get("url_origem"),
        "palavras": parsed["palavras"], "coletado_em_utc": _utc_timestamp(),
        "blocos": parsed["blocos"], "notas": parsed["notas"],
    }
    file_path = folder_path / TEXT_FILE
    _write_json_atomic(file_path, data)
    reg = {"arquivo": TEXT_FILE, "url_origem": data["url_origem"], "bytes": file_path.stat().st_size,
           "sha256": _sha(file_path), "coletado_em_utc": data["coletado_em_utc"], "metodo_coleta": method_name}
    with (folder_path / "manifesto.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    (folder_path / ".ok").touch()
    return data


def save_comments(folder_path, post_id, rendered_html):
    folder_path = Path(folder_path)
    entry_list, total = parse_comments(rendered_html)
    notice = None
    if total == 0:
        raw_html = node_text(parse_dom(rendered_html))
        if len(raw_html) > 400:
            (folder_path / RAW_COMMENTS_FILE).write_text(rendered_html[:2_000_000], encoding="utf-8")
            notice = "estrutura de comentários não reconhecida; HTML salvo em comentarios_raw.html para análise"
    _write_json_atomic(folder_path / COMMENTS_FILE, {"versao": 1, "fonte": SOURCE_KEY, "post_id": post_id,
                                            "coletado_em_utc": _utc_timestamp(), "total": total,
                                            "aviso": notice, "comentarios": entry_list})
    return total, notice


# --------------------------------------------------------------------------- #
# Integridade (versão em texto das verificações do gerenciador)
# --------------------------------------------------------------------------- #
def verify_work(work, detailed=True):
    root_dir = core.work_root(work)
    complete_list = incomplete = without_data = 0
    for c in core.load_chapters(work):
        n = core.number_key(c["numero"])
        folder_path = root_dir / core.chapter_folder_name(n)
        ok, reason_text = validate_text(folder_path)
        if ok and (folder_path / ".ok").exists():
            complete_list += 1
        elif not (folder_path / TEXT_FILE).exists():
            incomplete += 1
            if detailed:
                print(f"  Cap. {n}: sem texto local")
        else:
            incomplete += 1
            if detailed:
                print(f"  Cap. {n}: {reason_text or 'sem marcador .ok'}")
    print(f"Obra: {work['nome']} | Completos: {complete_list} | Incompletos: {incomplete}")
    return complete_list, incomplete, without_data


def reconcile_work(work, apply=False):
    """Devolve [(numero, {'faltantes_ou_invalidos': [...]}, erro)] no formato esperado pela interface."""
    root_dir = core.work_root(work)
    outcome = []
    for c in core.load_chapters(work):
        n = core.number_key(c["numero"])
        folder_path = root_dir / core.chapter_folder_name(n)
        if not folder_path.is_dir():
            continue
        ok, reason_text = validate_text(folder_path)
        has_ok = (folder_path / ".ok").exists()
        problem_list = []
        try:
            if (folder_path / TEXT_FILE).exists() and not ok:
                problem_list.append(reason_text)
                if apply:
                    core._move_to_quarantine(folder_path / TEXT_FILE, folder_path)
                    (folder_path / ".ok").unlink(missing_ok=True)
            elif ok and not has_ok and apply:
                (folder_path / ".ok").touch()
            elif has_ok and not (folder_path / TEXT_FILE).exists():
                problem_list.append(".ok sem texto")
                if apply:
                    (folder_path / ".ok").unlink(missing_ok=True)
            for tmp in folder_path.glob("*.part"):
                problem_list.append(f"temporário {tmp.name}")
                if apply:
                    core._move_to_quarantine(tmp, folder_path)
            outcome.append((n, {"faltantes_ou_invalidos": problem_list}, None))
        except Exception as e:  # relatório por capítulo, sem interromper a obra
            outcome.append((n, None, str(e)))
    return outcome


# --------------------------------------------------------------------------- #
# Download
# --------------------------------------------------------------------------- #
def _fetch_http(ctrl, url):
    r = ctrl.execute_with_retry(
        "capitulo_novel", lambda: core.requests.get(url, headers=core.HEADERS, timeout=core.CONFIG["timeouts"]["http_seconds"]),
        retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS)
    if r.status_code in (403, 429, 503):
        ctrl.activate_block("capitulo_novel", r.status_code, "A fonte recusou o acesso ao capítulo.")
        raise RuntimeError(f"HTTP {r.status_code}: acesso recusado.")
    if r.status_code in (404, 410):
        raise RuntimeError(f"HTTP {r.status_code}: capítulo não encontrado na fonte.")
    r.raise_for_status()
    body = r.content.decode("utf-8", "replace")
    _check_challenge(body, ctrl)
    return body


def _fetch_browser(page, ctrl, url, wait_ms):
    """Uma navegação: devolve (HTML bruto do servidor, HTML renderizado de #comments ou None)."""
    resp = ctrl.execute_with_retry(
        "capitulo_novel_navegador",
        lambda: page.goto(url, wait_until="domcontentloaded", timeout=core.CONFIG["timeouts"]["browser_navigation_ms"]),
        retryable_exceptions=core.RETRYABLE_NETWORK_ERRORS)
    if resp is None or resp.status != 200:
        raise RuntimeError(f"HTTP {resp.status if resp else 'sem resposta'}; download interrompido sem contornar bloqueios.")
    # No modo navegador, a fonte dos dados é o DOM efetivamente carregado.
    raw_html = page.content()
    _check_challenge(raw_html, ctrl)
    comments_element = None
    try:
        page.wait_for_selector("#comments", timeout=wait_ms)
        # o tema carrega os comentários só quando a seção entra na tela
        page.evaluate("() => { const c = document.querySelector('#comments'); if (c) c.scrollIntoView({block: 'center'}); }")
        page.wait_for_function(
            "() => { const c = document.querySelector('#comments'); return !!c && !c.querySelector('.comments-skeleton'); }",
            timeout=wait_ms)
        comments_element = page.eval_on_selector("#comments", "e => e.outerHTML")
    except core.PlaywrightTimeoutError:
        comments_element = None
    return raw_html, comments_element


def download_work(work, interval=None, engine="native", fallback_playwright=True):
    """Baixa capítulos usando o mecanismo selecionado, com fallback recuperável."""
    core.CANCEL_DOWNLOAD.clear()
    cfg, ctrl, budget_info = config(), controller(), budget()
    caps = core.filter_chapter_range(core.load_chapters(work), interval)
    root_dir = core.work_root(work)
    if not caps:
        print("Nenhum capítulo encontrado no intervalo informado.")
        return {"status": "failed", "reason": "empty_interval", "chapters": 0}
    wants_comments = bool(work.get("baixar_comentarios"))
    if (engine == "playwright" or wants_comments or fallback_playwright) and core.sync_playwright is None:
        if engine == "playwright":
            return {"status":"failed","reason":"playwright_unavailable","chapters":0}
        print("AVISO: Playwright não instalado; fallback/comentários indisponíveis.")
        wants_comments = False
        fallback_playwright = False
    use_browser = engine == "playwright"
    work_id = str(work.get("id", work.get("slug", "obra")))
    print(f"\nObra: {work['nome']} (Illusia) | comentários: {'sim' if wants_comments else 'não'} | {len(caps)} capítulo(s) no intervalo")
    core.log_event("info", "download_session_started", "Sessão de download iniciada", work_id=work_id,
                work_name=work.get("nome"), operation="download_novel")

    manager = pw = browser = page = None
    processed = error_list = texts = comments = 0
    stop_reason = "completed"
    try:
        for pos, c in enumerate(caps, 1):
            if core.checkpoint():
                stop_reason = "cancelled"
                break
            n = core.number_key(c["numero"])
            folder_path = root_dir / core.chapter_folder_name(n)
            folder_path.mkdir(parents=True, exist_ok=True)
            text_ok = (folder_path / ".ok").exists() and validate_text(folder_path)[0]
            comments_ok = (folder_path / COMMENTS_FILE).exists()
            if text_ok and (not wants_comments or comments_ok):
                continue
            if c.get("removido_na_fonte") and not text_ok:
                print(f"  Capítulo {n} não existe mais na fonte; arquivos locais mantidos.")
                continue
            if (folder_path / ".ok").exists() and not text_ok:
                (folder_path / ".ok").unlink(missing_ok=True)
            try:
                b = budget_info.reserve(work_id, c["id"])
            except (core.DailyLimitReached, core.RollingWindowLimitReached) as e:
                print(f"\nLIMITE: {e}")
                stop_reason = "paused_limit"
                break
            print(f"[{pos}/{len(caps)}] Capítulo {n} — {'texto + comentários' if wants_comments else 'texto'} "
                  f"(dia: {b['used']}/{b['limit']} | {b['window_hours']:g}h: {b['window_used']}/{b['window_limit']})")
            core.log_event("info", "chapter_started", "Processamento do capítulo iniciado", work_id=work_id,
                        work_name=work.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n))
            try:
                url = c.get("url") or ""
                if urlparse(url).netloc.lower() not in HOSTS:
                    raise RuntimeError("URL do capítulo fora do domínio esperado; ignorado.")
                with_html = None
                if use_browser:
                    if page is None:
                        manager = core.sync_playwright()
                        pw = manager.start()
                        browser = pw.chromium.launch(channel="msedge", headless=False)
                        page = browser.new_page()
                    raw_html, with_html = _fetch_browser(page, ctrl, url, cfg["comments_wait_ms"] if wants_comments else 1000)
                    method_name = "Playwright/Microsoft Edge"
                else:
                    try:
                        raw_html = _fetch_http(ctrl, url) if not text_ok else None
                        with_html = raw_html if wants_comments else None
                        method_name = "requests"
                    except Exception as native_exc:
                        if not fallback_playwright or not _is_recoverable(native_exc):
                            raise
                        if page is None:
                            manager = core.sync_playwright(); pw = manager.start()
                            browser = pw.chromium.launch(channel="msedge", headless=False); page = browser.new_page()
                        raw_html, with_html = _fetch_browser(page, ctrl, url, 1000)
                        method_name = "Playwright/Microsoft Edge (fallback)"
                post_id = ""
                if not text_ok:
                    try:
                        parsed = parse_chapter(raw_html, url)
                    except Exception as parse_exc:
                        if engine != "native" or not fallback_playwright or not _is_recoverable(parse_exc):
                            raise
                        if page is None:
                            manager = core.sync_playwright(); pw = manager.start()
                            browser = pw.chromium.launch(channel="msedge", headless=False); page = browser.new_page()
                        raw_html, with_html = _fetch_browser(page, ctrl, url, cfg["comments_wait_ms"] if wants_comments else 1000)
                        method_name = "Playwright/Microsoft Edge (fallback de extração)"
                        parsed = parse_chapter(raw_html, url)
                    post_id = parsed.get("post_id") or str(c["id"])
                    data = save_text(folder_path, c, parsed, method_name)
                    texts += 1
                    print(f"  TEXTO SALVO: {data['palavras']} palavras, {len(data['notas'])} nota(s).")
                    core.log_event("info", "chapter_completed", "Capítulo concluído", work_id=work_id,
                                work_name=work.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n),
                                pages_total=1, pages_downloaded=1)
                if wants_comments:
                    if wants_comments and with_html:
                        total, notice = save_comments(folder_path, post_id or str(c["id"]), with_html)
                        comments += 1
                        print(f"  COMENTÁRIOS: {total}" + (f" — {notice}" if notice else ""))
                    elif wants_comments:
                        print("  Comentários não carregaram a tempo; o texto foi mantido. Rode o capítulo de novo para tentar outra vez.")
                processed += 1
            except Exception as e:
                error_list += 1
                print(f"  ERRO: {e}")
                core.log_event("error", "chapter_failed", "Falha no processamento do capítulo", work_id=work_id,
                            work_name=work.get("nome"), chapter_id=str(c.get("id", "")), chapter_number=str(n),
                            error_type=type(e).__name__)
                with (root_dir / "falhas.txt").open("a", encoding="utf-8") as f:
                    f.write(f"Capítulo {n}: {e}\n")
                msg = str(e)
                if isinstance(e, (core.SiteBlockedError, core.PersistentBlockError)) or any(k in msg for k in ("HTTP 403", "HTTP 429", "HTTP 503")):
                    print("\nAcesso recusado ou bloqueio persistente. O download foi encerrado para não gerar novas requisições.")
                    stop_reason = "blocked"
                    break
        print(f"\nSessão encerrada. Capítulos tentados: {processed}; textos salvos: {texts}; "
              f"comentários coletados: {comments}; falhas: {error_list}.")
        core.log_event("info", "download_session_finished", "Sessão de download encerrada", work_id=work_id,
                    work_name=work.get("nome"), operation="download_novel", attempt=processed,
                    error_type="none" if error_list == 0 else "chapter_errors")
        status = stop_reason if stop_reason != "completed" else ("failed" if error_list else "completed")
        return {"status": status, "chapters": processed, "errors": error_list, "texts_saved": texts,
                "comments_saved": comments, "pages_downloaded": texts}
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
    found={}  # junta os links do mesmo card (imagem + título) antes de decidir buscar detalhes
    for item in links:
        url=urljoin(base,item.get("url") or "")
        parsed=urlparse(url); parts=[x for x in parsed.path.split("/") if x]
        if parsed.hostname not in HOSTS or len(parts)<2 or parts[0]!="story": continue
        card=found.setdefault(parts[1],{"title":"","cover":""})
        for key in ("text","title","alt"):
            card["title"]=card["title"] or _clean_catalog_title(item.get(key))
        card["cover"]=card["cover"] or item.get("image") or ""
    out=[]
    for slug,card in found.items():
        canonical=f"https://illusia.com.br/story/{slug}/"
        title=card["title"]; cover=card["cover"]; description=""; age=False
        if not title or not cover:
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


def create_adapter(context=None):
    """Cria o adaptador do Illusia. O núcleo já é importado por este módulo; `context`
    existe para manter a mesma assinatura dos demais adaptadores."""
    module = sys.modules[__name__]

    def metadata(work, engine="native", fallback_playwright=True):
        return get_map(str((work or {}).get("url") or ""), engine=engine,
                          fallback_playwright=fallback_playwright)["metadados"]

    return SourceAdapter(
        source_id=SOURCE_KEY, display_name="Illusia", content_kind="text",
        supports_comments=True, _module=module, base_url=SITE, image_hosts=("illusia.com.br", "www.illusia.com.br"),
        _controller_getter=controller, _budget_getter=budget,
        _url_detector=is_illusia_link, _work_detector=is_illusia_work,
        _map_getter=get_map,
        _download=lambda work, interval, **kw: download_work(work, interval=interval, **kw),
        _verify=lambda work, detailed=True: verify_work(work, detailed=detailed),
        _reconcile=lambda work, apply=False: reconcile_work(work, apply=apply),
        text_filename=TEXT_FILE, comments_filename=COMMENTS_FILE,
        _search_catalog=lambda query, **kw: _search_illusia(module, query, **kw),
        _metadata_getter=metadata)
