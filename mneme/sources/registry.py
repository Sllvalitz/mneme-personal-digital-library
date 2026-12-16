# -*- coding: utf-8 -*-
"""Registro e contrato comum dos adaptadores de fontes.

Os conectores legados continuam responsáveis por HTTP, parsing, limites,
bloqueios e integridade. O registry apenas padroniza o despacho da aplicação.
"""
from __future__ import annotations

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
