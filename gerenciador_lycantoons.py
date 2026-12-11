#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gerenciador local de preservação de obras do LYCANTOONS.

Usa o Microsoft Edge visível via Playwright para obter páginas e imagens.
Não tenta contornar desafios, autenticação ou controles do Cloudflare.
"""
from __future__ import annotations
import hashlib, json, re, sys, time, random, shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

BASE = Path(__file__).resolve().parent
# Tudo fica diretamente na pasta Manhwas: scripts, catálogo e uma pasta por obra.
ROOT = BASE
CATALOGO = ROOT / "catalogo.json"
SITE = "https://lycantoons.com"
API = SITE + "/api/chapters/{id}/view-pages"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36 Edg/158.0.0.0")
HEADERS = {"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"}
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif"}

class DesafioCloudflare(RuntimeError): pass

def pausa(a, b): time.sleep(random.uniform(a, b))
def chave(n):
    f = float(n)
    return int(f) if f.is_integer() else f

def pasta_cap(n):
    n = chave(n)
    if isinstance(n, int): return f"{n:03d}"
    inteiro, frac = str(n).split(".")
    return f"{int(inteiro):03d}_{frac}"

def tela_limpar():
    print("\033[2J\033[H", end="")

def titulo(sub=""):
    tela_limpar()
    print("╔══════════════════════════════════════════════════════════════╗")
    print("║                 LYCANTOONS • GERENCIADOR                     ║")
    print("║              Preservação local de capítulos                  ║")
    print("╚══════════════════════════════════════════════════════════════╝")
    if sub: print(f"\n{sub}\n" + "─" * 64)

def aguardar(): input("\nPressione ENTER para voltar ao menu...")
def raiz_obra(obra):
    return Path(obra["diretorio"]) if obra.get("diretorio") else ROOT / obra["pasta"]

def migrar_estrutura_antiga():
    """Oferece mover dados dos locais usados pelas versões anteriores."""
    documentos = Path.home() / "Documents"
    antigo_direto = documentos / "necromante_catastrofico"
    antigo_catalogo_dir = documentos / "Obras"
    antigo_catalogo = antigo_catalogo_dir / "catalogo.json"

    # Migração do gerenciador anterior, que guardava as obras em Documents\Obras.
    if antigo_catalogo.exists() and not CATALOGO.exists():
        try:
            antigas = json.loads(antigo_catalogo.read_text(encoding="utf-8"))
            if isinstance(antigas, list) and antigas:
                print("Foi encontrado um catálogo antigo em:")
                print(f"  {antigo_catalogo}")
                resposta = input("Mover as pastas das obras para esta pasta Manhwas? (s/N): ").strip().lower()
                if resposta == "s":
                    novas = []
                    for obra in antigas:
                        pasta = obra.get("pasta") or nome_pasta_seguro(obra.get("nome", "Obra"), obra.get("slug", "obra"))
                        origem = Path(obra.get("diretorio") or (antigo_catalogo_dir / pasta))
                        destino = ROOT / pasta
                        if origem.exists() and origem.resolve() != destino.resolve():
                            if destino.exists():
                                raise RuntimeError(f"Já existe uma pasta de destino: {destino}. Nada foi sobrescrito.")
                            shutil.move(str(origem), str(destino))
                        obra["pasta"] = pasta
                        obra["diretorio"] = str(destino)
                        novas.append(obra)
                    salvar_catalogo(novas)
                    print("Migração do catálogo antigo concluída.")
                    return novas
        except Exception as e:
            print(f"Migração do catálogo antigo não concluída: {e}")

    # Migração do primeiro downloader, que salvava a obra diretamente em Documents.
    if antigo_direto.exists() and (antigo_direto / "capitulos.json").exists():
        destino = ROOT / "Necromante_Catastrofico_necromante-catastrofico"
        print("Foi encontrada a pasta antiga da obra Necromante Catastrófico:")
        print(f"  {antigo_direto}")
        if destino.exists():
            print(f"A pasta de destino já existe; não movi nem sobrescrevi nada: {destino}")
            return []
        resposta = input("Mover essa pasta para Manhwas? (s/N): ").strip().lower()
        if resposta == "s":
            shutil.move(str(antigo_direto), str(destino))
            caps = json.loads((destino / "capitulos.json").read_text(encoding="utf-8-sig"))
            obra = {"id": "24", "slug": "necromante-catastrofico",
                    "nome": "Necromante Catastrófico",
                    "url": SITE + "/series/necromante-catastrofico",
                    "pasta": destino.name, "diretorio": str(destino),
                    "adicionada_em": datetime.now(timezone.utc).isoformat()}
            salvar_catalogo([obra])
            print("Pasta movida e obra cadastrada. Os arquivos não foram modificados.")
            return [obra]
    return []


def descobrir_obras_locais():
    """Reconhece mapas já existentes na raiz sem mover nem alterar seus arquivos."""
    encontradas = []
    conhecidos = {
        "necromante_catastrofico": {
            "slug": "necromante-catastrofico",
            "nome": "Necromante Catastrófico",
            # ID da série já identificado na configuração do downloader anterior.
            "id": "24",
        }
    }
    for pasta in sorted(ROOT.iterdir(), key=lambda x: x.name.casefold()):
        if not pasta.is_dir() or pasta.name.startswith("."):
            continue
        mapa = pasta / "capitulos.json"
        ids = pasta / "ids.json"
        if not mapa.is_file() or not ids.is_file():
            continue
        try:
            caps = json.loads(mapa.read_text(encoding="utf-8-sig"))
            relacao = json.loads(ids.read_text(encoding="utf-8-sig"))
            if not isinstance(caps, list) or not caps or not isinstance(relacao, dict):
                continue
            if not all(isinstance(c, dict) and "id" in c and "numero" in c for c in caps):
                continue
        except (OSError, json.JSONDecodeError, TypeError):
            continue

        dados = conhecidos.get(pasta.name.casefold(), {})
        slug = dados.get("slug") or pasta.name.casefold().replace("_", "-").replace(" ", "-")
        nome = dados.get("nome") or re.sub(r"[_-]+", " ", pasta.name).strip().title()
        serie_id = dados.get("id") or f"local:{slug}"
        encontradas.append({
            "id": str(serie_id), "slug": slug, "nome": nome,
            "url": f"{SITE}/series/{slug}", "pasta": pasta.name,
            "diretorio": str(pasta.resolve()),
            "adicionada_em": datetime.now(timezone.utc).isoformat(),
            "origem_importacao": "mapa local existente",
        })
    return encontradas


def carregar_catalogo():
    ROOT.mkdir(parents=True, exist_ok=True)
    dados = []
    if CATALOGO.exists():
        try:
            dados = json.loads(CATALOGO.read_text(encoding="utf-8"))
            if not isinstance(dados, list):
                raise ValueError("O catálogo precisa conter uma lista JSON.")
            # Mantém a pasta cadastrada; não move nem renomeia conteúdo.
            for obra in dados:
                obra["diretorio"] = str((ROOT / obra["pasta"]).resolve())
        except (OSError, json.JSONDecodeError, ValueError, KeyError):
            print("AVISO: catálogo inválido. Não será sobrescrito automaticamente.")
            raise

    # Importa pastas que já contêm mapas válidos, sem tocar nas imagens ou nos mapas.
    slugs = {str(o.get("slug", "")).casefold() for o in dados}
    ids = {str(o.get("id", "")).casefold() for o in dados}
    novas = [o for o in descobrir_obras_locais()
             if o["slug"].casefold() not in slugs and o["id"].casefold() not in ids]
    if novas:
        dados.extend(novas)
        salvar_catalogo(dados)
        print(f"\nImportação local: {len(novas)} obra(s) reconhecida(s) e cadastrada(s).")
        for obra in novas:
            print(f"  - {obra['nome']} ({obra['pasta']})")

    if not dados and not CATALOGO.exists():
        # Mantém compatibilidade com versões antigas somente quando não há mapas na raiz.
        migradas = migrar_estrutura_antiga()
        if migradas:
            return migradas
    return dados

def salvar_catalogo(obras):
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp = CATALOGO.with_suffix(".tmp")
    tmp.write_text(json.dumps(obras, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CATALOGO)

def extrair_series(html):
    partes = re.findall(r'self\.__next_f\.push\(\[1,\s*"((?:[^"\\]|\\.)*)"\]\)', html)
    texto = ""
    for parte in partes:
        try: texto += json.loads('"' + parte + '"')
        except ValueError: pass
    m = re.search(r'"seriesData":', texto)
    if not m: raise RuntimeError("Não encontrei os dados da obra no HTML. O formato da página pode ter mudado.")
    obj, _ = json.JSONDecoder().raw_decode(texto, m.end())
    if not isinstance(obj, dict) or not obj.get("id") or not isinstance(obj.get("capitulos"), list):
        raise RuntimeError("Os dados da obra vieram em formato inesperado.")
    caps = sorted(obj["capitulos"], key=lambda c: float(c["numero"]))
    if not caps: raise RuntimeError("A obra não possui capítulos listados.")
    return obj, caps

def normalizar_link(link):
    link = link.strip()
    p = urlparse(link)
    if p.scheme not in ("http", "https") or p.netloc.lower() not in ("lycantoons.com", "www.lycantoons.com"):
        raise ValueError("Cole um link válido de uma obra em lycantoons.com.")
    partes = [x for x in p.path.split("/") if x]
    if len(partes) < 2 or partes[0] != "series":
        raise ValueError("O link precisa apontar para /series/SLUG (ou /series/SLUG/1).")
    slug = partes[1]
    return f"{SITE}/series/{slug}/1", slug

def obter_mapa(link):
    url, slug = normalizar_link(link)
    html = None
    erro_online = None
    try:
        r = requests.get(url, headers=HEADERS, timeout=40)
        if r.status_code in (403, 429, 503):
            raise DesafioCloudflare(f"O site recusou a consulta do mapa (HTTP {r.status_code}).")
        r.raise_for_status()
        html = r.text
        # Se a resposta não contiver os dados esperados, permite usar o HTML salvo manualmente.
        try:
            obj, caps = extrair_series(html)
        except Exception as e:
            erro_online = e
            obj = caps = None
    except Exception as e:
        erro_online = e
        obj = caps = None

    if obj is None or caps is None:
        print(f"\nNão consegui extrair o mapa diretamente: {erro_online}")
        print("Se você já salvou o HTML da página da obra pelo navegador, informe o caminho do arquivo.")
        caminho = input("Arquivo HTML (ENTER para cancelar): ").strip().strip('"')
        if not caminho:
            if isinstance(erro_online, DesafioCloudflare):
                raise DesafioCloudflare("Acesso bloqueado. Não foi feito contorno do bloqueio.")
            raise RuntimeError("Consulta do mapa cancelada ou HTML local não fornecido.")
        arquivo = Path(caminho).expanduser()
        if not arquivo.is_file():
            raise FileNotFoundError(f"Arquivo HTML não encontrado: {arquivo}")
        html = arquivo.read_text(encoding="utf-8", errors="replace")
        obj, caps = extrair_series(html)

    nome = str(obj.get("nome") or obj.get("titulo") or slug.replace("-", " ").title())
    return {"id": str(obj["id"]), "slug": slug, "nome": nome, "url": f"{SITE}/series/{slug}", "capitulos": caps}

def nome_pasta_seguro(nome, slug):
    base = re.sub(r"[^\w.-]+", "_", nome, flags=re.UNICODE).strip("._")[:55]
    return (base or slug) + "_" + slug[:24]

def adicionar_obra(obras):
    titulo("ADICIONAR OBRA")
    print("Cole o link da página principal da obra no LYCANTOONS.\n")
    link = input("Link: ").strip()
    if not link: return
    try:
        info = obter_mapa(link)
        if any(o.get("id") == info["id"] or o.get("slug") == info["slug"] for o in obras):
            print("\nEssa obra já está cadastrada.")
            return
        info["pasta"] = nome_pasta_seguro(info["nome"], info["slug"])
        info["adicionada_em"] = datetime.now(timezone.utc).isoformat()
        destino = ROOT / info["pasta"]
        info["diretorio"] = str(destino)
        destino.mkdir(parents=True, exist_ok=True)
        salvar_mapa(info)
        obras.append({k:v for k,v in info.items() if k != "capitulos"})
        salvar_catalogo(obras)
        print(f"\nObra cadastrada: {info['nome']}")
        print(f"ID: {info['id']} | Capítulos encontrados: {len(info['capitulos'])}")
        print(f"Pasta: {destino}")
    except DesafioCloudflare as e: print(f"\nACESSO BLOQUEADO\n{e}")
    except Exception as e: print(f"\nNão foi possível cadastrar a obra: {e}")

def salvar_mapa(info):
    destino = raiz_obra(info)
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "capitulos.json").write_text(json.dumps(info["capitulos"], ensure_ascii=False, indent=2), encoding="utf-8")
    ids = {str(chave(c["numero"])): c["id"] for c in info["capitulos"]}
    (destino / "ids.json").write_text(json.dumps(ids, ensure_ascii=False, indent=2), encoding="utf-8")

def carregar_caps(obra):
    arq = raiz_obra(obra) / "capitulos.json"
    if not arq.exists(): raise RuntimeError("Mapa de capítulos não encontrado. Use Atualizar mapa.")
    caps = json.loads(arq.read_text(encoding="utf-8"))
    if not isinstance(caps, list): raise RuntimeError("Mapa local inválido.")
    return sorted(caps, key=lambda c: float(c["numero"]))

def arquivos_cap(pasta, indice):
    return [p for p in pasta.glob(f"{indice:04d}.*") if p.is_file() and p.suffix.lower() in EXTS and p.stat().st_size > 0]

def verificar_obra(obra, detalhado=True):
    caps = carregar_caps(obra)
    raiz = raiz_obra(obra)
    completos = incompletos = sem_dados = paginas_ok = paginas_faltando = 0
    relatorio = []
    for c in caps:
        n = chave(c["numero"]); pasta = raiz / pasta_cap(n)
        api_cache = raiz / "api_cache" / f"{c['id']}.json"
        esperado = c.get("pageCount")
        if not esperado and api_cache.exists():
            try: esperado = len(json.loads(api_cache.read_text(encoding="utf-8-sig")).get("pages", []))
            except Exception: esperado = None
        if not esperado:
            sem_dados += 1
            relatorio.append((n, "SEM CONTAGEM", 0, None))
            continue
        faltam = [i for i in range(1, int(esperado)+1) if not arquivos_cap(pasta, i)]
        feitos = int(esperado) - len(faltam); paginas_ok += feitos; paginas_faltando += len(faltam)
        if not faltam:
            completos += 1; status = "COMPLETO"
        else:
            incompletos += 1; status = "INCOMPLETO"
        relatorio.append((n, status, feitos, int(esperado), faltam))
    print(f"Obra: {obra['nome']}")
    print(f"Capítulos no mapa: {len(caps)} | Completos: {completos} | Incompletos: {incompletos} | Sem contagem: {sem_dados}")
    print(f"Páginas: {paginas_ok} baixadas | {paginas_faltando} faltantes")
    if detalhado:
        print("\nDetalhamento:")
        for item in relatorio:
            n, status, feitos, total, *resto = item
            if status != "COMPLETO":
                if total is None: print(f"  Cap. {n}: sem contagem local de páginas")
                else: print(f"  Cap. {n}: {feitos}/{total} páginas; faltam {', '.join(map(str, resto[0][:15]))}{'...' if len(resto[0])>15 else ''}")
    return completos, incompletos, sem_dados

def atualizar_mapa(obra, obras):
    print(f"Consultando mapa atualizado de {obra['nome']}...")
    info = obter_mapa(obra["url"])
    # IDs locais provisórios são substituídos pelo ID oficial retornado pelo site.
    id_local = str(obra.get("id", ""))
    if not id_local.startswith("local:") and str(info["id"]) != id_local:
        raise RuntimeError("O ID retornado não corresponde à obra cadastrada. Atualização cancelada.")
    info["pasta"] = obra["pasta"]
    info["diretorio"] = str(raiz_obra(obra))
    salvar_mapa(info)
    obra["id"] = str(info["id"])
    obra["nome"] = info["nome"]
    obra["url"] = info["url"]
    salvar_catalogo(obras)
    print(f"Mapa atualizado: {len(info['capitulos'])} capítulos.")

def api_dados(c, raiz, page):
    cache = raiz / "api_cache" / f"{c['id']}.json"
    if cache.exists():
        dados = json.loads(cache.read_text(encoding="utf-8-sig"))
    else:
        r = page.goto(API.format(id=c["id"]), wait_until="domcontentloaded", timeout=60000)
        if r is None or r.status != 200:
            status = r.status if r else "sem resposta"
            raise RuntimeError(f"API não disponível (HTTP {status}). Se houver desafio, interrompa e solicite liberação ao administrador.")
        ct = (r.headers.get("content-type") or "").lower()
        if "json" not in ct: raise RuntimeError(f"A API não retornou JSON (Content-Type: {ct}).")
        dados = r.json()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    if not isinstance(dados, dict) or not isinstance(dados.get("pages"), list) or not dados["pages"]:
        raise RuntimeError("Resposta da API inválida ou sem páginas.")
    return dados["pages"]

def detectar_ext(dados):
    if dados[:3] == b"\xff\xd8\xff": return ".jpg"
    if dados[:8] == b"\x89PNG\r\n\x1a\n": return ".png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP": return ".webp"
    if dados[4:8] == b"ftyp" and dados[8:12] in (b"avif", b"avis"): return ".avif"
    if dados[:6] in (b"GIF87a", b"GIF89a"): return ".gif"
    return None

def registrar(pasta, reg):
    with (pasta / "manifesto.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")

def baixar_obra(obra):
    if sync_playwright is None:
        print("Playwright não instalado. Execute: python -m pip install playwright")
        return
    caps = carregar_caps(obra); raiz = raiz_obra(obra)
    print(f"\nPreparando Edge para: {obra['nome']}")
    manager = sync_playwright(); pw = manager.start(); browser = None
    try:
        browser = pw.chromium.launch(channel="msedge", headless=False)
        page = browser.new_page()
        total = len(caps); processados = 0; erros = 0
        for pos, c in enumerate(caps, 1):
            n = chave(c["numero"]); pasta = raiz / pasta_cap(n); pasta.mkdir(parents=True, exist_ok=True)
            if (pasta / ".ok").exists():
                esperado = c.get("pageCount")
                cache = raiz / "api_cache" / f"{c['id']}.json"
                if not esperado and cache.exists():
                    try: esperado = len(json.loads(cache.read_text(encoding="utf-8-sig")).get("pages", []))
                    except Exception: esperado = None
                if esperado and all(arquivos_cap(pasta, i) for i in range(1, int(esperado)+1)):
                    continue
                (pasta / ".ok").unlink(missing_ok=True)
            print(f"\n[{pos}/{total}] Capítulo {n} — consultando páginas...")
            try:
                urls = api_dados(c, raiz, page)
                baixadas = 0
                for i, url in enumerate(urls, 1):
                    if arquivos_cap(pasta, i): continue
                    print(f"  Página {i}/{len(urls)}: obtendo no Edge...", end=" ", flush=True)
                    resposta = page.goto(url, wait_until="domcontentloaded", timeout=60000)
                    if resposta is None or resposta.status != 200:
                        status = resposta.status if resposta else "sem resposta"
                        raise RuntimeError(f"HTTP {status}; download interrompido sem contornar bloqueios.")
                    ct = (resposta.headers.get("content-type") or "").lower()
                    if not ct.startswith("image/"): raise RuntimeError(f"Resposta não é imagem ({ct}).")
                    corpo = resposta.body(); ext = detectar_ext(corpo)
                    if not ext or len(corpo) < 500: raise RuntimeError("Conteúdo recebido não passou na validação de imagem.")
                    tmp = pasta / f"{i:04d}.part"; destino = pasta / f"{i:04d}{ext}"
                    tmp.write_bytes(corpo); tmp.replace(destino)
                    registrar(pasta, {"pagina":i,"url_origem":url,"arquivo":destino.name,"bytes":len(corpo),"sha256":hashlib.sha256(corpo).hexdigest(),"coletado_em_utc":datetime.now(timezone.utc).isoformat(),"metodo_coleta":"Playwright/Microsoft Edge"})
                    baixadas += 1; print("OK")
                    pausa(0.8, 1.8)
                faltam = [i for i in range(1, len(urls)+1) if not arquivos_cap(pasta, i)]
                if not faltam:
                    (pasta / ".ok").touch(); print(f"  CONCLUÍDO: {len(urls)} páginas.")
                else: print(f"  INCOMPLETO: faltam {len(faltam)} páginas.")
                processados += 1; pausa(2, 5)
            except Exception as e:
                erros += 1; print(f"  ERRO: {e}")
                with (raiz / "falhas.txt").open("a", encoding="utf-8") as f: f.write(f"Capítulo {n}: {e}\n")
                if "HTTP 403" in str(e) or "HTTP 429" in str(e) or "HTTP 503" in str(e) or "Content-Type" in str(e):
                    print("\nAcesso recusado ou resposta inesperada. Para evitar novas requisições, o download foi encerrado.")
                    break
        print(f"\nSessão encerrada. Capítulos tentados: {processados}; falhas: {erros}.")
    finally:
        try:
            if browser is not None: browser.close()
        finally: pw.stop()

def selecionar_obra(obras):
    titulo("SELECIONAR OBRA")
    if not obras:
        print("Nenhuma obra cadastrada."); return None
    for i, o in enumerate(obras, 1): print(f" {i}. {o['nome']}  ({o.get('slug','')})")
    print(" 0. Voltar")
    escolha = input("\nNúmero da obra: ").strip()
    if escolha == "0": return None
    if not escolha.isdigit() or not 1 <= int(escolha) <= len(obras):
        print("Opção inválida."); aguardar(); return None
    return obras[int(escolha)-1]

def menu_obra(obra, obras):
    while True:
        titulo(obra["nome"])
        print(" 1. Continuar / iniciar download")
        print(" 2. Verificar capítulos e páginas baixadas")
        print(" 3. Atualizar lista de capítulos no site")
        print(" 4. Abrir pasta da obra")
        print(" 5. Remover obra do catálogo (mantém os arquivos)")
        print(" 0. Voltar")
        op = input("\nEscolha: ").strip()
        try:
            if op == "1": baixar_obra(obra); aguardar()
            elif op == "2": verificar_obra(obra); aguardar()
            elif op == "3": atualizar_mapa(obra, obras); aguardar()
            elif op == "4":
                import os
                os.startfile(str(raiz_obra(obra)))
            elif op == "5":
                conf = input("Remover apenas do catálogo? Os arquivos serão preservados. (s/N): ").strip().lower()
                if conf == "s":
                    obras[:] = [o for o in obras if o.get("id") != obra.get("id")]
                    salvar_catalogo(obras); print("Obra removida do catálogo; arquivos preservados."); aguardar(); return
            elif op == "0": return
            else: print("Opção inválida."); pausa(0.8, 1.2)
        except KeyboardInterrupt:
            print("\nInterrupção solicitada. Arquivos já finalizados foram preservados; a próxima execução retomará o que falta.")
            aguardar()
        except Exception as e:
            print(f"\nERRO: {e}"); aguardar()

def main():
    try: obras = carregar_catalogo()
    except Exception as e:
        print(f"Não foi possível abrir o catálogo: {e}"); return
    while True:
        titulo("MENU PRINCIPAL")
        print(f"Obras cadastradas: {len(obras)} | Biblioteca: {ROOT}")
        print(" 1. Adicionar nova obra pelo link")
        print(" 2. Continuar / gerenciar uma obra")
        print(" 3. Verificar todas as obras")
        print(" 4. Abrir pasta da biblioteca")
        print(" 5. Listar obras cadastradas")
        print(" 0. Sair")
        op = input("\nEscolha uma opção: ").strip()
        try:
            if op == "1": adicionar_obra(obras); aguardar()
            elif op == "2":
                obra = selecionar_obra(obras)
                if obra: menu_obra(obra, obras)
            elif op == "3":
                titulo("RESUMO DA BIBLIOTECA")
                for o in obras:
                    print("\n" + o["nome"])
                    try: verificar_obra(o, detalhado=False)
                    except Exception as e: print(f"  Não foi possível verificar: {e}")
                aguardar()
            elif op == "4":
                import os
                ROOT.mkdir(parents=True, exist_ok=True); os.startfile(str(ROOT))
            elif op == "5":
                titulo("OBRAS CADASTRADAS")
                if not obras:
                    print("Nenhuma obra cadastrada no catálogo.")
                else:
                    for i, obra in enumerate(obras, 1):
                        print(f" {i:02d}. {obra.get('nome') or obra.get('slug') or obra.get('pasta') or 'Obra sem nome'}")
                    print(f"\nTotal: {len(obras)} obra(s)")
                aguardar()
            elif op == "0": print("Encerrado."); return
            else: print("Opção inválida."); pausa(0.8, 1.2)
        except KeyboardInterrupt:
            print("\nOperação cancelada pelo usuário."); aguardar()

if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: print("\nPrograma encerrado. O progresso concluído foi preservado.")
