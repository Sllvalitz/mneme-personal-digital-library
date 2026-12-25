# -*- coding: utf-8 -*-
"""Inspeção inicial, conservadora, de capacidades públicas de um site.

A descoberta é diagnóstica: não afirma que o site pode ser baixado sem um
adaptador. Não segue redirects e rejeita destinos locais/privados.
"""
from __future__ import annotations
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import requests

UA = "MnemeSourceInspector/1.0 (+local library manager)"
TIMEOUT = (4, 8)
MAX_BYTES = 1_500_000


def _public_host(host):
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
        except OSError as exc:
            raise ValueError(f"Não foi possível resolver o domínio: {exc}") from exc
    if not addresses or any(not ip.is_global for ip in addresses):
        raise ValueError("Por segurança, a inspeção não acessa endereços locais ou redes privadas.")


def inspect_source(base_url):
    from .manager import normalize_base_url
    base = normalize_base_url(base_url)
    parsed = urlparse(base)
    _public_host(parsed.hostname)
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept": "text/html,application/xml,text/plain,*/*;q=0.5"})
    result = {"base_url": base, "reachable": False, "signals": [], "warnings": [], "adapter_required": True}

    def fetch(url):
        # Segue redirects só dentro do mesmo domínio, validando cada salto.
        for _ in range(4):
            p = urlparse(url)
            if p.scheme not in {"http", "https"} or p.hostname != parsed.hostname:
                result["warnings"].append(f"Redirecionamento para fora do domínio informado: {url}")
                return None
            _public_host(p.hostname)
            response = session.get(url, timeout=TIMEOUT, allow_redirects=False, stream=True)
            try:
                if response.is_redirect:
                    url = urljoin(url, response.headers["Location"])
                    continue
                body = response.raw.read(MAX_BYTES + 1, decode_content=True)
                if len(body) > MAX_BYTES:
                    body = body[:MAX_BYTES]
                    result["warnings"].append("Resposta truncada no limite de inspeção.")
                return response, body
            finally:
                response.close()
        result["warnings"].append("Redirecionamentos demais.")
        return None

    try:
        root = fetch(base if parsed.path.strip("/") else base + "/")
        if root:
            response, body = root
            result["http_status"] = response.status_code
            result["content_type"] = response.headers.get("Content-Type", "")
            result["reachable"] = 200 <= response.status_code < 300
            text = body.decode(response.encoding or "utf-8", errors="replace")
            low = text.casefold()
            if "wp-json" in low or "wp-json" in response.headers.get("Link", "").casefold():
                result["signals"].append({"type": "api_hint", "detail": "Possível WordPress REST API"})
            if re.search(r"<form[^>]+(?:search|s)", low) or re.search(r"name=[\"'](?:q|query|search)", low):
                result["signals"].append({"type": "search_form", "detail": "Possível formulário de pesquisa HTML"})
            if re.search(r"__next_data__|__nuxt__|application/ld\+json", low):
                result["signals"].append({"type": "structured_data", "detail": "Dados estruturados ou aplicação web detectados"})
            if re.search(r"wp-content|wordpress", low):
                result["signals"].append({"type": "cms_hint", "detail": "Possível WordPress"})
    except Exception as exc:
        result["warnings"].append(f"Falha ao consultar a página inicial: {type(exc).__name__}: {exc}")

    for path in ("/robots.txt", "/sitemap.xml", "/sitemap_index.xml"):
        try:
            found = fetch(urljoin(base, path))
            if not found:
                continue
            response, body = found
            if response.status_code != 200:
                continue
            content = body.decode("utf-8", errors="replace")
            if path == "/robots.txt":
                sitemaps = re.findall(r"(?im)^\s*Sitemap:\s*(\S+)", content)
                if sitemaps:
                    result["signals"].append({"type": "robots_sitemap", "detail": "robots.txt anuncia sitemap", "urls": sitemaps[:10]})
            elif "xml" in response.headers.get("Content-Type", "").casefold() or "<urlset" in content[:500].casefold() or "<sitemapindex" in content[:500].casefold():
                result["signals"].append({"type": "sitemap", "detail": f"Sitemap acessível em {path}", "url": urljoin(base, path)})
        except Exception as exc:
            result["warnings"].append(f"Não foi possível inspecionar {path}: {type(exc).__name__}")
    if not result["signals"]:
        result["warnings"].append("Nenhum mecanismo padrão foi identificado automaticamente; pode exigir análise específica.")
    result["recommendation"] = "Implementar ou selecionar um adaptador específico antes de habilitar downloads."
    return result
