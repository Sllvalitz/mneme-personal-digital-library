#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Interface web local do Μνήμη (somente 127.0.0.1).

Reaproveita gerenciador_lycantoons.py sem alterá-lo: mesmos limites de consumo,
mesmo bloqueio persistente e mesma validação de imagens. Não contorna bloqueios.
"""
import contextlib
import os
import tempfile
import hmac
import io
import json
import re
import secrets
import uuid
import threading
import webbrowser
import urllib.request
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import gerenciador_lycantoons as g
import fila_tarefas as q

BASE = Path(__file__).resolve().parent
HTML = BASE / "interface_web.html"
LOGO = BASE / "mneme-logo.png"
FAVICON = BASE / "mneme-favicon.png"
COVERS = BASE / "covers"
QUEUE_FILE = Path(getattr(g, "FILA_PATH", BASE / "fila_tarefas.json"))
TOKEN = secrets.token_urlsafe(24)
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".avif": "image/avif", ".gif": "image/gif"}
RE_CAP = re.compile(r"^\d{3}(_\d+)?$")
RE_IMG = re.compile(r"^\d{4}\.(jpg|jpeg|png|webp|avif|gif)$", re.I)
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
       "style-src 'self' 'unsafe-inline'; img-src 'self' data: https://s4.anilist.co https://s3.anilist.co; "
       "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
OBRAS = []
LOCK = threading.Lock()
META_FILE = Path(__file__).resolve().parent / "lycantoons_metadados.json"
META_LOCK = threading.Lock()
READ_FILE = Path(__file__).resolve().parent / "lycantoons_leitura.json"
READ_LOCK = threading.Lock()
QUEUE_LOCK = threading.RLock()
QUEUE_WAKE = threading.Event()
QUEUE_THREAD = None
QUEUE_ENABLED = False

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
    stable=obra.get("mneme_id") or obra.get("id") or obra.get("slug") or obra.get("pasta")
    return "work:"+str(stable).strip().casefold()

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

def _anilist_search(term):
    query = """query ($search: String!) { Page(perPage: 8) { media(search: $search, type: MANGA, sort: [SEARCH_MATCH]) { id title { romaji english native } description(asHtml: false) coverImage { large extraLarge } bannerImage genres startDate { year } chapters volumes format countryOfOrigin siteUrl staff(perPage: 8) { edges { role node { name { full } } } } } } }"""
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
            "description": re.sub(r"<[^>]+>", " ", item.get("description") or "").strip(),
            "cover_url": cover.get("extraLarge") or cover.get("large") or "",
            "banner_url": item.get("bannerImage") or "", "genres": item.get("genres") or [],
            "year": (item.get("startDate") or {}).get("year"), "chapters": item.get("chapters"),
            "volumes": item.get("volumes"), "format": item.get("format") or "",
            "country": item.get("countryOfOrigin") or "", "author": ", ".join(x for x in authors if x),
            "artist": ", ".join(x for x in artists if x), "source_url": item.get("siteUrl") or ""})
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


def _cache_cover(meta, obra):
    url = str(meta.get("cover_url") or "")
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in {"s4.anilist.co", "s3.anilist.co"}:
            return meta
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
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", str(obra.get("id") or obra.get("slug") or "obra"))[:80]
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


def capitulos(obra):
    base,saida=g.raiz_obra(obra),[]; reading=_reading_for(obra); read_numbers={str(x) for x in reading.get("read",[])}
    for c in g.carregar_caps(obra):
        n=g.chave(c["numero"]); pasta=base/g.pasta_cap(n); imgs=imagens(pasta)
        st="completo" if (pasta/".ok").exists() else ("parcial" if imgs else "pendente")
        saida.append({"numero":n,"pasta":pasta.name,"status":st,"baixadas":len(imgs),
          "esperadas":c.get("pageCount"),"titulo":c.get("titulo") or "",
          "idiomas":_chapter_languages(c,obra) or ["pt-BR"],"lido":str(n) in read_numbers})
    return saida


def estado():
    # Resumo leve: não varre todas as imagens a cada atualização do painel.
    obras=[]
    for i,o in enumerate(OBRAS):
        try:
            caps=g.carregar_caps(o); rd=_reading_for(o); meta=dict(_metadata_for(o)); ctype=_content_type(o)
            root=g.raiz_obra(o); numbers=[str(g.chave(c["numero"])) for c in caps]
            complete=0; available=0; languages=set()
            for cap in caps:
                number=str(g.chave(cap["numero"])); folder=root/g.pasta_cap(number)
                if (folder/".ok").is_file(): complete+=1; available+=1
                elif folder.is_dir() and next(folder.glob("[0-9][0-9][0-9][0-9].*"),None): available+=1
                languages.update(_chapter_languages(cap,o))
            read_set={str(x) for x in rd.get("read",[])} & set(numbers)
            read_available=read_set & {str(g.chave(c["numero"])) for c in caps
                                       if (root/g.pasta_cap(g.chave(c["numero"]))).is_dir()}
            meta["category_label"]=_category_label(meta,ctype)
            if meta.get("cover_file"): meta["cover_local"]="/capa/"+str(i)
            obras.append({"i":i,"id":str(o.get("id","")),"slug":o.get("slug"),"nome":o["nome"],
              "total":len(caps),"ok":complete,"local":available,"lidos":len(read_set),"nao_lidos":max(0,available-len(read_available)),
              "disponiveis":available,"read_pct":round(100*len(read_available)/max(1,available)),
              "last_opened":rd.get("last_opened"),"last_read":rd.get("last_read"),"languages":sorted(languages),
              "content_type":ctype,"metadata":meta})
        except Exception as e:
            obras.append({"i":i,"id":str(o.get("id","")),"nome":o.get("nome","?"),"total":0,"ok":0,
                          "erro":str(e),"content_type":_content_type(o),"metadata":_metadata_for(o)})
    try: orc=g.DAILY_BUDGET.snapshot()
    except Exception as e: orc={"erro":str(e)}
    try:
        b=g.REQUEST_CONTROLLER.block_state() or {}
        bloq={"ativo":b.get("blocked") is True,**{k:b.get(k) for k in ("http_status","blocked_at_utc","reason")}}
    except Exception as e: bloq={"ativo":True,"reason":str(e)}
    return {"obras":obras,"orcamento":orc,"bloqueio":bloq,"rodando":DL["rodando"]}


def _worker(obra, intervalo):
    try:
        with contextlib.redirect_stdout(DL["buf"]):
            DL["resultado"] = g.baixar_obra(obra, intervalo=intervalo)
    except Exception as e:
        DL["resultado"] = {"status": "failed", "reason": f"{type(e).__name__}: {e}"}
    finally:
        DL["rodando"] = False



def _queue_data():
    with QUEUE_LOCK: return q.carregar_fila(QUEUE_FILE)

def _queue_worker():
    while True:
        task=None
        try:
            with QUEUE_LOCK:
                data=q.carregar_fila(QUEUE_FILE); pending=q.tarefas_pendentes(data)
                if QUEUE_ENABLED and pending and not DL["rodando"]:
                    task=pending[0]; q.atualizar_status(data,task["id"],"running"); q.salvar_fila(QUEUE_FILE,data)
                elif QUEUE_ENABLED and not pending:
                    globals()["QUEUE_ENABLED"] = False
            if task:
                obra=next((o for o in OBRAS if str(o.get("id",""))==str(task.get("work_id")) or str(o.get("slug",""))==str(task.get("slug"))),None)
                if not obra: result={"status":"failed","reason":"obra_not_found"}
                else:
                    intervalo=(task["start"],task["end"]) if task.get("mode")=="intervalo" else None
                    DL.update(rodando=True,obra=obra["nome"],resultado=None,buf=LogBuffer())
                    try:
                        with contextlib.redirect_stdout(DL["buf"]): result=g.baixar_obra(obra,intervalo=intervalo)
                    except Exception as exc: result={"status":"failed","reason":f"{type(exc).__name__}: {exc}"}
                    finally: DL["resultado"]=result; DL["rodando"]=False
                status=(result or {}).get("status","failed")
                mapped=status if status in {"completed","failed","paused_limit","cancelled"} else ("interrupted" if status=="blocked" else "failed")
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE); q.atualizar_status(data,task["id"],mapped,result); q.salvar_fila(QUEUE_FILE)
                if mapped in {"paused_limit","interrupted","cancelled"}:
                    globals()["QUEUE_ENABLED"] = False
            else:
                QUEUE_WAKE.wait(1); QUEUE_WAKE.clear()
        except Exception as exc:
            DL["resultado"]={"status":"failed","reason":f"queue_error: {type(exc).__name__}: {exc}"}; DL["rodando"]=False
            QUEUE_WAKE.wait(2); QUEUE_WAKE.clear()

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
            data=q.carregar_fila(QUEUE_FILE); task=q.adicionar_tarefa(data,obra,mode,ini,fim); q.salvar_fila(QUEUE_FILE,data)
        return 200,{"ok":True,"task":task}
    except (ValueError,TypeError,IndexError,KeyError) as e: return 400,{"erro":str(e)}

def _map_from_url(link):
    url,slug=g.normalizar_link(str(link)); g.REQUEST_CONTROLLER.ensure_allowed()
    r=g.REQUEST_CONTROLLER.execute_with_retry("mapa_da_obra",lambda:g.requests.get(url,headers=g.HEADERS,timeout=g.CONFIG["timeouts"]["http_seconds"]),retryable_exceptions=g.RETRYABLE_NETWORK_ERRORS)
    r.raise_for_status(); obj,caps=g.extrair_series(r.text)
    return {"id":str(obj["id"]),"slug":slug,"nome":str(obj.get("nome") or obj.get("titulo") or slug),
            "url":f"{g.SITE}/series/{slug}","capitulos":caps}

def _refresh_map(obra):
    info=_map_from_url(obra["url"])
    if str(obra.get("id","")) and not str(obra.get("id","")).startswith("local:") and str(info["id"])!=str(obra["id"]):
        raise RuntimeError("O ID retornado não corresponde à obra cadastrada. Atualização cancelada.")
    info["pasta"]=obra["pasta"]; info["diretorio"]=str(g.raiz_obra(obra)); g.salvar_mapa(info)
    obra.update({"id":info["id"],"nome":info["nome"],"url":info["url"]}); g.salvar_catalogo(OBRAS)
    return {"ok":True,"capitulos":len(info["capitulos"])}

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
            g.REQUEST_CONTROLLER.ensure_allowed()
        except g.PersistentBlockError as e:
            return 409, {"erro": str(e)}
        DL.update(rodando=True, obra=obra["nome"], resultado=None, buf=LogBuffer())
        threading.Thread(target=_worker, args=(obra, intervalo), daemon=True).start()
    return 200, {"ok": True}


def liberar(corpo):
    if corpo.get("confirmacao") != "LIBERAR":
        return 400, {"erro": "Digite exatamente LIBERAR para registrar a liberação."}
    try:
        g.REQUEST_CONTROLLER.clear_block(
            "Liberação manual confirmada pelo operador após o prazo e verificação externa (interface web)")
    except Exception as e:
        return 500, {"erro": str(e)}
    return 200, {"ok": True}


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
            if p==["api","fila"]: return self._json(200,_queue_data())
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
            if p == ["api", "download"]:
                linhas, atual = DL["buf"].snapshot()
                return self._json(200, {"rodando": DL["rodando"], "obra": DL["obra"], "linhas": linhas,
                                        "atual": atual, "resultado": DL["resultado"]})
            if len(p) == 3 and p[:2] == ["api", "metadados"]:
                return self._json(200, _metadata_for(self._obra(p[2])))
            if len(p) == 3 and p[:2] == ["api", "obra"]:
                return self._json(200, capitulos(self._obra(p[2])))
            if len(p) == 4 and p[:2] == ["api", "leitor"] and RE_CAP.match(p[3]):
                return self._json(200, {"arquivos": imagens(g.raiz_obra(self._obra(p[2])) / p[3])})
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
        if rota == "/api/fila/iniciar":
            try:
                g.REQUEST_CONTROLLER.ensure_allowed()
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE)
                    if not q.tarefas_pendentes(data): raise ValueError("Não há tarefas pendentes para executar.")
                    globals()["QUEUE_ENABLED"]=True
                _ensure_queue_worker(); QUEUE_WAKE.set(); code,obj=200,{"ok":True}
            except Exception as e: code,obj=409,{"erro":str(e)}
        elif rota == "/api/fila/repetir-falhas":
            try:
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE); failed=[t for t in data["tasks"] if t.get("status")=="failed"]
                    for t in failed: q.atualizar_status(data,t["id"],"pending",None)
                    q.salvar_fila(QUEUE_FILE,data)
                code,obj=200,{"ok":True,"reprogramadas":len(failed)}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/fila/cancelar-atual":
            try:
                if not DL["rodando"]: raise ValueError("Não há download ativo.")
                if not hasattr(g,"CANCEL_DOWNLOAD"): raise ValueError("O backend principal não oferece cancelamento cooperativo.")
                g.CANCEL_DOWNLOAD.set(); code,obj=200,{"ok":True}
            except Exception as e: code,obj=409,{"erro":str(e)}
        elif rota == "/api/fila/adicionar":
            code,obj=_add_queue_task(corpo)
        elif rota == "/api/fila/cancelar":
            try:
                tid=str(corpo.get("id",""))
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE); task=next((t for t in data["tasks"] if t.get("id")==tid),None)
                    if not task or task.get("status") not in {"pending","interrupted","paused_limit"}: raise ValueError("A tarefa não pode ser cancelada neste estado.")
                    q.atualizar_status(data,tid,"cancelled",{"reason":"cancelled_by_user"}); q.salvar_fila(QUEUE_FILE,data)
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/fila/mover":
            try:
                tid=str(corpo.get("id","")); delta=int(corpo.get("delta",0))
                with QUEUE_LOCK:
                    data=q.carregar_fila(QUEUE_FILE); items=data["tasks"]; i=next(i for i,t in enumerate(items) if t.get("id")==tid); j=i+delta
                    if delta not in (-1,1) or j<0 or j>=len(items): raise ValueError("Não é possível mover a tarefa.")
                    if items[i].get("status") not in {"pending","interrupted","paused_limit"} or items[j].get("status") not in {"pending","interrupted","paused_limit"}: raise ValueError("Só é possível reordenar tarefas aguardando.")
                    items[i],items[j]=items[j],items[i]; q.salvar_fila(QUEUE_FILE,data)
                code,obj=200,{"ok":True}
            except Exception as e: code,obj=400,{"erro":str(e)}
        elif rota == "/api/obras/adicionar":
            try:
                info=_map_from_url(corpo.get("url",""))
                if any(str(x.get("id"))==str(info["id"]) or x.get("slug")==info["slug"] for x in OBRAS): raise ValueError("Esta obra já está cadastrada.")
                info["pasta"]=g.nome_pasta_seguro(info["nome"],info["slug"]); info["diretorio"]=str((BASE/info["pasta"]).resolve()); info["mneme_id"]=uuid.uuid4().hex
                g.salvar_mapa(info); info.pop("capitulos",None); OBRAS.append(info); g.salvar_catalogo(OBRAS)
                code,obj=200,{"ok":True,"obra":info}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif rota == "/api/obras/atualizar-mapa":
            try: code,obj=200,_refresh_map(OBRAS[int(corpo.get("obra"))])
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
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
                completos,incompletos,sem_dados=g.verificar_obra(OBRAS[int(corpo.get("obra"))],detalhado=True)
                code,obj=200,{"ok":True,"completos":completos,"incompletos":incompletos,"sem_dados":sem_dados}
            except Exception as e: code,obj=400,{"erro":f"{type(e).__name__}: {e}"}
        elif rota == "/api/integridade/reconciliar":
            try:
                result=g.reconciliar_obra(OBRAS[int(corpo.get("obra"))],aplicar=corpo.get("aplicar") is True)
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
            termo = str(corpo.get("query", "")).strip()[:120]
            if not termo:
                code, obj = 400, {"erro": "Informe o nome da obra para pesquisar."}
            else:
                try:
                    code, obj = 200, {"results": _anilist_search(termo)}
                except Exception as e:
                    code, obj = 502, {"erro": f"Não foi possível consultar o AniList: {type(e).__name__}: {e}"}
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
                           "chapters", "volumes", "format", "country", "author", "artist", "source_url", "content_type", "category", "default_language")
                clean = {k: meta.get(k) for k in allowed if k in meta}
                clean["genres"] = [str(x)[:80] for x in clean.get("genres", []) if x][:30]
                for key in allowed:
                    if key in clean and isinstance(clean[key], str):
                        clean[key] = clean[key][:12000 if key == "description" else 1000]
                with META_LOCK:
                    data = _load_metadata()
                    clean = _cache_cover(clean, obra)
                    data[_meta_key(obra)] = clean
                    _save_metadata(data)
                code, obj = 200, clean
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
