#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Interface web local do Μνήμη (somente 127.0.0.1).

Reaproveita mneme/core/engine.py sem alterá-lo: mesmos limites de consumo,
mesmo bloqueio persistente e mesma validação de imagens. Não contorna bloqueios.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import hashlib
import hmac
import io
import sys
import html
import json
import re
import secrets
import uuid
import threading
import time
import shutil
import signal
import webbrowser
import urllib.request
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from mneme.core import storage
from mneme.core import trash
from mneme.core.events import Events
from mneme.tools.backup import snapshot_state
from mneme.core import layout
layout.prepare_layout()
from mneme.core import engine as core
from mneme.core import task_queue as q
from mneme.sources.adapters import illusia
from mneme.sources import build_registry
from mneme.core import download_control
from mneme.sources.manager import SourceManager
from mneme.sources.discovery import inspect_source
from mneme.sources.catalog import group_candidates, normalize_title

SOURCE_REGISTRY = build_registry(core)
PLUGIN_LOAD_REPORT = SOURCE_REGISTRY.load_report
SOURCE_MANAGER = SourceManager(core.ROOT / "fontes_registry.json", core.ROOT / "backups" / "fontes")
# Todo adaptador instalado em sources/adapters aparece cadastrado e pronto para usar.
SOURCE_MANAGER.sync_adapters([
    {"id": a.source_id, "name": a.display_name, "base_url": a.base_url, "language": a.language,
     "adapter_id": a.source_id, "status": "ready",
     "capabilities": ["catalog", "chapters", "text" if a.content_kind == "text" else "images", "download"]}
    for a in SOURCE_REGISTRY.all() if a.base_url])
BASE = Path(__file__).resolve().parents[2]
HTML = Path(__file__).resolve().parent / "static" / "index.html"
LOGO = BASE / "mneme-logo.png"
FAVICON = HTML.parent / "favicon.png"
STATIC_ROOT = HTML.parent
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
STATIC_RE = re.compile(r"^[a-z0-9_-]+\.(css|js)$")
COVERS = core.ROOT / "covers"
QUEUE_FILE = Path(getattr(core, "QUEUE_PATH", BASE / "fila_tarefas.json"))
TOKEN = secrets.token_urlsafe(24)
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".avif": "image/avif", ".gif": "image/gif"}
CHAPTER_RE = re.compile(r"^\d{3}(_\d+)?$")
IMAGE_RE = re.compile(r"^\d{4}\.(jpg|jpeg|png|webp|avif|gif)$", re.I)
# CDNs de metadados compartilhados (não pertencem a uma fonte específica).
SHARED_IMAGE_HOSTS = ("s4.anilist.co", "s3.anilist.co", "cdn.myanimelist.net")

def _allowed_image_hosts():
    """Hosts aprovados por adaptadores carregados + CDNs compartilhados."""
    return set(SHARED_IMAGE_HOSTS) | set(SOURCE_REGISTRY.image_hosts)

def _build_csp():
    # Capas de qualquer fonte aparecem sem erro: imagens HTTPS são liberadas. Scripts e
    # conexões continuam restritos ao próprio app, e o cache local usa só hosts declarados.
    return ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
            "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")

CSP = _build_csp()
WORKS = []
META_FILE = core.ROOT / "mneme_metadados.json"
META_LOCK = threading.Lock()
READ_FILE = core.ROOT / "mneme_leitura.json"
READ_LOCK = threading.Lock()
QUEUE_LOCK = threading.RLock()
QUEUE_WAKE = threading.Event()
QUEUE_THREAD = None
QUEUE_ENABLED = False
# Cliques em "Baixar este capítulo": ids na ordem clicada. Fica só em memória,
# então nada baixa sozinho depois de reiniciar o programa.
PRIORITY = []
JOBS = {}           # fonte -> download em andamento (um por fonte, fontes diferentes em paralelo)
LAST = {}           # fonte -> último download terminado, para o log continuar visível
HELD = set()        # fontes que pararam por limite, bloqueio ou cancelamento
WAITING_STATUSES = {"pending", "interrupted", "paused_limit"}

def _atomic_json(path, data):
    storage.write_json(path, data)

def _load_reading():
    return storage.read_json(READ_FILE, {}, dict)

def _save_reading(data): _atomic_json(READ_FILE,data)

def _work_key(work):
    # mneme_id é global; IDs/slug das fontes são locais e podem colidir.
    mneme_id = work.get("mneme_id")
    if mneme_id:
        return "work:" + str(mneme_id).strip().casefold()
    stable = work.get("id") or work.get("slug") or work.get("pasta") or work.get("nome")
    source = str(work.get("fonte") or "lycantoons").strip().casefold()
    return "work:" + source + ":" + str(stable).strip().casefold()

def _reading_key(work): return _work_key(work)

def _reading_for(work):
    with READ_LOCK:
        data=_load_reading(); key=_reading_key(work)
        if key not in data:
            legacy=str(work.get("nome","")).strip().casefold()
            if legacy in data and isinstance(data[legacy],dict):
                data[key]=data.pop(legacy); _save_reading(data)
        item=data.get(key,{})
        if not isinstance(item,dict): item={}
        return {"read":list(item.get("read",[])) if isinstance(item.get("read",[]),list) else [],
                "last_opened":item.get("last_opened"),"last_read":item.get("last_read"),
                "positions":item.get("positions",{}) if isinstance(item.get("positions",{}),dict) else {}}


def _work_ref(work):
    """Identificador da obra na API: não muda quando outra obra é incluída ou excluída."""
    if not work.get("mneme_id"):
        work["mneme_id"] = uuid.uuid4().hex
    return str(work["mneme_id"])

def _meta_key(work):
    return _work_key(work)

def _load_metadata():
    return storage.read_json(META_FILE, {}, dict)

def _save_metadata(data):
    _atomic_json(META_FILE, data)

def _metadata_for(work):
    with META_LOCK:
        data=_load_metadata(); key=_meta_key(work)
        if key not in data:
            legacy=str(work.get("nome","")).strip().casefold()
            if legacy in data and isinstance(data[legacy],dict):
                data[key]=data.pop(legacy); _save_metadata(data)
        return data.get(key,{})

def _clean_text(value):
    """Texto simples preservando parágrafos e quebras de linha (converte <br>/<p> e remove outras tags)."""
    t = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"(?i)<br\s*/?>", "\n", t)
    t = re.sub(r"(?i)</p\s*>", "\n\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    t = "\n".join(re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in t.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _http_json(url, data=None, method="GET", timeout=12):
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Mneme-Local/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read(2_000_000).decode("utf-8"))


def _jikan_search(term):
    """MyAnimeList via Jikan (API pública, sem chave; limite de 3 req/s): novels e light novels."""
    out, seen_items = [], set()
    for i, (kind, category) in enumerate((("novel", "web_novel"), ("lightnovel", "light_novel"))):
        if i: time.sleep(0.5)
        raw = _http_json("https://api.jikan.moe/v4/manga?" + urllib.parse.urlencode({"q": term, "type": kind, "limit": 6}))
        for item in raw.get("data") or []:
            mid = item.get("mal_id")
            if mid in seen_items: continue
            seen_items.add(mid)
            jpg = (item.get("images") or {}).get("jpg") or {}
            since = (((item.get("published") or {}).get("prop") or {}).get("from") or {}).get("year")
            name_list = lambda xs: [str(x.get("name")) for x in (xs or []) if x.get("name")]
            out.append({"provider": "MyAnimeList", "provider_id": mid, "title": item.get("title") or "",
                "title_english": item.get("title_english") or "", "title_native": item.get("title_japanese") or "",
                "description": _clean_text(item.get("synopsis")),
                "cover_url": jpg.get("large_image_url") or jpg.get("image_url") or "", "banner_url": "",
                "genres": name_list(item.get("genres")) + name_list(item.get("themes")), "year": since,
                "chapters": item.get("chapters"), "volumes": item.get("volumes"),
                "format": item.get("type") or "", "country": "", "author": ", ".join(name_list(item.get("authors"))),
                "artist": "", "source_url": item.get("url") or "", "status": item.get("status") or "",
                "content_type": "novel", "category": category})
    return out


def _illusia_meta(work):
    """Metadados da página da obra usando a política configurada para a fonte."""
    adapter = _adapter_for(work)
    if adapter.content_kind != "text": raise ValueError("Esta obra não oferece metadados por extração textual.")
    source_config = SOURCE_MANAGER.get(adapter.source_id) or {}
    m = dict(adapter.get_metadata(work, engine=source_config.get("engine", "native"),
                                     fallback_playwright=source_config.get("fallback_playwright", True)))
    m["provider"] = adapter.display_name
    return [m]


def _anilist_search(term, novels=False):
    query = """query ($search: String!) { Page(perPage: 8) { media(search: $search, type: MANGA, __FMT__sort: [SEARCH_MATCH]) { id title { romaji english native } description(asHtml: false) coverImage { large extraLarge } bannerImage genres startDate { year } chapters volumes format countryOfOrigin siteUrl staff(perPage: 8) { edges { role node { name { full } } } } } } }"""
    query = query.replace("__FMT__", "format: NOVEL, " if novels else "")
    payload = json.dumps({"query": query, "variables": {"search": term}}).encode("utf-8")
    req = urllib.request.Request("https://graphql.anilist.co", data=payload, headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": "Mneme-Local/1.0"}, method="POST")
    with urllib.request.urlopen(req, timeout=12) as response:
        raw = json.loads(response.read(2_000_000).decode("utf-8"))
    media = raw.get("data", {}).get("Page", {}).get("media", [])
    out = []
    for item in media:
        staff = item.get("staff", {}).get("edges", [])
        authors = [x.get("node", {}).get("name", {}).get("full") for x in staff
                   if "story" in str(x.get("role", "")).lower() or "author" in str(x.get("role", "")).lower()]
        artists = [x.get("node", {}).get("name", {}).get("full") for x in staff
                   if "art" in str(x.get("role", "")).lower() or "illustrat" in str(x.get("role", "")).lower()]
        cover = item.get("coverImage", {}) or {}
        out.append({"provider": "AniList", "provider_id": item.get("id"),
            "title": (item.get("title") or {}).get("romaji") or (item.get("title") or {}).get("english") or "",
            "title_english": (item.get("title") or {}).get("english") or "",
            "title_native": (item.get("title") or {}).get("native") or "",
            "description": _clean_text(item.get("description")),
            "cover_url": cover.get("extraLarge") or cover.get("large") or "",
            "banner_url": item.get("bannerImage") or "", "genres": item.get("genres") or [],
            "year": (item.get("startDate") or {}).get("year"), "chapters": item.get("chapters"),
            "volumes": item.get("volumes"), "format": item.get("format") or "",
            "country": item.get("countryOfOrigin") or "", "author": ", ".join(x for x in authors if x),
            "artist": ", ".join(x for x in artists if x), "source_url": item.get("siteUrl") or "",
            **({"content_type": "novel", "category": "light_novel"} if novels else {})})
    return out

def _chapter_languages(chapter, work=None, meta=None):
    raw = chapter.get("idiomas", chapter.get("languages", chapter.get("language",
          chapter.get("lang", chapter.get("idioma", chapter.get("translatedLanguage",
          chapter.get("scanlationLanguage", [])))))))
    if not isinstance(raw, (list, tuple, set)):
        raw = [raw]
    result = []
    for value in raw:
        if isinstance(value, dict):
            value = value.get("code") or value.get("language") or value.get("name") or value.get("lang")
        if not value:
            continue
        key = str(value).strip().lower().replace("_", "-")
        if key in ("pt-br", "ptbr", "brazilian portuguese", "português brasileiro"):
            value = "pt-BR"
        elif key in ("en", "eng", "english", "inglês"):
            value = "en"
        if value not in result:
            result.append(value)
    if not result:
        if meta is None:
            meta = _metadata_for(work) if work else {}
        fallback = meta.get("default_language") or (work or {}).get("idioma_padrao")
        if not fallback and work and "lycantoons.com" in str(work.get("url", "")):
            fallback = "pt-BR"
        if fallback:
            result = [fallback]
    return result


def _content_type(work, meta=None):
    meta = _metadata_for(work) if meta is None else meta
    value = meta.get("content_type") or work.get("content_type") or "comics"
    return "novel" if str(value).lower() == "novel" else "comics"


def _category_label(meta, ctype):
    cat = str(meta.get("category") or ("manhwa" if ctype == "comics" else "novel"))
    labels = {"manga":"Mangá", "manhwa":"Manhwa", "manhua":"Manhua", "webtoon":"Webtoon", "comic":"Comic",
              "light_novel":"Light novel", "web_novel":"Web novel", "novel":"Novel"}
    return labels.get(cat, cat.replace("_", " ").title())


def _atomic_bytes(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp"); tmp.write_bytes(data); os.replace(tmp, path)


def _cover_url(i, meta):
    """URL local da capa (com versão para o navegador não reutilizar uma capa antiga)."""
    name_value = Path(str(meta.get("cover_file", ""))).name
    file_path = COVERS / name_value if name_value else None
    if file_path and file_path.is_file(): return f"/capa/{i}?v={int(file_path.stat().st_mtime)}"
    return None


def _with_cover(meta, i):
    out = dict(meta); u = _cover_url(i, out)
    if u: out["cover_local"] = u
    return out


def _save_initial_metadata(work, meta):
    """Metadados vindos da própria fonte (ex.: Illusia), com a mesma lista de campos do editor manual."""
    allowed = ("provider", "provider_id", "title", "title_english", "title_native", "description", "cover_url",
               "banner_url", "genres", "year", "chapters", "volumes", "format", "country", "author", "artist",
               "source_url", "content_type", "category", "default_language", "translator", "status")
    clean = {k: meta.get(k) for k in allowed if k in meta}
    clean["genres"] = [str(x)[:80] for x in clean.get("genres", []) if x][:30]
    for k, v in list(clean.items()):
        if isinstance(v, str): clean[k] = v[:12000 if k == "description" else 1000]
    with META_LOCK:
        data = _load_metadata(); clean = _cache_cover(clean, work)
        data[_meta_key(work)] = clean; _save_metadata(data)


def _cache_cover(meta, work):
    url = str(meta.get("cover_url") or "")
    try:
        parsed = urllib.parse.urlparse(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.hostname.casefold() not in _allowed_image_hosts()):
            return meta
        if parsed.hostname.endswith("illusia.com.br"):
            illusia.controller().ensure_allowed()
        # Alguns sites recusam agentes desconhecidos; usa os mesmos cabeçalhos dos downloads.
        req = urllib.request.Request(url, headers={**core.HEADERS, "Accept":"image/webp,image/png,image/jpeg"})
        with urllib.request.urlopen(req, timeout=12) as response:
            ct = response.headers.get("Content-Type", "").split(";")[0].lower()
            if ct not in {"image/jpeg", "image/png", "image/webp"}:
                return meta
            data = response.read(8_000_001)
        if len(data) > 8_000_000:
            return meta
        ext = {"image/jpeg":".jpg", "image/png":".png", "image/webp":".webp"}[ct]
        COVERS.mkdir(parents=True, exist_ok=True)
        safe = "capa_" + hashlib.sha256(_work_key(work).encode("utf-8")).hexdigest()[:24]
        filename = safe + ext
        _atomic_bytes(COVERS / filename, data)
        meta["cover_file"] = filename
    except Exception:
        pass
    return meta


def _cache_missing_covers():
    """Guarda em disco as capas de obras já cadastradas que ainda não têm cópia local."""
    for work in list(WORKS):
        meta = _metadata_for(work)
        if not meta.get("cover_url") or meta.get("cover_file"):
            continue
        cached = _cache_cover(dict(meta), work)
        if cached.get("cover_file"):
            with META_LOCK:
                data = _load_metadata()
                current = data.get(_meta_key(work)) or {}
                if current.get("cover_url") == cached["cover_url"]:
                    current["cover_file"] = cached["cover_file"]
                    data[_meta_key(work)] = current
                    _save_metadata(data)


class LogBuffer(io.TextIOBase):
    """Captura a saída do download; '\\r' sobrescreve a linha atual (painel)."""
    def __init__(self):
        self.rows, self.current, self._l = [], "", threading.Lock()

    def write(self, s):
        with self._l:
            for ch in s:
                if ch == "\n":
                    if self.current.strip():
                        self.rows.append(self.current.rstrip())
                    self.current = ""
                elif ch == "\r":
                    self.current = ""
                else:
                    self.current += ch
            del self.rows[:-300]
        return len(s)

    def flush(self):
        pass

    def snapshot(self):
        with self._l:
            return self.rows[-60:], self.current.strip()


_OUT = threading.local()


class _StdoutRouter(io.TextIOBase):
    """Manda o que cada thread de download imprime para o log da própria fonte."""
    def __init__(self, original):
        self.original = original

    def write(self, text):
        target = getattr(_OUT, "target", None) or self.original
        return target.write(text) if target is not None else len(text)

    def flush(self):
        target = getattr(_OUT, "target", None) or self.original
        if target is not None:
            target.flush()


def image_list(folder_path):
    if not folder_path.is_dir():
        return []
    return sorted(f.name for f in folder_path.glob("[0-9][0-9][0-9][0-9].*")
                  if f.suffix.lower() in MIME and f.stat().st_size > 0)


def _text_chapters(work):
    base,output_parts=core.work_root(work),[]; reading=_reading_for(work); read_numbers={str(x) for x in reading.get("read",[])}
    for c in core.load_chapters(work):
        n=core.number_key(c["numero"]); folder_path=base/core.chapter_folder_name(n); file_path=folder_path/str(_adapter_for(work).text_filename or "texto.json")
        has_any=file_path.is_file() and file_path.stat().st_size>0
        st="completo" if (has_any and (folder_path/".ok").exists()) else ("parcial" if has_any else "pendente")
        output_parts.append({"numero":n,"pasta":folder_path.name,"status":st,"baixadas":1 if has_any else 0,"esperadas":1,
          "titulo":c.get("titulo") or "","idiomas":_chapter_languages(c,work) or ["pt-BR"],"lido":str(n) in read_numbers,
          "palavras":c.get("palavras") or 0,"tem_comentarios":(folder_path/str(_adapter_for(work).comments_filename or "comentarios.json")).is_file()})
    return output_parts


def chapter_list(work):
    if _adapter_for(work).content_kind == "text": return _text_chapters(work)
    base,output_parts=core.work_root(work),[]; reading=_reading_for(work); read_numbers={str(x) for x in reading.get("read",[])}
    for c in core.load_chapters(work):
        n=core.number_key(c["numero"]); folder_path=base/core.chapter_folder_name(n); imgs=image_list(folder_path)
        st="completo" if (folder_path/".ok").exists() else ("parcial" if imgs else "pendente")
        output_parts.append({"numero":n,"pasta":folder_path.name,"status":st,"baixadas":len(imgs),
          "esperadas":c.get("pageCount"),"titulo":c.get("titulo") or "",
          "idiomas":_chapter_languages(c,work) or ["pt-BR"],"lido":str(n) in read_numbers})
    return output_parts


def _adapter_for(work):
    return SOURCE_REGISTRY.for_work(work)


def _adapter_for_url(url):
    adapter = SOURCE_REGISTRY.for_url(url)
    config = SOURCE_MANAGER.get(adapter.source_id)
    if config is None:
        raise ValueError(f"A fonte {adapter.display_name} foi removida; restaure-a na tela Fontes.")
    if not config.get("enabled", True):
        raise ValueError(f"A fonte {config.get('name') or adapter.display_name} está desativada.")
    return adapter


def _adapter_by_id(source_id):
    return SOURCE_REGISTRY.by_id(source_id)


def _block_info(ctrl):
    try:
        b=ctrl.block_state() or {}
        return {"ativo":b.get("blocked") is True,**{k:b.get(k) for k in ("http_status","blocked_at_utc","reason")}}
    except Exception as e: return {"ativo":True,"reason":str(e)}


def _source_adapter(work):
    return _adapter_for(work)


def _controller_for(work):
    return _adapter_for(work).controller()


def _work_for_task(task):
    source_id = task.get("source_id")
    candidates = [o for o in WORKS
        if (str(o.get("id", "")) == str(task.get("work_id", ""))
            or str(o.get("slug", "")) == str(task.get("slug", "")))]
    if source_id:
        candidates = [o for o in candidates
            if str(o.get("fonte", "lycantoons")) == str(source_id)]
    return candidates[0] if len(candidates) == 1 else next(
        (o for o in candidates if str(o.get("id", "")) == str(task.get("work_id", ""))), None)


def _task_controller(task):
    work = _work_for_task(task)
    return _controller_for(work) if work else core.REQUEST_CONTROLLER


def _run_download(work, interval):
    """Encaminha o download ao adaptador registrado para a fonte da obra."""
    adapter = _adapter_for(work)
    config = SOURCE_MANAGER.get(adapter.source_id)
    if config is None:
        raise ValueError(f"A fonte {adapter.display_name} foi removida; restaure-a na tela Fontes para baixar.")
    if not config.get("enabled", True):
        raise ValueError(f"A fonte {config.get('name') or adapter.display_name} está desativada; reative-a para baixar.")
    return adapter.download(work, interval, engine=(config or {}).get("engine", "native"),
                          fallback_playwright=(config or {}).get("fallback_playwright", True))


def state_snapshot():
    # Resumo leve: não varre todas as imagens a cada atualização do painel.
    works=[]
    all_meta=_load_metadata(); all_reading=_load_reading()
    for order,o in enumerate(list(WORKS)):
        i=_work_ref(o)
        try:
            caps=core.load_chapters(o)
            key=_work_key(o)
            # A leitura individual só é necessária para migrar registros antigos.
            rd=all_reading[key] if isinstance(all_reading.get(key),dict) else _reading_for(o)
            meta=dict(all_meta[key] if isinstance(all_meta.get(key),dict) else _metadata_for(o))
            ctype=_content_type(o,meta); novel=_adapter_for(o).content_kind == "text"
            root=core.work_root(o); numbers=[str(core.number_key(c["numero"])) for c in caps]
            complete=0; available=0; languages=set()
            for cap in caps:
                number=str(core.number_key(cap["numero"])); folder=root/core.chapter_folder_name(number)
                if novel:
                    has_text=(folder/str(_adapter_for(o).text_filename or "texto.json")).is_file()
                    if has_text: available+=1
                    if has_text and (folder/".ok").is_file(): complete+=1
                elif (folder/".ok").is_file(): complete+=1; available+=1
                elif folder.is_dir() and next(folder.glob("[0-9][0-9][0-9][0-9].*"),None): available+=1
                languages.update(_chapter_languages(cap,o,meta))
            read_set={str(x) for x in rd.get("read",[])} & set(numbers)
            read_available=read_set & {str(core.number_key(c["numero"])) for c in caps
                                       if (root/core.chapter_folder_name(core.number_key(c["numero"]))).is_dir()}
            meta["category_label"]=_category_label(meta,ctype)
            u=_cover_url(i,meta)
            if u: meta["cover_local"]=u
            works.append({"i":i,"ordem":order,"id":str(o.get("id","")),"slug":o.get("slug"),"nome":o["nome"],"url":o.get("url") or "",
              "total":len(caps),"ok":complete,"local":available,"lidos":len(read_set),"nao_lidos":max(0,available-len(read_available)),
              "disponiveis":available,"read_pct":round(100*len(read_available)/max(1,available)),
              "last_opened":rd.get("last_opened"),"last_read":rd.get("last_read"),"languages":sorted(languages),
              "content_type":ctype,"metadata":meta,"fonte":_adapter_for(o).source_id,"fonte_nome":_adapter_for(o).display_name,"baixar_comentarios":bool(o.get("baixar_comentarios"))})
        except Exception as e:
            works.append({"i":i,"ordem":order,"id":str(o.get("id","")),"nome":o.get("nome","?"),"total":0,"ok":0,
                          "erro":str(e),"content_type":_content_type(o),"metadata":_metadata_for(o)})
    try: budget_info=core.DAILY_BUDGET.snapshot()
    except Exception as e: budget_info={"erro":str(e)}
    try:
        b=core.REQUEST_CONTROLLER.block_state() or {}
        block_info={"ativo":b.get("blocked") is True,**{k:b.get(k) for k in ("http_status","blocked_at_utc","reason")}}
    except Exception as e: block_info={"ativo":True,"reason":str(e)}
    sources={}
    for adapter in SOURCE_REGISTRY.all():
        try:
            # Fontes sem obras só entram quando há bloqueio a mostrar (ex.: recusa durante uma pesquisa).
            if (not any(_adapter_for(o).source_id == adapter.source_id for o in WORKS)
                    and not _block_info(adapter.controller())["ativo"]):
                continue
            sources[adapter.source_id] = {"nome": adapter.display_name,
                "orcamento": adapter.budget().snapshot(),
                "bloqueio": _block_info(adapter.controller())}
        except Exception as e:
            sources[adapter.source_id] = {"nome": adapter.display_name, "erro": str(e),
                "bloqueio": {"ativo": True, "reason": str(e)}}
    return {"obras":works,"orcamento":budget_info,"bloqueio":block_info,"rodando":bool(JOBS),"fila_ativa":_queue_active(),"fontes":sources}


def _queue_data():
    with QUEUE_LOCK: return q.load_queue(QUEUE_FILE,recover=False)

def _queue_active():
    return QUEUE_ENABLED or bool(PRIORITY) or bool(JOBS)

def _task_source(task):
    return str(task.get("source_id") or "lycantoons").casefold()

def _source_name(source_id):
    try: return SOURCE_REGISTRY.by_id(source_id).display_name
    except LookupError: return source_id

def _next_tasks(data):
    """Tarefas que podem começar agora: no máximo uma por fonte, cliques primeiro."""
    global QUEUE_ENABLED
    pending_list = q.pending_tasks_of(data)
    tasks_by_id = {t["id"]: t for t in pending_list}
    PRIORITY[:] = [tid for tid in PRIORITY if tid in tasks_by_id]
    busy, chosen = set(JOBS), []
    for tid in list(PRIORITY):
        source = _task_source(tasks_by_id[tid])
        if source not in busy:
            busy.add(source); PRIORITY.remove(tid); chosen.append({**tasks_by_id[tid], "clicado": True})
    if QUEUE_ENABLED:
        for task in pending_list:
            source = _task_source(task)
            if source not in busy and source not in HELD and task["id"] not in PRIORITY:
                busy.add(source); chosen.append(task)
        if not busy:
            QUEUE_ENABLED = False
    return chosen

def _preempt(job):
    """Pede o cancelamento cooperativo até o download em lote parar."""
    def keep_preempting():
        while job["preempt"] and JOBS.get(job["source"]) is job:
            job["control"].cancel.set()   # o adaptador limpa o sinal ao começar
            time.sleep(0.2)
    threading.Thread(target=keep_preempting, daemon=True).start()

def _events():
    return Events(core.ROOT / "mneme.db")

def _record(action):
    """Registrar um evento nunca pode derrubar um download."""
    try:
        return action(_events())
    except Exception as exc:
        print(f"AVISO: evento não registrado: {type(exc).__name__}: {exc}")
        return None

GIB = 1024 ** 3

def _disk_ok():
    """Pausa a fila com pouco espaço; avisa antes de chegar lá."""
    usage = shutil.disk_usage(core.ROOT)
    minimum = float(os.environ.get("MNEME_MIN_FREE_GB") or 2) * GIB
    free = f"{usage.free / GIB:.1f} GB livres de {usage.total / GIB:.0f} GB"
    if usage.free < minimum:
        _record(lambda e: e.notify("critico", "armazenamento", "Disco quase cheio: downloads pausados",
                                   free, key="disco", action=True))
        return False
    if usage.free < usage.total * 0.10:
        _record(lambda e: e.notify("aviso", "armazenamento", "Pouco espaço em disco", free, key="disco"))
    else:
        _record(lambda e: e.resolve("disco"))
    return True

def _job_title(job):
    task = job["task"]
    chapters = ("obra inteira" if task.get("mode") != "intervalo" else
                f"capítulo {task['start']}" if str(task["start"]) == str(task["end"]) else
                f"capítulos {task['start']} a {task['end']}")
    return f"{job['obra']} · {chapters}"

def _record_result(job, mapped, result):
    result = result or {}
    title, run = _job_title(job), job.get("run")
    errors = result.get("errors")
    errors = len(errors) if isinstance(errors, list) else int(errors or 0)
    detail = result.get("reason") or (f"{errors} capítulo(s) com falha ou incompleto(s)" if errors else "")
    status = {"completed": "concluida", "failed": "falhou", "interrupted": "falhou"}.get(mapped, "cancelada")
    key = f"download:{job['task'].get('slug')}:{job['task'].get('start')}:{job['task'].get('end')}"
    source = job["source"]

    def action(events):
        if run:
            events.finish(run, status, detail)
        if mapped == "completed":
            events.resolve(key)
            events.resolve("bloqueio:" + source)
            events.notify("info", "download", "Download concluído", title, run_id=run)
        elif mapped == "failed":
            events.notify("erro", "download", "Download com falha",
                          f"{title}: {detail or 'falha sem motivo informado'}. Use repetir na fila.",
                          key=key, action=True, run_id=run)
        elif mapped == "interrupted":
            events.notify("critico", "fonte", f"{_source_name(source)} recusou o acesso",
                          f"{title}. Revise o bloqueio antes de continuar.",
                          key="bloqueio:" + source, action=True, run_id=run)
        elif mapped == "paused_limit":
            events.notify("aviso", "download", "Fila pausada pelo limite de capítulos", title,
                          key="limite:" + source, run_id=run)
    _record(action)

def _run_job(job):
    task, work, source = job["task"], job["work"], job["source"]
    download_control.bind(job["control"]); _OUT.target = job["buf"]
    try:
        if not work: result = {"status":"failed","reason":"obra_not_found"}
        else:
            interval = (task["start"],task["end"]) if task.get("mode")=="intervalo" else None
            result = _run_download(work, interval)
    except Exception as exc:
        result = {"status":"failed","reason":f"{type(exc).__name__}: {exc}"}
    finally:
        _OUT.target = None; download_control.bind(None)
    status = (result or {}).get("status","failed")
    mapped = status if status in {"completed","failed","paused_limit","cancelled"} else ("interrupted" if status=="blocked" else "failed")
    with QUEUE_LOCK:
        preempted = job["preempt"] and mapped == "cancelled"
        if preempted: mapped, result = "pending", None
        rows, _ = job["buf"].snapshot()
        LAST[source] = {"obra": job["obra"], "linhas": rows, "resultado": result}
        try:
            data=q.load_queue(QUEUE_FILE,recover=False); q.update_status(data,task["id"],mapped,result)
            q.clear_finished(data); q.save_queue(QUEUE_FILE,data)
            if mapped in {"paused_limit","interrupted","cancelled"}:
                HELD.add(source)   # só esta fonte para; as outras continuam
                others={t["id"] for t in data["tasks"] if _task_source(t)!=source}
                PRIORITY[:]=[tid for tid in PRIORITY if tid in others]
        finally:
            job["preempt"] = False
            JOBS.pop(source, None)
    _record_result(job, mapped, result)
    QUEUE_WAKE.set()

def _start_job(data, task):
    work = _work_for_task(task)
    source = _task_source(task)
    job = {"task": task, "work": work, "source": source, "preempt": False,
           "obra": work["nome"] if work else task.get("work_name", "Obra"),
           "control": download_control.DownloadControl(), "buf": LogBuffer()}
    q.update_status(data,task["id"],"running"); q.save_queue(QUEUE_FILE,data)
    JOBS[source] = job; LAST.pop(source, None)
    job["run"] = _record(lambda e: e.start("download", _job_title(job)))
    if not isinstance(sys.stdout, _StdoutRouter):
        sys.stdout = _StdoutRouter(sys.stdout)
    threading.Thread(target=_run_job, args=(job,), daemon=True, name="mneme-download-"+source).start()

def _queue_worker():
    """Distribui as tarefas; cada download roda na própria thread."""
    global QUEUE_ENABLED
    while True:
        try:
            with QUEUE_LOCK:
                data=q.load_queue(QUEUE_FILE,recover=False)
                pending = list(_next_tasks(data))
                if pending and not _disk_ok():
                    QUEUE_ENABLED=False; PRIORITY.clear()
                else:
                    for task in pending:
                        _start_job(data, task)
            QUEUE_WAKE.wait(1); QUEUE_WAKE.clear()
        except Exception as exc:
            LAST["fila"] = {"obra": "Fila", "linhas": [f"Erro na fila: {type(exc).__name__}: {exc}"],
                            "resultado": {"status":"failed","reason":str(exc)}}
            detail = f"{type(exc).__name__}: {exc}"
            _record(lambda e: e.notify("critico", "sistema", "A fila parou por um erro interno",
                                       detail, key="fila", action=True))
            QUEUE_ENABLED=False; PRIORITY.clear()
            QUEUE_WAKE.wait(2); QUEUE_WAKE.clear()

def _download_jobs():
    jobs = []
    with QUEUE_LOCK:
        for source, job in JOBS.items():
            rows, current = job["buf"].snapshot()
            jobs.append({"fonte": source, "nome": _source_name(source), "obra": job["obra"], "rodando": True,
                         "pausado": job["control"].paused.is_set(), "linhas": rows, "atual": current, "resultado": None})
        for source, last in LAST.items():
            if source not in JOBS:
                jobs.append({"fonte": source, "nome": _source_name(source), "rodando": False, "pausado": False, "atual": "", **last})
    return jobs

def _jobs_for(source):
    return [job for key, job in JOBS.items() if not source or key == source]

def _pause_downloads(body):
    with QUEUE_LOCK:
        jobs = _jobs_for(str(body.get("fonte") or "").casefold())
        if not jobs: return 400, {"erro": "Não há download ativo."}
        for job in jobs:
            (job["control"].paused.set if body.get("pausar") else job["control"].paused.clear)()
    return 200, {"ok": True}

def _download_now(body):
    """Baixa um capítulo já, sem exigir "Iniciar fila"."""
    try:
        work=H._work(body.get("obra")); chapter_num=str(core.number_key(body.get("numero")))
        if chapter_num not in {str(core.number_key(c["numero"])) for c in core.load_chapters(work)}:
            raise ValueError("Capítulo não encontrado nesta obra.")
        _controller_for(work).ensure_allowed()
    except core.PersistentBlockError as e: return 409,{"erro":str(e)}
    except (ValueError,TypeError,IndexError,KeyError,LookupError,RuntimeError) as e: return 400,{"erro":str(e)}
    with QUEUE_LOCK:
        data=q.load_queue(QUEUE_FILE,recover=False); tasks=data["tasks"]
        task=next((t for t in tasks if _is_same_work(t,work) and t.get("mode")=="intervalo"
                   and str(core.number_key(t["start"]))==chapter_num and str(core.number_key(t["end"]))==chapter_num), None)
        if task and (task["status"]=="running" or task["id"] in PRIORITY):
            return 200,{"ok":True,"repetido":True}
        if task: tasks.remove(task); task.update(status="pending",last_result=None); tasks.append(task)
        else: task=q.add_task(data,work,"intervalo",chapter_num,chapter_num)
        # Na lista, fica logo após o que está rodando e os cliques anteriores.
        tasks.remove(task)
        source=_task_source(task); running=JOBS.get(source)
        front=set(PRIORITY) | {j["task"]["id"] for j in JOBS.values()}
        pos=max((i+1 for i,t in enumerate(tasks) if t["id"] in front), default=0)
        tasks.insert(pos,task); q.save_queue(QUEUE_FILE,data)
        ahead_count=sum(1 for t in tasks if t["id"] in PRIORITY and _task_source(t)==source)
        PRIORITY.append(task["id"])
        paused=False
        if running and running["control"].paused.is_set():
            paused=True                          # respeita a pausa pedida
        elif running and running["task"].get("clicado"):
            ahead_count+=1                       # outro clique: respeita a ordem
        elif running and not running["preempt"]:
            running["preempt"]=True; _preempt(running)   # o lote desta fonte cede a vez
    _ensure_queue_worker(); QUEUE_WAKE.set()
    return 200,{"ok":True,"na_frente":ahead_count,"pausado":paused}

def _is_same_work(task, work):
    if str(task.get("source_id") or "lycantoons") != str(work.get("fonte") or "lycantoons"): return False
    return any(str(work.get(k) or "") and str(task.get(t) or "")==str(work.get(k)) for t,k in (("work_id","id"),("slug","slug")))

def _covers(task, chapter_num=None):
    if chapter_num is None or task.get("mode")!="intervalo": return True
    return float(task["start"]) <= float(chapter_num) <= float(task["end"])

def _delete_chapter(body):
    """Apaga os arquivos locais de um capítulo. A marca de lido é mantida."""
    try:
        work=H._work(body.get("obra")); chapter_num=str(core.number_key(body.get("numero")))
        cap=next((c for c in core.load_chapters(work) if str(core.number_key(c["numero"]))==chapter_num), None)
        if cap is None: raise ValueError("Capítulo não encontrado nesta obra.")
        with QUEUE_LOCK:
            if any(_is_same_work(j["task"],work) and _covers(j["task"],chapter_num) for j in JOBS.values()):
                return 409,{"erro":"Este capítulo está sendo baixado. Cancele o download ou aguarde terminar."}
            root_dir=core.work_root(work); folder_path=root_dir/core.chapter_folder_name(chapter_num)
            cache=root_dir/"api_cache"/f"{Path(str(cap.get('id',''))).name}.json"
            trash.discard(core.ROOT,[folder_path,cache],{"tipo":"capitulo","descricao":f"{work.get('nome')} · capítulo {chapter_num}"})
            data=q.load_queue(QUEUE_FILE,recover=False)
            data["tasks"]=[t for t in data["tasks"] if not (_is_same_work(t,work) and t.get("mode")=="intervalo"
                           and str(core.number_key(t["start"]))==chapter_num==str(core.number_key(t["end"])))]
            q.save_queue(QUEUE_FILE,data)
        with READ_LOCK:
            read_items=_load_reading(); item=read_items.get(_reading_key(work))
            if isinstance(item,dict) and item.get("positions",{}).pop(chapter_num,None) is not None: _save_reading(read_items)
        return 200,{"ok":True}
    except (ValueError,TypeError,IndexError,KeyError,LookupError,RuntimeError,OSError) as e: return 400,{"erro":str(e)}

def _delete_work(body):
    """Exclusão completa: arquivos, capa, metadados, leitura, fila e catálogo."""
    try:
        work=H._work(body.get("obra"))
        if body.get("confirmacao")!=work.get("nome"): raise ValueError("Confirmação do nome da obra não corresponde.")
        with QUEUE_LOCK:
            if any(_is_same_work(j["task"],work) for j in JOBS.values()):
                return 409,{"erro":"Há um download desta obra em andamento. Cancele-o antes de apagar."}
            # Só apaga uma subpasta direta de data/obras que não pertença a outra obra.
            name_value=str(work.get("pasta") or "").strip(); folder_path=core.work_root(work)
            if not name_value or folder_path.resolve().parent != core.WORKS_ROOT.resolve():
                raise ValueError("Pasta da obra fora do local esperado; nada foi apagado.")
            if any(o is not work and str(o.get("pasta","")).casefold()==name_value.casefold() for o in WORKS):
                raise ValueError("Outra obra usa a mesma pasta; nada foi apagado.")
            data=q.load_queue(QUEUE_FILE,recover=False)
            data["tasks"]=[t for t in data["tasks"] if not _is_same_work(t,work)]; q.save_queue(QUEUE_FILE,data)
        legacy_key=str(work.get("nome","")).strip().casefold()
        with META_LOCK, READ_LOCK:
            metas=_load_metadata(); read_items=_load_reading()
            base="capa_"+hashlib.sha256(_work_key(work).encode("utf-8")).hexdigest()[:24]
            cover_images={COVERS/(base+ext) for ext in (".jpg",".png",".webp")}
            removed_meta,removed_reading={},{}
            for old_key,new_key in ((legacy_key,_meta_key(work)),(_meta_key(work),_meta_key(work))):
                item=metas.pop(old_key,None)
                if isinstance(item,dict):
                    removed_meta[new_key]=item
                    if item.get("cover_file"): cover_images.add(COVERS/Path(str(item["cover_file"])).name)
                item=read_items.pop(old_key,None)
                if isinstance(item,dict): removed_reading[new_key]=item
            # Primeiro guarda tudo; só depois tira do catálogo e dos registros.
            trash.discard(core.ROOT,[folder_path,*sorted(cover_images)],
                          {"tipo":"obra","descricao":str(work.get("nome")),"obra":work,
                           "metadados":removed_meta,"leitura":removed_reading})
            _save_metadata(metas); _save_reading(read_items)
        WORKS.remove(work); core.save_catalog(WORKS)
        return 200,{"ok":True}
    except (ValueError,TypeError,LookupError,OSError) as e: return 400,{"erro":str(e)}

def _ensure_queue_worker():
    global QUEUE_THREAD
    if QUEUE_THREAD is None or not QUEUE_THREAD.is_alive():
        QUEUE_THREAD=threading.Thread(target=_queue_worker,daemon=True,name="mneme-queue"); QUEUE_THREAD.start()

def _add_queue_task(body):
    try:
        work = H._work(body.get("obra")); start_number,end=body.get("inicio"),body.get("fim")
        if start_number in (None,"") and end in (None,""): mode="obra_inteira"
        else:
            if start_number in (None,"") or end in (None,""): raise ValueError("Informe capítulo inicial e final.")
            if float(start_number)>float(end): raise ValueError("O capítulo inicial deve ser menor ou igual ao final.")
            mode="intervalo"
        with QUEUE_LOCK:
            data=q.load_queue(QUEUE_FILE,recover=False); task=q.add_task(data,work,mode,start_number,end); q.save_queue(QUEUE_FILE,data)
        return 200,{"ok":True,"task":task}
    except (ValueError,TypeError,IndexError,KeyError) as e: return 400,{"erro":str(e)}

def _add_error_report(exc, url):
    """Traduz a falha ao adicionar uma obra e registra o mesmo relatório no log."""
    diag = dict(getattr(exc, "diagnostics", {}))
    text = f"{type(exc).__name__}: {exc}"
    low = text.casefold()
    if diag.get("indicador"):
        cause = (f"A página carregada contém o termo \"{diag['indicador']}\". O Μνήμη procura esse termo no HTML inteiro, "
                 "então pode ser um alarme falso se a obra apareceu normalmente na janela.")
        suggestions = ["Abra o endereço no seu navegador e veja se aparece alguma verificação.",
                     "Se aparecer, a recusa é real: espere e tente mais tarde.",
                     "Se a página abrir normal, envie este relatório para revisar a detecção."]
    elif "já está cadastrada" in low:
        cause, suggestions = "A obra já existe no catálogo.", ["Procure por ela em Minha biblioteca."]
    elif any(t in low for t in ("http 403", "http 429", "http 503", "blockederror", "blockerror")):
        cause = "A fonte recusou o acesso."
        suggestions = ["Veja em Downloads se há um bloqueio ativo e o prazo.", "Tente novamente mais tarde."]
    elif "idade" in low:
        cause, suggestions = "A fonte pede confirmação de idade, que o Μνήμη não preenche.", ["Confira a página no seu navegador."]
    elif "playwright" in low or "executable" in low:
        cause = "O navegador de apoio (Playwright com Edge) não pôde ser usado."
        suggestions = ["Confira se o Edge está instalado.", "Rode: pip install -r requirements.txt"]
    elif "connection" in low or "timeout" in low:
        cause, suggestions = "Falha de rede ao consultar a fonte.", ["Confira a internet e se o site abre.", "Tente novamente."]
    else:
        cause = "Falha não reconhecida ao ler a obra."
        suggestions = ["Confira se o link é da página da obra.", "Envie este relatório para análise."]
    detail_info = {"erro": text, "url": diag.get("url") or url, "causa": cause, "sugestoes": suggestions,
               "erro_nativo": getattr(exc, "native_error", None), "http_status": diag.get("http_status"),
               "indicador": diag.get("indicador"), "trecho": diag.get("trecho"),
               "log": str(Path(core.ROOT) / core.CONFIG["logging"]["directory"] / "mneme.log")}
    core.log_event("error", "work_add_failed", "Falha ao adicionar obra: " + json.dumps(detail_info, ensure_ascii=False),
                error_type=type(exc).__name__, operation="adicionar_obra")
    return detail_info

def _map_from_url(link):
    adapter = _adapter_for_url(link)
    source_config = SOURCE_MANAGER.get(adapter.source_id) or {}
    info = adapter.get_map(link, engine=source_config.get("engine", "native"),
                              fallback_playwright=source_config.get("fallback_playwright", True))
    info["fonte"] = adapter.source_id
    return info

def _refresh_map(work):
    before = {str(core.number_key(c["numero"])) for c in core.load_chapters(work)}
    info=_map_from_url(work["url"])
    if str(work.get("id","")) and not str(work.get("id","")).startswith("local:") and str(info["id"])!=str(work["id"]):
        raise RuntimeError("O ID retornado não corresponde à obra cadastrada. Atualização cancelada.")
    info["pasta"]=work["pasta"]; info["diretorio"]=str(core.work_root(work)); core.save_map(info)
    work.update({"id":info["id"],"nome":info["nome"],"url":info["url"],"fonte":info.get("fonte", work.get("fonte", "lycantoons"))}); core.save_catalog(WORKS)
    new = {str(core.number_key(c["numero"])) for c in core.load_chapters(work)} - before
    title = f"{work['nome']}: {len(new)} capítulo(s) novo(s)"
    def action(events):
        run = events.start("mapa", "Atualizar mapa · " + work["nome"])
        events.finish(run, "concluida", title)
        if new:
            events.notify("info", "capitulos", title, run_id=run)
    _record(action)
    return {"ok":True,"capitulos":len(info["capitulos"]),"aviso":info.get("aviso")}

def unblock(body):
    if body.get("confirmacao") != "LIBERAR":
        return 400, {"erro": "Digite exatamente LIBERAR para registrar a liberação."}
    try:
        _adapter_by_id(str(body.get("fonte") or "lycantoons")).controller().clear_block(
            "Liberação manual confirmada pelo operador após o prazo e verificação externa (interface web)")
    except Exception as e:
        return 500, {"erro": str(e)}
    return 200, {"ok": True}


def _search_unified_catalog(query, source_filter="all"):
    """Busca na biblioteca local e nos adaptadores remotos que implementam pesquisa."""
    term = str(query or "").strip()[:120]
    if len(term) < 2:
        raise ValueError("Digite pelo menos 2 caracteres para pesquisar.")
    needle = normalize_title(term)
    configs = {x["id"]: x for x in SOURCE_MANAGER.list_sources()}
    if source_filter not in ("all", "local") and source_filter not in configs:
        raise ValueError("Filtro de fonte desconhecido.")
    local = []
    for work in list(WORKS):
        meta = _metadata_for(work)
        names = [work.get("nome", ""), meta.get("title", ""), meta.get("title_english", ""), meta.get("title_native", "")]
        work_source = str(work.get("fonte") or "lycantoons").casefold()
        if (source_filter in ("all", "local") or work_source == source_filter) and any(needle in normalize_title(name) for name in names if name):
            adapter = SOURCE_REGISTRY.by_id(work_source)
            local.append({"index": _work_ref(work), "mneme_id": work.get("mneme_id"), "title": meta.get("title") or work.get("nome", "Obra sem título"),
                          "source_id": work_source, "source_name": adapter.display_name,
                          "url": work.get("url", ""), "content_type": meta.get("content_type") or work.get("content_type", "comics"),
                          "cover_url": meta.get("cover_url"), "cover_local": bool(meta.get("cover_file")),
                          "cover": bool(meta.get("cover_file"))})
    remote, source_status = [], []
    selected = []
    for adapter in SOURCE_REGISTRY.all():
        config = configs.get(adapter.source_id)
        if not config or not config.get("enabled") or (source_filter != "all" and source_filter != adapter.source_id):
            continue
        if not adapter.supports_catalog_search:
            source_status.append({"source_id": adapter.source_id, "name": adapter.display_name, "status": "unsupported", "message": "Adaptador ainda não implementa pesquisa de catálogo."})
            continue
        selected.append((adapter, config))

    def search_one(adapter, config):
        results = adapter.search_catalog(term, engine=config.get("engine", "native"),
                                             fallback_playwright=config.get("fallback_playwright", True))
        clean = [{**item, "language": item.get("language") or config.get("language"),
                  "content_type": item.get("content_type") or "unknown"} for item in results]
        return clean

    # Cada fonte executa em sua própria tarefa e aplica sua própria estratégia.
    if selected:
        with ThreadPoolExecutor(max_workers=min(8, len(selected))) as pool:
            pending = {pool.submit(search_one, adapter, config): (adapter, config) for adapter, config in selected}
            for future in as_completed(pending):
                adapter, config = pending[future]
                try:
                    results = future.result()
                    remote.extend(results)
                    source_status.append({"source_id": adapter.source_id, "name": adapter.display_name, "status": "ok", "count": len(results),
                                          "engine": config.get("engine", "native"), "fallback_playwright": config.get("fallback_playwright", True)})
                except Exception as exc:
                    source_status.append({"source_id": adapter.source_id, "name": adapter.display_name, "status": "error",
                                          "message": f"{type(exc).__name__}: {str(exc)[:240]}"})
    if source_filter == "all":
        remote = [x for x in remote]
    groups = group_candidates(remote)
    return {"query": term, "local_results": local[:100], "remote_groups": groups,
            "source_status": source_status, "remote_candidate_count": len(remote),
            "note": "Resultados remotos dependem de adaptadores com pesquisa de catálogo. Cadastro e inspeção de um site, sozinhos, não habilitam pesquisa nem download."}


def _clear_cover_cache():
    """Remove apenas capas derivadas; preserva metadados, biblioteca e leitura."""
    removed=0
    if COVERS.exists():
        for path in COVERS.iterdir():
            if path.is_file() and path.suffix.lower() in {".jpg",".jpeg",".png",".webp",".avif",".gif"}:
                try: path.unlink(); removed += 1
                except OSError: pass
    with META_LOCK:
        data=_load_metadata(); changed=0
        for item in data.values():
            if isinstance(item,dict) and item.pop("cover_file",None): changed += 1
        if changed: _save_metadata(data)
    return {"ok":True,"removed_files":removed,"metadata_updated":changed,
            "message":"Cache de capas limpo. Biblioteca, metadados textuais, downloads e histórico foram preservados."}


LOOPBACK = ("127.0.0.1", "localhost", "::1")

def server_settings(env=None):
    """Endereço, portas e nomes aceitos. Sem variáveis, só este computador."""
    env = os.environ if env is None else env
    host = env.get("MNEME_HOST", "").strip() or "127.0.0.1"
    if host not in LOOPBACK and env.get("MNEME_ALLOW_NO_AUTH") != "1":
        raise SystemExit("O Mnḗmē ainda não tem login. Para abrir fora deste computador, proteja o acesso "
                         "(VPN ou porta publicada só em 127.0.0.1) e defina MNEME_ALLOW_NO_AUTH=1.")
    value = env.get("MNEME_PORT", "").strip()
    ports = [int(value)] if value else list(range(8765, 8800))
    allowed = [x.strip() for x in env.get("MNEME_ALLOWED_HOSTS", "").split(",") if x.strip()]
    return host, ports, allowed

def allowed_names(port, extra):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}", *extra}
    origins = {f"http://{h}" for h in hosts} | {f"https://{h}" for h in extra}
    return hosts, origins

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, data, kind, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if kind.startswith("text/html"):
            self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _host_ok(self):
        return self.headers.get("Host", "") in self.server.hosts

    @staticmethod
    def _work(raw):
        ref = str(raw or "")
        for work in list(WORKS):
            if ref and str(work.get("mneme_id") or "") == ref:
                return work
        raise LookupError("Obra não encontrada. Atualize a página.")

    def do_GET(self):
        if self.path == "/healthz":
            return self._json(200, {"ok": True})
        if not self._host_ok():
            return self._json(403, {"erro": "Host não permitido."})
        parsed=urlparse(self.path); p=[unquote(x) for x in parsed.path.split("/") if x]
        try:
            if parsed.path=="/api/leitura/posicao":
                from urllib.parse import parse_qs
                qs=parse_qs(parsed.query); work=self._work(qs.get("obra",[""])[0])
                chapter_num=str(qs.get("numero",[""])[0]); return self._json(200,_reading_for(work).get("positions",{}).get(chapter_num,{}))
            if parsed.path in ("/api/avisos/resumo", "/api/avisos", "/api/atividades"):
                from urllib.parse import parse_qs
                qs={k:v[0] for k,v in parse_qs(parsed.query).items()}
                if parsed.path=="/api/avisos/resumo": return self._json(200,_events().summary())
                days=int(qs.get("dias") or 0)
                if parsed.path=="/api/avisos":
                    return self._json(200,{"itens":_events().notifications(qs.get("severidade"),qs.get("categoria"),days)})
                return self._json(200,{"itens":_events().runs(qs.get("tipo"),days)})
            if p==["logo.png"] and LOGO.is_file(): return self._send(200,LOGO.read_bytes(),"image/png","public, max-age=86400")
            if len(p)==3 and p[0]=="static" and p[1] in ("css","js") and STATIC_RE.match(p[2]):
                asset=STATIC_ROOT/p[1]/p[2]
                if asset.is_file(): return self._send(200,asset.read_bytes(),STATIC_TYPES[asset.suffix],"no-cache")
            if p==["favicon.png"] and FAVICON.is_file(): return self._send(200,FAVICON.read_bytes(),"image/png","public, max-age=86400")
            if p==["api","fila"]:
                data=_queue_data()
                return self._json(200,{**data,"tasks":[t for t in data["tasks"] if t["status"] in WAITING_STATUSES|{"failed"}]})
            if len(p)==2 and p[0]=="capa":
                work=self._work(p[1]); filename=Path(str(_metadata_for(work).get("cover_file",""))).name
                file_path=COVERS/filename if filename else None
                if file_path and file_path.is_file(): return self._send(200,file_path.read_bytes(),MIME.get(file_path.suffix.lower(),"image/png"),"public, max-age=86400")
                return self._json(404,{"erro":"Capa local não encontrada."})
            if not p:
                html = HTML.read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if p == ["api", "estado"]:
                return self._json(200, state_snapshot())
            if p == ["api", "fontes"]:
                return self._json(200, {"sources": SOURCE_MANAGER.list_sources(), "backups": SOURCE_MANAGER.backups(),
                    "plugin_errors": PLUGIN_LOAD_REPORT["errors"],
                    "adapters": [{"id": a.source_id, "name": a.display_name, "catalog_search": a.supports_catalog_search} for a in SOURCE_REGISTRY.all()],
                    "execution_policy": {"engines": ["native", "playwright"], "playwright_headless": False, "playwright_visible": True, "fallback_default": True},
                    "plugin_report": PLUGIN_LOAD_REPORT})
            if p == ["api", "download"]:
                return self._json(200, {"rodando": bool(JOBS), "fila_ativa": _queue_active(), "jobs": _download_jobs()})
            if len(p) == 3 and p[:2] == ["api", "metadados"]:
                return self._json(200, _with_cover(_metadata_for(self._work(p[2])), p[2]))
            if len(p) == 3 and p[:2] == ["api", "obra"]:
                return self._json(200, chapter_list(self._work(p[2])))
            if len(p) == 4 and p[:2] == ["api", "leitor"] and CHAPTER_RE.match(p[3]):
                work = self._work(p[2]); folder_path = core.work_root(work) / p[3]
                expected = next((c.get("pageCount") for c in core.load_chapters(work)
                                 if core.chapter_folder_name(core.number_key(c["numero"])) == p[3]), None)
                total, missing = core.chapter_pages(folder_path, expected) if folder_path.is_dir() else (0, [])
                return self._json(200, {"arquivos": image_list(folder_path), "total": total, "ausentes": missing})
            if len(p) in (4, 5) and p[:2] == ["api", "novel"] and CHAPTER_RE.match(p[3]) and (len(p) == 4 or p[4] == "comentarios"):
                work = self._work(p[2])
                if _adapter_for(work).content_kind != "text": raise LookupError("Obra sem texto local.")
                folder_path = core.work_root(work) / p[3]
                if len(p) == 5:
                    d = _adapter_for(work).read_comments(folder_path)
                    return self._json(200, d) if d is not None else self._json(404, {"erro": "Comentários não baixados para este capítulo."})
                ok, reason_text = _adapter_for(work).validate_text(folder_path)
                if not ok: return self._json(404, {"erro": "Texto deste capítulo não está disponível localmente (" + reason_text + ")."})
                adapter = _adapter_for(work)
                d = adapter.read_text_content(folder_path); d["tem_comentarios"] = (folder_path / str(adapter.comments_filename or "comentarios.json")).is_file()
                return self._json(200, d)
            if len(p) == 4 and p[0] == "img" and CHAPTER_RE.match(p[2]) and IMAGE_RE.match(p[3]):
                file_path = core.work_root(self._work(p[1])) / p[2] / p[3]
                if file_path.is_file():
                    return self._send(200, file_path.read_bytes(), MIME[file_path.suffix.lower()], "public, max-age=3600")
            self._json(404, {"erro": "Não encontrado."})
        except (LookupError, ValueError):
            self._json(404, {"erro": "Não encontrado."})
        except Exception as e:
            self._json(500, {"erro": f"{type(e).__name__}: {e}"})

    def do_POST(self):
        if not self._host_ok() or not hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self._json(403, {"erro": "Requisição não autorizada."})
        origin = self.headers.get("Origin")
        if origin and origin not in self.server.origin_hosts:
            return self._json(403, {"erro": "Origem não permitida."})
        try:
            n = int(self.headers.get("Content-Length", 0))
            limit = 128_000 if urlparse(self.path).path == "/api/metadados/salvar" else 10_000
            if n < 0 or n > limit: return self._json(413, {"erro": f"Corpo excede o limite de {limit // 1000} KB."})
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json": return self._json(415, {"erro":"Content-Type deve ser application/json."})
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"erro": "Corpo inválido."})
        route = urlparse(self.path).path
        if route == "/api/cache/capas/limpar":
            try: code, obj = 200, _clear_cover_cache()
            except Exception as e: code, obj = 500, {"erro": f"Não foi possível limpar o cache de capas: {e}"}
        elif route == "/api/explorar/buscar":
            try:
                code, obj = 200, _search_unified_catalog(body.get("query"), str(body.get("source") or "all"))
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route == "/api/fontes/adicionar":
            try:
                result = SOURCE_MANAGER.add({
                    "id": body.get("id"), "name": body.get("name"),
                    "base_url": body.get("base_url"), "language": body.get("language", "pt-BR"),
                    "adapter_id": None, "enabled": True, "status": "needs_adapter", "capabilities": [],
                    "engine": body.get("engine", "native"),
                    "fallback_playwright": body.get("fallback_playwright", True),
                })
                code, obj = 201, {"ok": True, **result, "aviso": "Fonte cadastrada. A inspeção identifica sinais técnicos, mas um adaptador específico ainda é necessário para pesquisar e baixar obras."}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route == "/api/fontes/atualizar":
            try:
                source_id = str(body.get("id") or "")
                changes = {k: body[k] for k in ("name", "base_url", "language", "enabled", "engine", "fallback_playwright") if k in body}
                current_source = SOURCE_MANAGER.get(source_id)
                if "base_url" in changes and current_source and current_source.get("adapter_id"):
                    current_adapter = _adapter_by_id(current_source["adapter_id"])
                    if not current_adapter.matches_url(changes["base_url"]):
                        raise ValueError("A nova URL não é reconhecida pelo adaptador vinculado. Desvincule ou implemente outro adaptador antes de alterar o domínio.")
                if "adapter_id" in body:
                    adapter_id = str(body.get("adapter_id") or "").strip().lower()
                    adapter = _adapter_by_id(adapter_id)
                    if adapter_id != source_id:
                        raise ValueError("O ID da fonte precisa ser igual ao source_id exportado pelo adaptador. Cadastre novamente usando esse mesmo identificador.")
                    current = SOURCE_MANAGER.get(source_id)
                    target_url = str(body.get("base_url") or (current or {}).get("base_url") or "")
                    if not adapter.matches_url(target_url):
                        raise ValueError("O adaptador selecionado não reconhece o domínio desta fonte.")
                    changes["adapter_id"] = adapter_id
                    changes["status"] = "ready"
                result = SOURCE_MANAGER.update(source_id, changes)
                code, obj = 200, {"ok": True, **result}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route == "/api/fontes/remover":
            try:
                result = SOURCE_MANAGER.remove(str(body.get("id") or ""))
                code, obj = 200, {"ok": True, **result}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route == "/api/fontes/restaurar":
            try:
                result = SOURCE_MANAGER.restore(str(body.get("backup") or ""))
                code, obj = 200, {"ok": True, **result}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route == "/api/fontes/inspecionar":
            try:
                code, obj = 200, {"ok": True, "inspection": inspect_source(str(body.get("base_url") or ""))}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route == "/api/fontes/diagnosticar":
            try:
                from mneme.sources.diagnostics import generate_report
                code, obj = 200, {"ok": True, "relatorio": generate_report(str(body.get("base_url") or ""))}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route in ("/api/config/ler", "/api/config/salvar"):
            try:
                from mneme.sources import source_settings
                if route.endswith("salvar"):
                    source_settings.save_settings(body.get("fonte"), body.get("valores") or {})
                code, obj = 200, {"ok": True, "fontes": source_settings.list_settings()}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif route == "/api/fila/iniciar":
            try:
                with QUEUE_LOCK:
                    data=q.load_queue(QUEUE_FILE,recover=False); pending_tasks=q.pending_tasks_of(data)
                    if not pending_tasks: raise ValueError("Não há tarefas pendentes para executar.")
                    HELD.clear(); errors=[]
                    for waiting in pending_tasks:
                        try: _task_controller(waiting).ensure_allowed()
                        except core.PersistentBlockError as exc: HELD.add(_task_source(waiting)); errors.append(exc)
                    if all(_task_source(t) in HELD for t in pending_tasks): raise errors[0]
                    globals()["QUEUE_ENABLED"]=True
                _ensure_queue_worker(); QUEUE_WAKE.set(); code,obj=200,{"ok":True}
            except Exception as e: code,obj=409,{"erro":str(e)}
        elif route == "/api/fila/repetir-falhas":
            try:
                with QUEUE_LOCK:
                    data=q.load_queue(QUEUE_FILE,recover=False); failed=[t for t in data["tasks"] if t.get("status")=="failed"]
                    for t in failed: q.update_status(data,t["id"],"pending",None)
                    q.save_queue(QUEUE_FILE,data)
                code,obj=200,{"ok":True,"reprogramadas":len(failed)}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/fila/cancelar-atual":
            try:
                with QUEUE_LOCK:
                    jobs=_jobs_for(str(body.get("fonte") or "").casefold())
                    if not jobs: raise ValueError("Não há download ativo.")
                    for job in jobs:
                        job["preempt"]=False; job["control"].cancel.set()
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/fila/pausar":
            code,obj=_pause_downloads(body)
        elif route == "/api/fila/adicionar":
            code,obj=_add_queue_task(body)
        elif route == "/api/fila/baixar-agora":
            code,obj=_download_now(body)
        elif route == "/api/avisos/ler":
            try:
                if body.get("todas") is True: _events().mark_read()
                else: _events().mark_read(int(body.get("id")))
                code,obj=200,{"ok":True}
            except (ValueError,TypeError) as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/fila/limpar":
            try:
                with QUEUE_LOCK:
                    data=q.load_queue(QUEUE_FILE,recover=False)
                    before_state=len(data["tasks"]); data["tasks"]=[t for t in data["tasks"] if t["status"]=="running"]
                    q.save_queue(QUEUE_FILE,data); PRIORITY.clear(); globals()["QUEUE_ENABLED"]=False; HELD.clear(); LAST.clear()
                code,obj=200,{"ok":True,"removidas":before_state-len(data["tasks"])}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/capitulos/apagar":
            code,obj=_delete_chapter(body)
        elif route == "/api/obras/apagar":
            code,obj=_delete_work(body)
        elif route == "/api/fila/cancelar":
            try:
                tid=str(body.get("id",""))
                with QUEUE_LOCK:
                    data=q.load_queue(QUEUE_FILE,recover=False); task=next((t for t in data["tasks"] if t.get("id")==tid),None)
                    if not task or task.get("status") not in {"pending","interrupted","paused_limit"}: raise ValueError("A tarefa não pode ser cancelada neste estado.")
                    q.update_status(data,tid,"cancelled",{"reason":"cancelled_by_user"}); q.clear_finished(data); q.save_queue(QUEUE_FILE,data)
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/fila/mover":
            try:
                tid=str(body.get("id","")); delta=int(body.get("delta",0))
                with QUEUE_LOCK:
                    data=q.load_queue(QUEUE_FILE,recover=False); items=data["tasks"]
                    slots=[n for n,t in enumerate(items) if t["status"] in WAITING_STATUSES|{"failed"}]
                    k=next((k for k,n in enumerate(slots) if items[n].get("id")==tid),None)
                    if k is None or delta not in (-1,1) or not 0<=k+delta<len(slots): raise ValueError("Não é possível mover a tarefa.")
                    i,j=slots[k],slots[k+delta]
                    items[i],items[j]=items[j],items[i]; q.save_queue(QUEUE_FILE,data)
                    order_index=[t["id"] for t in items]; PRIORITY.sort(key=lambda x: order_index.index(x) if x in order_index else len(order_index))
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/obras/adicionar":
            try:
                info=_map_from_url(body.get("url","")); new_source=info.get("fonte","lycantoons")
                if any((str(x.get("id"))==str(info["id"]) or x.get("slug")==info["slug"]) and x.get("fonte","lycantoons")==new_source for x in WORKS): raise ValueError("Esta obra já está cadastrada.")
                meta_inicial=info.pop("metadados",None); notice=info.pop("aviso",None)
                info["pasta"]=core.safe_folder_name(info["nome"],info["slug"]); info["diretorio"]=str((core.WORKS_ROOT/info["pasta"]).resolve()); info["mneme_id"]=uuid.uuid4().hex
                core.save_map(info); info.pop("capitulos",None); WORKS.append(info); core.save_catalog(WORKS)
                if meta_inicial: _save_initial_metadata(info,meta_inicial)
                code,obj=200,{"ok":True,"obra":info,"aviso":notice}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}","detalhe":_add_error_report(e,body.get("url",""))}
        elif route == "/api/obras/atualizar-mapa":
            try: code,obj=200,_refresh_map(H._work(body.get("obra")))
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif route == "/api/obras/comentarios":
            try:
                work=H._work(body.get("obra"))
                if not _adapter_for(work).supports_comments: raise ValueError("Comentários não estão disponíveis para esta fonte.")
                if not isinstance(body.get("ativo"),bool): raise ValueError("Valor inválido.")
                work["baixar_comentarios"]=body["ativo"]; core.save_catalog(WORKS); code,obj=200,{"ok":True,"ativo":body["ativo"]}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/obras/remover":
            try:
                work = H._work(body.get("obra"))
                if body.get("confirmacao")!=work.get("nome"): raise ValueError("Confirmação do nome da obra não corresponde.")
                core.mark_removed(work); WORKS.remove(work); core.save_catalog(WORKS); code,obj=200,{"ok":True,"arquivos_preservados":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/obras/abrir-pasta":
            try:
                folder=core.work_root(H._work(body.get("obra"))).resolve()
                if not folder.is_dir(): raise ValueError("Pasta da obra não existe.")
                webbrowser.open(folder.as_uri()); code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/integridade/verificar":
            try:
                complete_list,incomplete,without_data=_source_adapter(H._work(body.get("obra"))).verify_work(H._work(body.get("obra")),detailed=True)
                code,obj=200,{"ok":True,"completos":complete_list,"incompletos":incomplete,"sem_dados":without_data}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif route == "/api/integridade/reconciliar":
            try:
                result=_source_adapter(H._work(body.get("obra"))).reconcile_work(H._work(body.get("obra")),apply=body.get("aplicar") is True)
                code,obj=200,{"ok":True,"capitulos":len(result),"problemas":sum(1 for _,r,err in result if err or (r and r.get("faltantes_ou_invalidos")))}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif route == "/api/baixar":
            code, obj = _add_queue_task(body)
        elif route == "/api/liberar":
            code, obj = unblock(body)
        elif route == "/api/leitura/marcar":
            try:
                work = H._work(body.get("obra"))
                chapter_num = str(body.get("numero", "")).strip()
                is_read = body.get("lido")
                if not chapter_num or not isinstance(is_read, bool):
                    raise ValueError("Capítulo ou estado de leitura inválido.")
                valid = {str(core.number_key(c["numero"])) for c in core.load_chapters(work)}
                if chapter_num not in valid:
                    raise ValueError("Capítulo não encontrado nesta obra.")
                with READ_LOCK:
                    data = _load_reading()
                    item = data.setdefault(_reading_key(work), {"read": [], "last_opened": None, "last_read": None, "positions": {}})
                    read = {str(x) for x in item.get("read", [])}
                    if is_read:
                        read.add(chapter_num)
                    else:
                        read.discard(chapter_num)
                    item["read"] = sorted(read, key=lambda x: (float(x.split("_")[0]), x))
                    item["last_read"] = item["read"][-1] if item["read"] else None
                    _save_reading(data)
                code, obj = 200, {"ok": True, "lido": is_read}
            except (ValueError, TypeError, LookupError) as e:
                code, obj = 400, {"erro": str(e) or "Obra/capítulo inválido."}
        elif route == "/api/leitura/ultimo":
            try:
                work = H._work(body.get("obra"))
                chapter_num = str(body.get("numero", "")).strip()
                with READ_LOCK:
                    data = _load_reading()
                    item = data.setdefault(_reading_key(work), {"read": [], "last_opened": None, "last_read": None, "positions": {}})
                    item["last_opened"] = chapter_num
                    _save_reading(data)
                code, obj = 200, {"ok": True}
            except (ValueError, TypeError, LookupError) as e:
                code, obj = 400, {"erro": str(e) or "Obra inválida."}
        elif route == "/api/leitura/marcar-lote":
            try:
                work = H._work(body.get("obra")); nums=body.get("numeros"); is_read=body.get("lido")
                if not isinstance(nums,list) or len(nums)>500 or not isinstance(is_read,bool): raise ValueError("Lista ou estado inválido.")
                valid={str(core.number_key(c["numero"])) for c in core.load_chapters(work)}; clean={str(x) for x in nums}
                if not clean.issubset(valid): raise ValueError("Há capítulos que não pertencem à obra.")
                with READ_LOCK:
                    data=_load_reading(); item=data.setdefault(_reading_key(work),{"read":[],"last_opened":None,"last_read":None,"positions":{}})
                    read={str(x) for x in item.get("read",[])}
                    if is_read: read.update(clean)
                    else: read.difference_update(clean)
                    item["read"]=sorted(read,key=lambda x:(float(x.split("_")[0]),x)); item["last_read"]=item["read"][-1] if item["read"] else None
                    _save_reading(data)
                code,obj=200,{"ok":True,"alterados":len(clean)}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/leitura/posicao":
            try:
                work = H._work(body.get("obra")); chapter_num=str(body.get("numero","")).strip(); ratio=float(body.get("scroll_ratio",0))
                valid={str(core.number_key(c["numero"])) for c in core.load_chapters(work)}
                if chapter_num not in valid or not 0<=ratio<=1: raise ValueError("Posição inválida.")
                with READ_LOCK:
                    data=_load_reading(); item=data.setdefault(_reading_key(work),{"read":[],"last_opened":None,"last_read":None,"positions":{}})
                    item.setdefault("positions",{})[chapter_num]={"scroll_ratio":ratio}; _save_reading(data)
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif route == "/api/metadados/buscar":
            search_term = str(body.get("query", "")).strip()[:120]; prov = str(body.get("provider") or "anilist")
            provider_names = {"anilist": "AniList", "anilist_novel": "AniList (novels)", "jikan": "MyAnimeList", "illusia": "Illusia"}
            if prov not in provider_names:
                code, obj = 400, {"erro": "Fonte de metadados desconhecida."}
            elif not search_term and prov != "illusia":
                code, obj = 400, {"erro": "Informe o nome da obra para pesquisar."}
            else:
                try:
                    if prov == "anilist": res = _anilist_search(search_term)
                    elif prov == "anilist_novel": res = _anilist_search(search_term, True)
                    elif prov == "jikan": res = _jikan_search(search_term)
                    else: res = _illusia_meta(H._work(body.get("obra")))
                    code, obj = 200, {"results": res}
                except Exception as e:
                    code, obj = 502, {"erro": f"Não foi possível consultar {provider_names[prov]}: {type(e).__name__}: {e}"}
        elif route == "/api/metadados/salvar":
            try:
                work = H._work(body.get("obra"))
                meta = body.get("metadata")
                if not isinstance(meta, dict):
                    raise ValueError("Metadados inválidos.")
                # Whitelist dos campos persistidos; valores externos nunca viram código/HTML.
                allowed = ("provider", "provider_id", "title", "title_english", "title_native",
                           "description", "cover_url", "banner_url", "genres", "year",
                           "chapters", "volumes", "format", "country", "author", "artist", "source_url", "content_type", "category", "default_language", "translator", "status")
                clean = {k: meta.get(k) for k in allowed if k in meta}
                clean["genres"] = [str(x)[:80] for x in clean.get("genres", []) if x][:30]
                for key in allowed:
                    if key in clean and isinstance(clean[key], str):
                        clean[key] = clean[key][:12000 if key == "description" else 1000]
                with META_LOCK:
                    data = _load_metadata(); prev = data.get(_meta_key(work), {})
                    prev = prev if isinstance(prev, dict) else {}
                    same = prev.get("cover_file") and prev.get("cover_url") == clean.get("cover_url") \
                        and (COVERS / Path(str(prev["cover_file"])).name).is_file()
                    if same: clean["cover_file"] = prev["cover_file"]
                    else: clean = _cache_cover(clean, work)
                    data[_meta_key(work)] = clean
                    _save_metadata(data)
                notice = None
                if clean.get("cover_url") and not clean.get("cover_file"):
                    notice = "A capa não foi baixada: só são aceitas capas (https) de AniList, MyAnimeList e Illusia."
                code, obj = 200, {**_with_cover(clean, _work_ref(work)), "aviso": notice}
            except (ValueError, TypeError, LookupError) as e:
                code, obj = 400, {"erro": str(e) or "Obra/metadados inválidos."}
        else:
            code, obj = 404, {"erro": "Não encontrado."}
        self._json(code, obj)


def main():
    global WORKS
    try:
        snapshot_state(core.ROOT)
        trash.purge(core.ROOT)
        _record(lambda e: e.recover())
    except OSError as exc:
        print(f"AVISO: não foi possível copiar os registros: {exc}")
    WORKS = core.load_catalog()
    changed = False
    for work in WORKS:
        if not work.get("mneme_id"):
            work["mneme_id"] = uuid.uuid4().hex
            changed = True
    if changed:
        core.save_catalog(WORKS)
    try:
        data = q.load_queue(QUEUE_FILE)  # recupera tarefas "running" de uma sessão anterior (somente aqui)
        if q.clear_finished(data): q.save_queue(QUEUE_FILE, data)
    except ValueError as exc: print(f"AVISO: {exc}")
    host, ports, extra = server_settings()
    srv = None
    for port in ports:
        try:
            srv = ThreadingHTTPServer((host, port), H)
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit(f"Porta indisponível: {ports[0]} a {ports[-1]}.")
    threading.Thread(target=_cache_missing_covers, daemon=True, name="mneme-capas").start()
    srv.hosts, srv.origin_hosts = allowed_names(port, extra)
    url = f"http://127.0.0.1:{port}/"
    local = host in LOOPBACK
    print(f"Interface web em {url}" + (" (somente neste computador)." if local else f" (escutando em {host}).") + " Ctrl+C para encerrar.")
    if local and os.environ.get("MNEME_NO_BROWSER") != "1":
        webbrowser.open(url)

    def stop(*_):
        # shutdown() precisa vir de outra thread que não a do serve_forever.
        threading.Thread(target=srv.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    print("\nEncerrado.")


if __name__ == "__main__":
    main()
