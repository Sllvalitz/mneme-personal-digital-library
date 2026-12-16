#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Interface web local do Μνήμη (somente 127.0.0.1).

Reaproveita mneme/core/engine.py sem alterá-lo: mesmos limites de consumo,
mesmo bloqueio persistente e mesma validação de imagens. Não contorna bloqueios.
"""
import contextlib
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import shutil
import tempfile
import hashlib
import hmac
import io
import html
import json
import re
import secrets
import uuid
import threading
import time
import webbrowser
import urllib.request
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from mneme.core import layout
layout.prepare_layout()
from mneme.core import engine as g
from mneme.core import task_queue as q
from mneme.sources.builtin import illusia as fi
from mneme.sources.builtin import lycantoons
from mneme.sources import build_registry
from mneme.sources.manager import SourceManager
from mneme.sources.discovery import inspect_source
from mneme.sources.catalog import group_candidates, normalize_title

SOURCE_REGISTRY = build_registry(g)
PLUGIN_LOAD_REPORT = SOURCE_REGISTRY.load_plugins(Path(__file__).resolve().parents[1] / "sources" / "adapters", {"gerenciador": g, "illusia": fi})
SOURCE_MANAGER = SourceManager(
    g.ROOT / "fontes_registry.json", g.ROOT / "backups" / "fontes",
    builtins=(
        {"id": "lycantoons", "name": "LycanToons", "base_url": lycantoons.SITE, "language": "pt-BR", "adapter_id": "lycantoons", "status": "ready", "capabilities": ["catalog", "chapters", "images", "download", "integrity"]},
        {"id": "illusia", "name": "Illusia", "base_url": fi.SITE, "language": "pt-BR", "adapter_id": "illusia", "status": "ready", "capabilities": ["catalog", "chapters", "text", "comments", "download", "integrity"]},
    ),
)
BASE = Path(__file__).resolve().parents[2]
HTML = Path(__file__).resolve().parent / "static" / "index.html"
LOGO = BASE / "mneme-logo.png"
FAVICON = BASE / "mneme-favicon.png"
COVERS = g.ROOT / "covers"
QUEUE_FILE = Path(getattr(g, "FILA_PATH", BASE / "fila_tarefas.json"))
TOKEN = secrets.token_urlsafe(24)
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".avif": "image/avif", ".gif": "image/gif"}
RE_CAP = re.compile(r"^\d{3}(_\d+)?$")
RE_IMG = re.compile(r"^\d{4}\.(jpg|jpeg|png|webp|avif|gif)$", re.I)
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
       "style-src 'self' 'unsafe-inline'; img-src 'self' data: https://s4.anilist.co https://s3.anilist.co https://cdn.myanimelist.net https://illusia.com.br https://cdn.lycantoons.com; "
       "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
OBRAS = []
LOCK = threading.Lock()
META_FILE = g.ROOT / "mneme_metadados.json"
META_LOCK = threading.Lock()
READ_FILE = g.ROOT / "mneme_leitura.json"
READ_LOCK = threading.Lock()
QUEUE_LOCK = threading.RLock()
QUEUE_WAKE = threading.Event()
QUEUE_THREAD = None
QUEUE_ENABLED = False
# Cliques em "Baixar este capítulo": ids na ordem clicada. Fica só em memória,
# então nada baixa sozinho depois de reiniciar o programa.
PRIORITY = []
RUNNING = None      # tarefa que o worker está executando agora
PREEMPT_ID = None   # tarefa em lote pausada para dar lugar a um clique
ESPERANDO = {"pending", "interrupted", "paused_limit"}

def _atomic_json(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2); stream.write("\n")
            stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name): os.unlink(tmp_name)

def _load_reading():
    try:
        data=json.loads(READ_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError): return {}

def _save_reading(data): _atomic_json(READ_FILE,data)

def _work_key(obra):
    # mneme_id é global; IDs/slug das fontes são locais e podem colidir.
    mneme_id = obra.get("mneme_id")
    if mneme_id:
        return "work:" + str(mneme_id).strip().casefold()
    stable = obra.get("id") or obra.get("slug") or obra.get("pasta") or obra.get("nome")
    source = str(obra.get("fonte") or "lycantoons").strip().casefold()
    return "work:" + source + ":" + str(stable).strip().casefold()

def _reading_key(obra): return _work_key(obra)

def _reading_for(obra):
    with READ_LOCK:
        data=_load_reading(); key=_reading_key(obra)
        if key not in data:
            legacy=str(obra.get("nome","")).strip().casefold()
            if legacy in data and isinstance(data[legacy],dict):
                data[key]=data.pop(legacy); _save_reading(data)
        item=data.get(key,{})
        if not isinstance(item,dict): item={}
        return {"read":list(item.get("read",[])) if isinstance(item.get("read",[]),list) else [],
                "last_opened":item.get("last_opened"),"last_read":item.get("last_read"),
                "positions":item.get("positions",{}) if isinstance(item.get("positions",{}),dict) else {}}


def _meta_key(obra):
    return _work_key(obra)

def _load_metadata():
    try:
        data = json.loads(META_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def _save_metadata(data):
    _atomic_json(META_FILE, data)

def _metadata_for(obra):
    with META_LOCK:
        data=_load_metadata(); key=_meta_key(obra)
        if key not in data:
            legacy=str(obra.get("nome","")).strip().casefold()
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
    out, vistos = [], set()
    for i, (tipo, categoria) in enumerate((("novel", "web_novel"), ("lightnovel", "light_novel"))):
        if i: time.sleep(0.5)
        raw = _http_json("https://api.jikan.moe/v4/manga?" + urllib.parse.urlencode({"q": term, "type": tipo, "limit": 6}))
        for item in raw.get("data") or []:
            mid = item.get("mal_id")
            if mid in vistos: continue
            vistos.add(mid)
            jpg = (item.get("images") or {}).get("jpg") or {}
            desde = (((item.get("published") or {}).get("prop") or {}).get("from") or {}).get("year")
            nomes = lambda xs: [str(x.get("name")) for x in (xs or []) if x.get("name")]
            out.append({"provider": "MyAnimeList", "provider_id": mid, "title": item.get("title") or "",
                "title_english": item.get("title_english") or "", "title_native": item.get("title_japanese") or "",
                "description": _clean_text(item.get("synopsis")),
                "cover_url": jpg.get("large_image_url") or jpg.get("image_url") or "", "banner_url": "",
                "genres": nomes(item.get("genres")) + nomes(item.get("themes")), "year": desde,
                "chapters": item.get("chapters"), "volumes": item.get("volumes"),
                "format": item.get("type") or "", "country": "", "author": ", ".join(nomes(item.get("authors"))),
                "artist": "", "source_url": item.get("url") or "", "status": item.get("status") or "",
                "content_type": "novel", "category": categoria})
    return out


def _illusia_meta(obra):
    """Metadados da página da obra usando a política configurada para a fonte."""
    adapter = _adapter_for(obra)
    if adapter.content_kind != "text": raise ValueError("Esta obra não oferece metadados por extração textual.")
    source_config = SOURCE_MANAGER.get(adapter.source_id) or {}
    m = dict(adapter.obter_metadados(obra, engine=source_config.get("engine", "native"),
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

def _chapter_languages(chapter, obra=None):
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
        meta = _metadata_for(obra) if obra else {}
        fallback = meta.get("default_language") or (obra or {}).get("idioma_padrao")
        if not fallback and obra and "lycantoons.com" in str(obra.get("url", "")):
            fallback = "pt-BR"
        if fallback:
            result = [fallback]
    return result


def _content_type(obra):
    meta = _metadata_for(obra)
    value = meta.get("content_type") or obra.get("content_type") or "comics"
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
    nome = Path(str(meta.get("cover_file", ""))).name
    arq = COVERS / nome if nome else None
    if arq and arq.is_file(): return f"/capa/{i}?v={int(arq.stat().st_mtime)}"
    return None


def _with_cover(meta, i):
    out = dict(meta); u = _cover_url(i, out)
    if u: out["cover_local"] = u
    return out


def _salvar_meta_inicial(obra, meta):
    """Metadados vindos da própria fonte (ex.: Illusia), com a mesma lista de campos do editor manual."""
    allowed = ("provider", "provider_id", "title", "title_english", "title_native", "description", "cover_url",
               "banner_url", "genres", "year", "chapters", "volumes", "format", "country", "author", "artist",
               "source_url", "content_type", "category", "default_language", "translator", "status")
    clean = {k: meta.get(k) for k in allowed if k in meta}
    clean["genres"] = [str(x)[:80] for x in clean.get("genres", []) if x][:30]
    for k, v in list(clean.items()):
        if isinstance(v, str): clean[k] = v[:12000 if k == "description" else 1000]
    with META_LOCK:
        data = _load_metadata(); clean = _cache_cover(clean, obra)
        data[_meta_key(obra)] = clean; _save_metadata(data)


def _cache_cover(meta, obra):
    url = str(meta.get("cover_url") or "")
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in {"s4.anilist.co", "s3.anilist.co", "cdn.myanimelist.net", "illusia.com.br", "www.illusia.com.br"}:
            return meta
        if parsed.hostname.endswith("illusia.com.br"):
            fi.controlador().ensure_allowed()
        req = urllib.request.Request(url, headers={"User-Agent":"Mneme-Local/1.0"})
        with urllib.request.urlopen(req, timeout=12) as response:
            ct = response.headers.get("Content-Type", "").split(";")[0].lower()
            if ct not in {"image/jpeg", "image/png", "image/webp"}:
                return meta
            data = response.read(8_000_001)
        if len(data) > 8_000_000:
            return meta
        ext = {"image/jpeg":".jpg", "image/png":".png", "image/webp":".webp"}[ct]
        COVERS.mkdir(parents=True, exist_ok=True)
        safe = "capa_" + hashlib.sha256(_work_key(obra).encode("utf-8")).hexdigest()[:24]
        filename = safe + ext
        _atomic_bytes(COVERS / filename, data)
        meta["cover_file"] = filename
    except Exception:
        pass
    return meta


class LogBuffer(io.TextIOBase):
    """Captura a saída do download; '\\r' sobrescreve a linha atual (painel)."""
    def __init__(self):
        self.linhas, self.atual, self._l = [], "", threading.Lock()

    def write(self, s):
        with self._l:
            for ch in s:
                if ch == "\n":
                    if self.atual.strip():
                        self.linhas.append(self.atual.rstrip())
                    self.atual = ""
                elif ch == "\r":
                    self.atual = ""
                else:
                    self.atual += ch
            del self.linhas[:-300]
        return len(s)

    def flush(self):
        pass

    def snapshot(self):
        with self._l:
            return self.linhas[-60:], self.atual.strip()


DL = {"rodando": False, "obra": None, "resultado": None, "buf": LogBuffer()}


def imagens(pasta):
    if not pasta.is_dir():
        return []
    return sorted(f.name for f in pasta.glob("[0-9][0-9][0-9][0-9].*")
                  if f.suffix.lower() in MIME and f.stat().st_size > 0)


def _capitulos_texto(obra):
    base,saida=g.raiz_obra(obra),[]; reading=_reading_for(obra); read_numbers={str(x) for x in reading.get("read",[])}
    for c in g.carregar_caps(obra):
        n=g.chave(c["numero"]); pasta=base/g.pasta_cap(n); arq=pasta/str(_adapter_for(obra).text_filename or "texto.json")
        tem=arq.is_file() and arq.stat().st_size>0
        st="completo" if (tem and (pasta/".ok").exists()) else ("parcial" if tem else "pendente")
        saida.append({"numero":n,"pasta":pasta.name,"status":st,"baixadas":1 if tem else 0,"esperadas":1,
          "titulo":c.get("titulo") or "","idiomas":_chapter_languages(c,obra) or ["pt-BR"],"lido":str(n) in read_numbers,
          "palavras":c.get("palavras") or 0,"tem_comentarios":(pasta/str(_adapter_for(obra).comments_filename or "comentarios.json")).is_file()})
    return saida


def capitulos(obra):
    if _adapter_for(obra).content_kind == "text": return _capitulos_texto(obra)
    base,saida=g.raiz_obra(obra),[]; reading=_reading_for(obra); read_numbers={str(x) for x in reading.get("read",[])}
    for c in g.carregar_caps(obra):
        n=g.chave(c["numero"]); pasta=base/g.pasta_cap(n); imgs=imagens(pasta)
        st="completo" if (pasta/".ok").exists() else ("parcial" if imgs else "pendente")
        saida.append({"numero":n,"pasta":pasta.name,"status":st,"baixadas":len(imgs),
          "esperadas":c.get("pageCount"),"titulo":c.get("titulo") or "",
          "idiomas":_chapter_languages(c,obra) or ["pt-BR"],"lido":str(n) in read_numbers})
    return saida


def _adapter_for(obra):
    return SOURCE_REGISTRY.for_work(obra)


def _adapter_for_url(url):
    adapter = SOURCE_REGISTRY.for_url(url)
    config = SOURCE_MANAGER.get(adapter.source_id)
    if config is not None and not config.get("enabled", True):
        raise ValueError(f"A fonte {config.get('name') or adapter.display_name} está desativada.")
    return adapter


def _adapter_by_id(source_id):
    return SOURCE_REGISTRY.by_id(source_id)


def _block_info(ctrl):
    try:
        b=ctrl.block_state() or {}
        return {"ativo":b.get("blocked") is True,**{k:b.get(k) for k in ("http_status","blocked_at_utc","reason")}}
    except Exception as e: return {"ativo":True,"reason":str(e)}


def _mod_fonte(obra):
    return _adapter_for(obra)


def _controller_for(obra):
    return _adapter_for(obra).controlador()


def _work_for_task(task):
    source_id = task.get("source_id")
    candidates = [o for o in OBRAS
        if (str(o.get("id", "")) == str(task.get("work_id", ""))
            or str(o.get("slug", "")) == str(task.get("slug", "")))]
    if source_id:
        candidates = [o for o in candidates
            if str(o.get("fonte", "lycantoons")) == str(source_id)]
    return candidates[0] if len(candidates) == 1 else next(
        (o for o in candidates if str(o.get("id", "")) == str(task.get("work_id", ""))), None)


def _task_controller(task):
    obra = _work_for_task(task)
    return _controller_for(obra) if obra else g.REQUEST_CONTROLLER


def _baixar(obra, intervalo):
    """Encaminha o download ao adaptador registrado para a fonte da obra."""
    adapter = _adapter_for(obra)
    config = SOURCE_MANAGER.get(adapter.source_id)
    if config is not None and not config.get("enabled", True):
        raise ValueError(f"A fonte {config.get('name') or adapter.display_name} está desativada; reative-a para baixar.")
    return adapter.baixar(obra, intervalo, engine=(config or {}).get("engine", "native"),
                          fallback_playwright=(config or {}).get("fallback_playwright", True))


def estado():
    # Resumo leve: não varre todas as imagens a cada atualização do painel.
    obras=[]
    for i,o in enumerate(OBRAS):
        try:
            caps=g.carregar_caps(o); rd=_reading_for(o); meta=dict(_metadata_for(o)); ctype=_content_type(o); novel=_adapter_for(o).content_kind == "text"
            root=g.raiz_obra(o); numbers=[str(g.chave(c["numero"])) for c in caps]
            complete=0; available=0; languages=set()
            for cap in caps:
                number=str(g.chave(cap["numero"])); folder=root/g.pasta_cap(number)
                if novel:
                    has_text=(folder/str(_adapter_for(o).text_filename or "texto.json")).is_file()
                    if has_text: available+=1
                    if has_text and (folder/".ok").is_file(): complete+=1
                elif (folder/".ok").is_file(): complete+=1; available+=1
                elif folder.is_dir() and next(folder.glob("[0-9][0-9][0-9][0-9].*"),None): available+=1
                languages.update(_chapter_languages(cap,o))
            read_set={str(x) for x in rd.get("read",[])} & set(numbers)
            read_available=read_set & {str(g.chave(c["numero"])) for c in caps
                                       if (root/g.pasta_cap(g.chave(c["numero"]))).is_dir()}
            meta["category_label"]=_category_label(meta,ctype)
            u=_cover_url(i,meta)
            if u: meta["cover_local"]=u
            obras.append({"i":i,"id":str(o.get("id","")),"slug":o.get("slug"),"nome":o["nome"],
              "total":len(caps),"ok":complete,"local":available,"lidos":len(read_set),"nao_lidos":max(0,available-len(read_available)),
              "disponiveis":available,"read_pct":round(100*len(read_available)/max(1,available)),
              "last_opened":rd.get("last_opened"),"last_read":rd.get("last_read"),"languages":sorted(languages),
              "content_type":ctype,"metadata":meta,"fonte":_adapter_for(o).source_id,"fonte_nome":_adapter_for(o).display_name,"baixar_comentarios":bool(o.get("baixar_comentarios"))})
        except Exception as e:
            obras.append({"i":i,"id":str(o.get("id","")),"nome":o.get("nome","?"),"total":0,"ok":0,
                          "erro":str(e),"content_type":_content_type(o),"metadata":_metadata_for(o)})
    try: orc=g.DAILY_BUDGET.snapshot()
    except Exception as e: orc={"erro":str(e)}
    try:
        b=g.REQUEST_CONTROLLER.block_state() or {}
        bloq={"ativo":b.get("blocked") is True,**{k:b.get(k) for k in ("http_status","blocked_at_utc","reason")}}
    except Exception as e: bloq={"ativo":True,"reason":str(e)}
    fontes={}
    for adapter in SOURCE_REGISTRY.all():
        if not any(_adapter_for(o).source_id == adapter.source_id for o in OBRAS):
            continue
        try:
            fontes[adapter.source_id] = {"nome": adapter.display_name,
                "orcamento": adapter.orcamento().snapshot(),
                "bloqueio": _block_info(adapter.controlador())}
        except Exception as e:
            fontes[adapter.source_id] = {"nome": adapter.display_name, "erro": str(e),
                "bloqueio": {"ativo": True, "reason": str(e)}}
    return {"obras":obras,"orcamento":orc,"bloqueio":bloq,"rodando":DL["rodando"],"fila_ativa":_queue_active(),"fontes":fontes}


def _worker(obra, intervalo):
    try:
        with contextlib.redirect_stdout(DL["buf"]):
            DL["resultado"] = _baixar(obra, intervalo)
    except Exception as e:
        DL["resultado"] = {"status": "failed", "reason": f"{type(e).__name__}: {e}"}
    finally:
        DL["rodando"] = False



def _queue_data():
    with QUEUE_LOCK: return q.carregar_fila(QUEUE_FILE,recuperar=False)

def _queue_active():
    return QUEUE_ENABLED or bool(PRIORITY)

def _next_task(data):
    """Primeiro os capítulos clicados (na ordem); depois a fila, se iniciada."""
    pendentes = q.tarefas_pendentes(data)
    por_id = {t["id"]: t for t in pendentes}
    while PRIORITY:
        tid = PRIORITY.pop(0)
        if tid in por_id:
            return {**por_id[tid], "clicado": True}
    if QUEUE_ENABLED:
        if pendentes:
            return pendentes[0]
        globals()["QUEUE_ENABLED"] = False
    return None

def _preempt(task_id):
    """Pede o cancelamento cooperativo até o download em lote parar."""
    def insistir():
        while PREEMPT_ID == task_id and RUNNING and RUNNING.get("id") == task_id:
            g.CANCEL_DOWNLOAD.set()   # o adaptador limpa o sinal ao começar
            time.sleep(0.2)
    threading.Thread(target=insistir, daemon=True).start()

def _queue_worker():
    global RUNNING, PREEMPT_ID, QUEUE_ENABLED
    while True:
        task=None
        try:
            with QUEUE_LOCK:
                data=q.carregar_fila(QUEUE_FILE,recuperar=False)
                if not DL["rodando"]:
                    task=_next_task(data)
                    if task:
                        q.atualizar_status(data,task["id"],"running"); q.salvar_fila(QUEUE_FILE,data); RUNNING=task
            if task:
                obra=_work_for_task(task)
                if not obra: result={"status":"failed","reason":"obra_not_found"}
                else:
                    intervalo=(task["start"],task["end"]) if task.get("mode")=="intervalo" else None
                    DL.update(rodando=True,obra=obra["nome"],resultado=None,buf=LogBuffer())
                    try:
                        with contextlib.redirect_stdout(DL["buf"]): result=_baixar(obra,intervalo)
                    except Exception as exc: result={"status":"failed","reason":f"{type(exc).__name__}: {exc}"}
                    finally: DL["resultado"]=result; DL["rodando"]=False
                status=(result or {}).get("status","failed")
                mapped=status if status in {"completed","failed","paused_limit","cancelled"} else ("interrupted" if status=="blocked" else "failed")
                with QUEUE_LOCK:
                    pausada = PREEMPT_ID == task["id"] and mapped == "cancelled"
                    if pausada: mapped="pending"; result=None
                    PREEMPT_ID=None; RUNNING=None
                    data=q.carregar_fila(QUEUE_FILE,recuperar=False); q.atualizar_status(data,task["id"],mapped,result)
                    q.limpar_encerradas(data); q.salvar_fila(QUEUE_FILE,data)
                    if mapped in {"paused_limit","interrupted","cancelled"}:
                        QUEUE_ENABLED=False; PRIORITY.clear()
            else:
                QUEUE_WAKE.wait(1); QUEUE_WAKE.clear()
        except Exception as exc:
            DL["resultado"]={"status":"failed","reason":f"queue_error: {type(exc).__name__}: {exc}"}; DL["rodando"]=False
            QUEUE_ENABLED=False; PRIORITY.clear(); RUNNING=None; PREEMPT_ID=None
            try:
                if task:
                    with QUEUE_LOCK:
                        data=q.carregar_fila(QUEUE_FILE,recuperar=False); q.atualizar_status(data,task["id"],"failed",DL["resultado"]); q.salvar_fila(QUEUE_FILE,data)
            except Exception: pass
            QUEUE_WAKE.wait(2); QUEUE_WAKE.clear()

def _download_now(corpo):
    """Baixa um capítulo já, sem exigir "Iniciar fila"."""
    global PREEMPT_ID
    try:
        obra=H._obra(corpo.get("obra")); numero=str(g.chave(corpo.get("numero")))
        if numero not in {str(g.chave(c["numero"])) for c in g.carregar_caps(obra)}:
            raise ValueError("Capítulo não encontrado nesta obra.")
        _controller_for(obra).ensure_allowed()
    except g.PersistentBlockError as e: return 409,{"erro":str(e)}
    except (ValueError,TypeError,IndexError,KeyError,LookupError,RuntimeError) as e: return 400,{"erro":str(e)}
    with QUEUE_LOCK:
        data=q.carregar_fila(QUEUE_FILE,recuperar=False); tasks=data["tasks"]
        task=next((t for t in tasks if _mesma_obra(t,obra) and t.get("mode")=="intervalo"
                   and str(g.chave(t["start"]))==numero and str(g.chave(t["end"]))==numero), None)
        if task and (task["status"]=="running" or task["id"] in PRIORITY):
            return 200,{"ok":True,"repetido":True}
        if task: tasks.remove(task); task.update(status="pending",last_result=None); tasks.append(task)
        else: task=q.adicionar_tarefa(data,obra,"intervalo",numero,numero)
        # Na lista, fica logo após o que está rodando e os cliques anteriores.
        tasks.remove(task)
        frente=set(PRIORITY) | ({RUNNING["id"]} if RUNNING else set())
        pos=max((i+1 for i,t in enumerate(tasks) if t["id"] in frente), default=0)
        tasks.insert(pos,task); q.salvar_fila(QUEUE_FILE,data)
        PRIORITY.append(task["id"])
        na_frente=len(PRIORITY)-1
        if RUNNING and RUNNING.get("clicado"):
            na_frente+=1                      # outro clique: respeita a ordem
        elif RUNNING and PREEMPT_ID!=RUNNING["id"]:
            PREEMPT_ID=RUNNING["id"]; _preempt(PREEMPT_ID)   # lote cede a vez
    _ensure_queue_worker(); QUEUE_WAKE.set()
    return 200,{"ok":True,"na_frente":na_frente}

def _mesma_obra(task, obra):
    if str(task.get("source_id") or "lycantoons") != str(obra.get("fonte") or "lycantoons"): return False
    return any(str(obra.get(k) or "") and str(task.get(t) or "")==str(obra.get(k)) for t,k in (("work_id","id"),("slug","slug")))

def _cobre(task, numero=None):
    if numero is None or task.get("mode")!="intervalo": return True
    return float(task["start"]) <= float(numero) <= float(task["end"])

def _delete_chapter(corpo):
    """Apaga os arquivos locais de um capítulo. A marca de lido é mantida."""
    try:
        obra=H._obra(corpo.get("obra")); numero=str(g.chave(corpo.get("numero")))
        cap=next((c for c in g.carregar_caps(obra) if str(g.chave(c["numero"]))==numero), None)
        if cap is None: raise ValueError("Capítulo não encontrado nesta obra.")
        with QUEUE_LOCK:
            if RUNNING and _mesma_obra(RUNNING,obra) and _cobre(RUNNING,numero):
                return 409,{"erro":"Este capítulo está sendo baixado. Cancele o download ou aguarde terminar."}
            raiz=g.raiz_obra(obra); pasta=raiz/g.pasta_cap(numero)
            if pasta.is_dir(): shutil.rmtree(pasta)
            cache=raiz/"api_cache"/f"{Path(str(cap.get('id',''))).name}.json"
            if cache.is_file(): cache.unlink()
            data=q.carregar_fila(QUEUE_FILE,recuperar=False)
            data["tasks"]=[t for t in data["tasks"] if not (_mesma_obra(t,obra) and t.get("mode")=="intervalo"
                           and str(g.chave(t["start"]))==numero==str(g.chave(t["end"])))]
            q.salvar_fila(QUEUE_FILE,data)
        with READ_LOCK:
            lidos=_load_reading(); item=lidos.get(_reading_key(obra))
            if isinstance(item,dict) and item.get("positions",{}).pop(numero,None) is not None: _save_reading(lidos)
        return 200,{"ok":True}
    except (ValueError,TypeError,IndexError,KeyError,LookupError,RuntimeError,OSError) as e: return 400,{"erro":str(e)}

def _delete_work(corpo):
    """Exclusão completa: arquivos, capa, metadados, leitura, fila e catálogo."""
    try:
        obra=H._obra(corpo.get("obra"))
        if corpo.get("confirmacao")!=obra.get("nome"): raise ValueError("Confirmação do nome da obra não corresponde.")
        with QUEUE_LOCK:
            if RUNNING and _mesma_obra(RUNNING,obra):
                return 409,{"erro":"Há um download desta obra em andamento. Cancele-o antes de apagar."}
            # Só apaga uma subpasta direta de data/obras que não pertença a outra obra.
            nome=str(obra.get("pasta") or "").strip(); pasta=g.raiz_obra(obra)
            if not nome or pasta.resolve().parent != g.WORKS_ROOT.resolve():
                raise ValueError("Pasta da obra fora do local esperado; nada foi apagado.")
            if any(o is not obra and str(o.get("pasta","")).casefold()==nome.casefold() for o in OBRAS):
                raise ValueError("Outra obra usa a mesma pasta; nada foi apagado.")
            if pasta.is_dir(): shutil.rmtree(pasta)
            data=q.carregar_fila(QUEUE_FILE,recuperar=False)
            data["tasks"]=[t for t in data["tasks"] if not _mesma_obra(t,obra)]; q.salvar_fila(QUEUE_FILE,data)
        legado=str(obra.get("nome","")).strip().casefold()
        with META_LOCK:
            metas=_load_metadata()
            base="capa_"+hashlib.sha256(_work_key(obra).encode("utf-8")).hexdigest()[:24]
            capas={COVERS/(base+ext) for ext in (".jpg",".png",".webp")}
            for chave in (_meta_key(obra),legado):
                item=metas.pop(chave,None)
                if isinstance(item,dict) and item.get("cover_file"): capas.add(COVERS/Path(str(item["cover_file"])).name)
            _save_metadata(metas)
        for capa in capas:
            if capa.is_file(): capa.unlink()
        with READ_LOCK:
            lidos=_load_reading(); lidos.pop(_reading_key(obra),None); lidos.pop(legado,None); _save_reading(lidos)
        OBRAS.remove(obra); g.salvar_catalogo(OBRAS)
        return 200,{"ok":True}
    except (ValueError,TypeError,IndexError,KeyError,LookupError,OSError) as e: return 400,{"erro":str(e)}

def _ensure_queue_worker():
    global QUEUE_THREAD
    if QUEUE_THREAD is None or not QUEUE_THREAD.is_alive():
        QUEUE_THREAD=threading.Thread(target=_queue_worker,daemon=True,name="mneme-queue"); QUEUE_THREAD.start()

def _add_queue_task(corpo):
    try:
        idx=int(corpo.get("obra")); obra=OBRAS[idx]; ini,fim=corpo.get("inicio"),corpo.get("fim")
        if ini in (None,"") and fim in (None,""): mode="obra_inteira"
        else:
            if ini in (None,"") or fim in (None,""): raise ValueError("Informe capítulo inicial e final.")
            if float(ini)>float(fim): raise ValueError("O capítulo inicial deve ser menor ou igual ao final.")
            mode="intervalo"
        with QUEUE_LOCK:
            data=q.carregar_fila(QUEUE_FILE,recuperar=False); task=q.adicionar_tarefa(data,obra,mode,ini,fim); q.salvar_fila(QUEUE_FILE,data)
        return 200,{"ok":True,"task":task}
    except (ValueError,TypeError,IndexError,KeyError) as e: return 400,{"erro":str(e)}

def _relatorio_erro_adicao(exc, url):
    """Traduz a falha ao adicionar uma obra e registra o mesmo relatório no log."""
    diag = dict(getattr(exc, "diagnostico", {}))
    texto = f"{type(exc).__name__}: {exc}"
    low = texto.casefold()
    if diag.get("indicador"):
        causa = (f"A página carregada contém o termo \"{diag['indicador']}\". O Μνήμη procura esse termo no HTML inteiro, "
                 "então pode ser um alarme falso se a obra apareceu normalmente na janela.")
        sugestoes = ["Abra o endereço no seu navegador e veja se aparece alguma verificação.",
                     "Se aparecer, a recusa é real: espere e tente mais tarde.",
                     "Se a página abrir normal, envie este relatório para revisar a detecção."]
    elif "já está cadastrada" in low:
        causa, sugestoes = "A obra já existe no catálogo.", ["Procure por ela em Minha biblioteca."]
    elif any(t in low for t in ("http 403", "http 429", "http 503", "blockederror", "blockerror")):
        causa = "A fonte recusou o acesso."
        sugestoes = ["Veja em Downloads se há um bloqueio ativo e o prazo.", "Tente novamente mais tarde."]
    elif "idade" in low:
        causa, sugestoes = "A fonte pede confirmação de idade, que o Μνήμη não preenche.", ["Confira a página no seu navegador."]
    elif "playwright" in low or "executable" in low:
        causa = "O navegador de apoio (Playwright com Edge) não pôde ser usado."
        sugestoes = ["Confira se o Edge está instalado.", "Rode: pip install -r requirements.txt"]
    elif "connection" in low or "timeout" in low:
        causa, sugestoes = "Falha de rede ao consultar a fonte.", ["Confira a internet e se o site abre.", "Tente novamente."]
    else:
        causa = "Falha não reconhecida ao ler a obra."
        sugestoes = ["Confira se o link é da página da obra.", "Envie este relatório para análise."]
    detalhe = {"erro": texto, "url": diag.get("url") or url, "causa": causa, "sugestoes": sugestoes,
               "erro_nativo": getattr(exc, "erro_nativo", None), "http_status": diag.get("http_status"),
               "indicador": diag.get("indicador"), "trecho": diag.get("trecho"),
               "log": str(Path(g.ROOT) / g.CONFIG["logging"]["directory"] / "mneme.log")}
    g.log_event("error", "work_add_failed", "Falha ao adicionar obra: " + json.dumps(detalhe, ensure_ascii=False),
                error_type=type(exc).__name__, operation="adicionar_obra")
    return detalhe

def _map_from_url(link):
    adapter = _adapter_for_url(link)
    source_config = SOURCE_MANAGER.get(adapter.source_id) or {}
    info = adapter.obter_mapa(link, engine=source_config.get("engine", "native"),
                              fallback_playwright=source_config.get("fallback_playwright", True))
    info["fonte"] = adapter.source_id
    return info

def _refresh_map(obra):
    info=_map_from_url(obra["url"])
    if str(obra.get("id","")) and not str(obra.get("id","")).startswith("local:") and str(info["id"])!=str(obra["id"]):
        raise RuntimeError("O ID retornado não corresponde à obra cadastrada. Atualização cancelada.")
    info["pasta"]=obra["pasta"]; info["diretorio"]=str(g.raiz_obra(obra)); g.salvar_mapa(info)
    obra.update({"id":info["id"],"nome":info["nome"],"url":info["url"],"fonte":info.get("fonte", obra.get("fonte", "lycantoons"))}); g.salvar_catalogo(OBRAS)
    return {"ok":True,"capitulos":len(info["capitulos"]),"aviso":info.get("aviso")}

def iniciar(corpo):
    with LOCK:
        if DL["rodando"]:
            return 409, {"erro": "Já existe um download em andamento."}
        try:
            idx = int(corpo["obra"])
            if idx < 0:
                raise IndexError
            obra = OBRAS[idx]
        except (KeyError, ValueError, IndexError, TypeError):
            return 400, {"erro": "Obra inválida."}
        intervalo = None
        if corpo.get("inicio") not in (None, "") or corpo.get("fim") not in (None, ""):
            try:
                ini, fim = float(corpo["inicio"]), float(corpo["fim"])
            except (KeyError, ValueError, TypeError):
                return 400, {"erro": "Informe capítulo inicial e final válidos."}
            if ini > fim:
                return 400, {"erro": "O capítulo inicial deve ser menor ou igual ao final."}
            intervalo = (str(ini), str(fim))
        try:
            _controller_for(obra).ensure_allowed()
        except g.PersistentBlockError as e:
            return 409, {"erro": str(e)}
        DL.update(rodando=True, obra=obra["nome"], resultado=None, buf=LogBuffer())
        threading.Thread(target=_worker, args=(obra, intervalo), daemon=True).start()
    return 200, {"ok": True}


def liberar(corpo):
    if corpo.get("confirmacao") != "LIBERAR":
        return 400, {"erro": "Digite exatamente LIBERAR para registrar a liberação."}
    try:
        _adapter_by_id(str(corpo.get("fonte") or "lycantoons")).controlador().clear_block(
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
    if source_filter != "all" and source_filter not in configs:
        raise ValueError("Filtro de fonte desconhecido.")
    local = []
    for idx, work in enumerate(OBRAS):
        meta = _metadata_for(work)
        names = [work.get("nome", ""), meta.get("title", ""), meta.get("title_english", ""), meta.get("title_native", "")]
        work_source = str(work.get("fonte") or "lycantoons").casefold()
        if (source_filter == "all" or work_source == source_filter) and any(needle in normalize_title(name) for name in names if name):
            adapter = SOURCE_REGISTRY.by_id(work_source)
            local.append({"index": idx, "mneme_id": work.get("mneme_id"), "title": meta.get("title") or work.get("nome", "Obra sem título"),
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
        results = adapter.pesquisar_catalogo(term, engine=config.get("engine", "native"),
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


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, dados, tipo, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if tipo.startswith("text/html"):
            self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        self.wfile.write(dados)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _host_ok(self):
        return self.headers.get("Host", "") in self.server.hosts

    @staticmethod
    def _obra(raw):
        idx = int(raw)
        if idx < 0:
            raise LookupError("Obra inválida.")
        return OBRAS[idx]

    def do_GET(self):
        if not self._host_ok():
            return self._json(403, {"erro": "Host não permitido."})
        parsed=urlparse(self.path); p=[unquote(x) for x in parsed.path.split("/") if x]
        try:
            if parsed.path=="/api/leitura/posicao":
                from urllib.parse import parse_qs
                qs=parse_qs(parsed.query); idx=int(qs.get("obra",["-1"])[0]); obra=self._obra(str(idx))
                numero=str(qs.get("numero",[""])[0]); return self._json(200,_reading_for(obra).get("positions",{}).get(numero,{}))
            if p==["logo.png"] and LOGO.is_file(): return self._send(200,LOGO.read_bytes(),"image/png","public, max-age=86400")
            if p==["favicon.png"] and FAVICON.is_file(): return self._send(200,FAVICON.read_bytes(),"image/png","public, max-age=86400")
            if p==["api","fila"]:
                data=_queue_data()
                return self._json(200,{**data,"tasks":[t for t in data["tasks"] if t["status"] in ESPERANDO|{"failed"}]})
            if len(p)==2 and p[0]=="capa":
                idx=int(p[1]); obra=self._obra(str(idx)); filename=Path(str(_metadata_for(obra).get("cover_file",""))).name
                arq=COVERS/filename if filename else None
                if arq and arq.is_file(): return self._send(200,arq.read_bytes(),MIME.get(arq.suffix.lower(),"image/png"),"public, max-age=86400")
                return self._json(404,{"erro":"Capa local não encontrada."})
            if not p:
                html = HTML.read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if p == ["api", "estado"]:
                return self._json(200, estado())
            if p == ["api", "fontes"]:
                return self._json(200, {"sources": SOURCE_MANAGER.list_sources(), "backups": SOURCE_MANAGER.backups(),
                    "adapters": [{"id": a.source_id, "name": a.display_name, "catalog_search": a.supports_catalog_search} for a in SOURCE_REGISTRY.all()],
                    "execution_policy": {"engines": ["native", "playwright"], "playwright_headless": False, "playwright_visible": True, "fallback_default": True},
                    "plugin_report": PLUGIN_LOAD_REPORT})
            if p == ["api", "download"]:
                linhas, atual = DL["buf"].snapshot()
                return self._json(200, {"rodando": DL["rodando"], "fila_ativa": _queue_active(), "obra": DL["obra"], "linhas": linhas,
                                        "atual": atual, "resultado": DL["resultado"]})
            if len(p) == 3 and p[:2] == ["api", "metadados"]:
                return self._json(200, _with_cover(_metadata_for(self._obra(p[2])), int(p[2])))
            if len(p) == 3 and p[:2] == ["api", "obra"]:
                return self._json(200, capitulos(self._obra(p[2])))
            if len(p) == 4 and p[:2] == ["api", "leitor"] and RE_CAP.match(p[3]):
                return self._json(200, {"arquivos": imagens(g.raiz_obra(self._obra(p[2])) / p[3])})
            if len(p) in (4, 5) and p[:2] == ["api", "novel"] and RE_CAP.match(p[3]) and (len(p) == 4 or p[4] == "comentarios"):
                obra = self._obra(p[2])
                if _adapter_for(obra).content_kind != "text": raise LookupError("Obra sem texto local.")
                pasta = g.raiz_obra(obra) / p[3]
                if len(p) == 5:
                    d = _adapter_for(obra).ler_comentarios(pasta)
                    return self._json(200, d) if d is not None else self._json(404, {"erro": "Comentários não baixados para este capítulo."})
                ok, motivo = _adapter_for(obra).validar_texto(pasta)
                if not ok: return self._json(404, {"erro": "Texto deste capítulo não está disponível localmente (" + motivo + ")."})
                adapter = _adapter_for(obra)
                d = adapter.ler_texto(pasta); d["tem_comentarios"] = (pasta / str(adapter.comments_filename or "comentarios.json")).is_file()
                return self._json(200, d)
            if len(p) == 4 and p[0] == "img" and RE_CAP.match(p[2]) and RE_IMG.match(p[3]):
                arq = g.raiz_obra(self._obra(p[1])) / p[2] / p[3]
                if arq.is_file():
                    return self._send(200, arq.read_bytes(), MIME[arq.suffix.lower()], "public, max-age=3600")
            self._json(404, {"erro": "Não encontrado."})
        except (LookupError, ValueError):
            self._json(404, {"erro": "Não encontrado."})
        except Exception as e:
            self._json(500, {"erro": f"{type(e).__name__}: {e}"})

    def do_POST(self):
        if not self._host_ok() or not hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self._json(403, {"erro": "Requisição não autorizada."})
        origem = self.headers.get("Origin")
        if origem and origem not in self.server.origens:
            return self._json(403, {"erro": "Origem não permitida."})
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n < 0 or n > 10000: return self._json(413, {"erro":"Corpo excede o limite de 10 KB."})
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json": return self._json(415, {"erro":"Content-Type deve ser application/json."})
            corpo = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(corpo, dict):
                raise ValueError
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"erro": "Corpo inválido."})
        rota = urlparse(self.path).path
        if rota == "/api/cache/capas/limpar":
            try: code, obj = 200, _clear_cover_cache()
            except Exception as e: code, obj = 500, {"erro": f"Não foi possível limpar o cache de capas: {e}"}
        elif rota == "/api/explorar/buscar":
            try:
                code, obj = 200, _search_unified_catalog(corpo.get("query"), str(corpo.get("source") or "all"))
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota == "/api/fontes/adicionar":
            try:
                result = SOURCE_MANAGER.add({
                    "id": corpo.get("id"), "name": corpo.get("name"),
                    "base_url": corpo.get("base_url"), "language": corpo.get("language", "pt-BR"),
                    "adapter_id": None, "enabled": True, "status": "needs_adapter", "capabilities": [],
                    "engine": corpo.get("engine", "native"),
                    "fallback_playwright": corpo.get("fallback_playwright", True),
                })
                code, obj = 201, {"ok": True, **result, "aviso": "Fonte cadastrada. A inspeção identifica sinais técnicos, mas um adaptador específico ainda é necessário para pesquisar e baixar obras."}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota == "/api/fontes/atualizar":
            try:
                source_id = str(corpo.get("id") or "")
                changes = {k: corpo[k] for k in ("name", "base_url", "language", "enabled", "engine", "fallback_playwright") if k in corpo}
                current_source = SOURCE_MANAGER.get(source_id)
                if "base_url" in changes and current_source and current_source.get("adapter_id"):
                    current_adapter = _adapter_by_id(current_source["adapter_id"])
                    if not current_adapter.combina_url(changes["base_url"]):
                        raise ValueError("A nova URL não é reconhecida pelo adaptador vinculado. Desvincule ou implemente outro adaptador antes de alterar o domínio.")
                if "adapter_id" in corpo:
                    adapter_id = str(corpo.get("adapter_id") or "").strip().lower()
                    adapter = _adapter_by_id(adapter_id)
                    if adapter_id != source_id:
                        raise ValueError("O ID da fonte precisa ser igual ao source_id exportado pelo adaptador. Cadastre novamente usando esse mesmo identificador.")
                    current = SOURCE_MANAGER.get(source_id)
                    target_url = str(corpo.get("base_url") or (current or {}).get("base_url") or "")
                    if not adapter.combina_url(target_url):
                        raise ValueError("O adaptador selecionado não reconhece o domínio desta fonte.")
                    changes["adapter_id"] = adapter_id
                    changes["status"] = "ready"
                result = SOURCE_MANAGER.update(source_id, changes)
                code, obj = 200, {"ok": True, **result}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota == "/api/fontes/remover":
            try:
                result = SOURCE_MANAGER.remove(str(corpo.get("id") or ""))
                code, obj = 200, {"ok": True, **result}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota == "/api/fontes/restaurar":
            try:
                result = SOURCE_MANAGER.restore(str(corpo.get("backup") or ""))
                code, obj = 200, {"ok": True, **result}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota == "/api/fontes/inspecionar":
            try:
                code, obj = 200, {"ok": True, "inspection": inspect_source(str(corpo.get("base_url") or ""))}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota == "/api/fontes/diagnosticar":
            try:
                from mneme.sources.diagnostics import gerar_relatorio
                code, obj = 200, {"ok": True, "relatorio": gerar_relatorio(str(corpo.get("base_url") or ""))}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota in ("/api/config/ler", "/api/config/salvar"):
            try:
                from mneme.sources import source_settings
                if rota.endswith("salvar"):
                    source_settings.salvar(corpo.get("fonte"), corpo.get("valores") or {})
                code, obj = 200, {"ok": True, "fontes": source_settings.ler()}
            except Exception as e:
                code, obj = 400, {"erro": str(e)}
        elif rota == "/api/fila/iniciar":
            try:
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE,recuperar=False); pend=q.tarefas_pendentes(data)
                    if not pend: raise ValueError("Não há tarefas pendentes para executar.")
                    _task_controller(pend[0]).ensure_allowed()
                    globals()["QUEUE_ENABLED"]=True
                _ensure_queue_worker(); QUEUE_WAKE.set(); code,obj=200,{"ok":True}
            except Exception as e: code,obj=409,{"erro":str(e)}
        elif rota == "/api/fila/repetir-falhas":
            try:
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE,recuperar=False); failed=[t for t in data["tasks"] if t.get("status")=="failed"]
                    for t in failed: q.atualizar_status(data,t["id"],"pending",None)
                    q.salvar_fila(QUEUE_FILE,data)
                code,obj=200,{"ok":True,"reprogramadas":len(failed)}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/fila/cancelar-atual":
            try:
                if not DL["rodando"]: raise ValueError("Não há download ativo.")
                if not hasattr(g,"CANCEL_DOWNLOAD"): raise ValueError("O backend principal não oferece cancelamento cooperativo.")
                globals()["PREEMPT_ID"]=None; g.CANCEL_DOWNLOAD.set(); code,obj=200,{"ok":True}
            except Exception as e: code,obj=409,{"erro":str(e)}
        elif rota == "/api/fila/adicionar":
            code,obj=_add_queue_task(corpo)
        elif rota == "/api/fila/baixar-agora":
            code,obj=_download_now(corpo)
        elif rota == "/api/fila/limpar":
            try:
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE,recuperar=False)
                    antes=len(data["tasks"]); data["tasks"]=[t for t in data["tasks"] if t["status"]=="running"]
                    q.salvar_fila(QUEUE_FILE,data); PRIORITY.clear(); globals()["QUEUE_ENABLED"]=False; globals()["PREEMPT_ID"]=None
                code,obj=200,{"ok":True,"removidas":antes-len(data["tasks"])}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/capitulos/apagar":
            code,obj=_delete_chapter(corpo)
        elif rota == "/api/obras/apagar":
            code,obj=_delete_work(corpo)
        elif rota == "/api/fila/cancelar":
            try:
                tid=str(corpo.get("id",""))
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE,recuperar=False); task=next((t for t in data["tasks"] if t.get("id")==tid),None)
                    if not task or task.get("status") not in {"pending","interrupted","paused_limit"}: raise ValueError("A tarefa não pode ser cancelada neste estado.")
                    q.atualizar_status(data,tid,"cancelled",{"reason":"cancelled_by_user"}); q.limpar_encerradas(data); q.salvar_fila(QUEUE_FILE,data)
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/fila/mover":
            try:
                tid=str(corpo.get("id","")); delta=int(corpo.get("delta",0))
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE,recuperar=False); items=data["tasks"]
                    vagas=[n for n,t in enumerate(items) if t["status"] in ESPERANDO|{"failed"}]
                    k=next((k for k,n in enumerate(vagas) if items[n].get("id")==tid),None)
                    if k is None or delta not in (-1,1) or not 0<=k+delta<len(vagas): raise ValueError("Não é possível mover a tarefa.")
                    i,j=vagas[k],vagas[k+delta]
                    items[i],items[j]=items[j],items[i]; q.salvar_fila(QUEUE_FILE,data)
                    ordem=[t["id"] for t in items]; PRIORITY.sort(key=lambda x: ordem.index(x) if x in ordem else len(ordem))
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/obras/adicionar":
            try:
                info=_map_from_url(corpo.get("url","")); fonte_nova=info.get("fonte","lycantoons")
                if any((str(x.get("id"))==str(info["id"]) or x.get("slug")==info["slug"]) and x.get("fonte","lycantoons")==fonte_nova for x in OBRAS): raise ValueError("Esta obra já está cadastrada.")
                meta_inicial=info.pop("metadados",None); aviso=info.pop("aviso",None)
                info["pasta"]=g.nome_pasta_seguro(info["nome"],info["slug"]); info["diretorio"]=str((g.WORKS_ROOT/info["pasta"]).resolve()); info["mneme_id"]=uuid.uuid4().hex
                g.salvar_mapa(info); info.pop("capitulos",None); OBRAS.append(info); g.salvar_catalogo(OBRAS)
                if meta_inicial: _salvar_meta_inicial(info,meta_inicial)
                code,obj=200,{"ok":True,"obra":info,"aviso":aviso}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}","detalhe":_relatorio_erro_adicao(e,corpo.get("url",""))}
        elif rota == "/api/obras/atualizar-mapa":
            try: code,obj=200,_refresh_map(OBRAS[int(corpo.get("obra"))])
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif rota == "/api/obras/comentarios":
            try:
                obra=OBRAS[int(corpo.get("obra"))]
                if not _adapter_for(obra).supports_comments: raise ValueError("Comentários não estão disponíveis para esta fonte.")
                if not isinstance(corpo.get("ativo"),bool): raise ValueError("Valor inválido.")
                obra["baixar_comentarios"]=corpo["ativo"]; g.salvar_catalogo(OBRAS); code,obj=200,{"ok":True,"ativo":corpo["ativo"]}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/obras/remover":
            try:
                idx=int(corpo.get("obra")); obra=OBRAS[idx]
                if corpo.get("confirmacao")!=obra.get("nome"): raise ValueError("Confirmação do nome da obra não corresponde.")
                OBRAS.pop(idx); g.salvar_catalogo(OBRAS); code,obj=200,{"ok":True,"arquivos_preservados":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/obras/abrir-pasta":
            try:
                folder=g.raiz_obra(OBRAS[int(corpo.get("obra"))]).resolve()
                if not folder.is_dir(): raise ValueError("Pasta da obra não existe.")
                webbrowser.open(folder.as_uri()); code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/integridade/verificar":
            try:
                completos,incompletos,sem_dados=_mod_fonte(OBRAS[int(corpo.get("obra"))]).verificar_obra(OBRAS[int(corpo.get("obra"))],detalhado=True)
                code,obj=200,{"ok":True,"completos":completos,"incompletos":incompletos,"sem_dados":sem_dados}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif rota == "/api/integridade/reconciliar":
            try:
                result=_mod_fonte(OBRAS[int(corpo.get("obra"))]).reconciliar_obra(OBRAS[int(corpo.get("obra"))],aplicar=corpo.get("aplicar") is True)
                code,obj=200,{"ok":True,"capitulos":len(result),"problemas":sum(1 for _,r,err in result if err or (r and r.get("faltantes_ou_invalidos")))}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif rota == "/api/baixar":
            code, obj = _add_queue_task(corpo)
        elif rota == "/api/liberar":
            code, obj = liberar(corpo)
        elif rota == "/api/leitura/marcar":
            try:
                idx = int(corpo.get("obra"))
                obra = OBRAS[idx]
                numero = str(corpo.get("numero", "")).strip()
                lido = corpo.get("lido")
                if not numero or not isinstance(lido, bool):
                    raise ValueError("Capítulo ou estado de leitura inválido.")
                valid = {str(g.chave(c["numero"])) for c in g.carregar_caps(obra)}
                if numero not in valid:
                    raise ValueError("Capítulo não encontrado nesta obra.")
                with READ_LOCK:
                    data = _load_reading()
                    item = data.setdefault(_reading_key(obra), {"read": [], "last_opened": None, "last_read": None, "positions": {}})
                    read = {str(x) for x in item.get("read", [])}
                    if lido:
                        read.add(numero)
                    else:
                        read.discard(numero)
                    item["read"] = sorted(read, key=lambda x: (float(x.split("_")[0]), x))
                    item["last_read"] = item["read"][-1] if item["read"] else None
                    _save_reading(data)
                code, obj = 200, {"ok": True, "lido": lido}
            except (ValueError, TypeError, IndexError, KeyError) as e:
                code, obj = 400, {"erro": str(e) or "Obra/capítulo inválido."}
        elif rota == "/api/leitura/ultimo":
            try:
                idx = int(corpo.get("obra"))
                obra = OBRAS[idx]
                numero = str(corpo.get("numero", "")).strip()
                with READ_LOCK:
                    data = _load_reading()
                    item = data.setdefault(_reading_key(obra), {"read": [], "last_opened": None, "last_read": None, "positions": {}})
                    item["last_opened"] = numero
                    _save_reading(data)
                code, obj = 200, {"ok": True}
            except (ValueError, TypeError, IndexError, KeyError) as e:
                code, obj = 400, {"erro": str(e) or "Obra inválida."}
        elif rota == "/api/leitura/marcar-lote":
            try:
                idx=int(corpo.get("obra")); obra=OBRAS[idx]; nums=corpo.get("numeros"); lido=corpo.get("lido")
                if not isinstance(nums,list) or len(nums)>500 or not isinstance(lido,bool): raise ValueError("Lista ou estado inválido.")
                valid={str(g.chave(c["numero"])) for c in g.carregar_caps(obra)}; clean={str(x) for x in nums}
                if not clean.issubset(valid): raise ValueError("Há capítulos que não pertencem à obra.")
                with READ_LOCK:
                    data=_load_reading(); item=data.setdefault(_reading_key(obra),{"read":[],"last_opened":None,"last_read":None,"positions":{}})
                    read={str(x) for x in item.get("read",[])}
                    if lido: read.update(clean)
                    else: read.difference_update(clean)
                    item["read"]=sorted(read,key=lambda x:(float(x.split("_")[0]),x)); item["last_read"]=item["read"][-1] if item["read"] else None
                    _save_reading(data)
                code,obj=200,{"ok":True,"alterados":len(clean)}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/leitura/posicao":
            try:
                idx=int(corpo.get("obra")); obra=OBRAS[idx]; numero=str(corpo.get("numero","")).strip(); ratio=float(corpo.get("scroll_ratio",0))
                valid={str(g.chave(c["numero"])) for c in g.carregar_caps(obra)}
                if numero not in valid or not 0<=ratio<=1: raise ValueError("Posição inválida.")
                with READ_LOCK:
                    data=_load_reading(); item=data.setdefault(_reading_key(obra),{"read":[],"last_opened":None,"last_read":None,"positions":{}})
                    item.setdefault("positions",{})[numero]={"scroll_ratio":ratio}; _save_reading(data)
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/metadados/buscar":
            termo = str(corpo.get("query", "")).strip()[:120]; prov = str(corpo.get("provider") or "anilist")
            nomes_prov = {"anilist": "AniList", "anilist_novel": "AniList (novels)", "jikan": "MyAnimeList", "illusia": "Illusia"}
            if prov not in nomes_prov:
                code, obj = 400, {"erro": "Fonte de metadados desconhecida."}
            elif not termo and prov != "illusia":
                code, obj = 400, {"erro": "Informe o nome da obra para pesquisar."}
            else:
                try:
                    if prov == "anilist": res = _anilist_search(termo)
                    elif prov == "anilist_novel": res = _anilist_search(termo, True)
                    elif prov == "jikan": res = _jikan_search(termo)
                    else: res = _illusia_meta(OBRAS[int(corpo.get("obra"))])
                    code, obj = 200, {"results": res}
                except Exception as e:
                    code, obj = 502, {"erro": f"Não foi possível consultar {nomes_prov[prov]}: {type(e).__name__}: {e}"}
        elif rota == "/api/metadados/salvar":
            try:
                idx = int(corpo.get("obra"))
                obra = OBRAS[idx]
                meta = corpo.get("metadata")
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
                    data = _load_metadata(); prev = data.get(_meta_key(obra), {})
                    prev = prev if isinstance(prev, dict) else {}
                    same = prev.get("cover_file") and prev.get("cover_url") == clean.get("cover_url") \
                        and (COVERS / Path(str(prev["cover_file"])).name).is_file()
                    if same: clean["cover_file"] = prev["cover_file"]
                    else: clean = _cache_cover(clean, obra)
                    data[_meta_key(obra)] = clean
                    _save_metadata(data)
                aviso = None
                if clean.get("cover_url") and not clean.get("cover_file"):
                    aviso = "A capa não foi baixada: só são aceitas capas (https) de AniList, MyAnimeList e Illusia."
                code, obj = 200, {**_with_cover(clean, idx), "aviso": aviso}
            except (ValueError, TypeError, IndexError, KeyError) as e:
                code, obj = 400, {"erro": str(e) or "Obra/metadados inválidos."}
        else:
            code, obj = 404, {"erro": "Não encontrado."}
        self._json(code, obj)


def main():
    global OBRAS
    OBRAS = g.carregar_catalogo()
    changed = False
    for obra in OBRAS:
        if not obra.get("mneme_id"):
            obra["mneme_id"] = uuid.uuid4().hex
            changed = True
    if changed:
        g.salvar_catalogo(OBRAS)
    try:
        data = q.carregar_fila(QUEUE_FILE)  # recupera tarefas "running" de uma sessão anterior (somente aqui)
        if q.limpar_encerradas(data): q.salvar_fila(QUEUE_FILE, data)
    except ValueError as exc: print(f"AVISO: {exc}")
    srv = None
    for porta in range(8765, 8800):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", porta), H)
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit("Nenhuma porta livre entre 8765 e 8799.")
    srv.hosts = {f"127.0.0.1:{porta}", f"localhost:{porta}"}
    srv.origens = {f"http://{h}" for h in srv.hosts}
    url = f"http://127.0.0.1:{porta}/"
    print(f"Interface web em {url} (somente neste computador). Ctrl+C para encerrar.")
    webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrado.")


if __name__ == "__main__":
    main()
