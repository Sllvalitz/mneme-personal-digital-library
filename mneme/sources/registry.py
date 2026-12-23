# -*- coding: utf-8 -*-
"""Registro e contrato comum dos adaptadores de fontes.

Os adaptadores continuam responsáveis por HTTP, parsing, limites,
bloqueios e integridade. O registry apenas padroniza o despacho da aplicação.
"""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from urllib.parse import urlparse
import re
from .runtime import ScopedCore, runtime_for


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
    image_hosts: tuple[str, ...] = ()
    base_url: str = ""
    language: str = "pt-BR"

    def matches_work(self, work: dict) -> bool:
        if self._work_detector:
            return bool(self._work_detector(work))
        return str((work or {}).get("fonte") or "lycantoons").casefold() == self.source_id

    def matches_url(self, url: str) -> bool:
        return bool(self._url_detector(url))

    def controller(self): return self._controller_getter()
    def budget(self): return self._budget_getter()
    def get_map(self, url: str, engine="native", fallback_playwright=True):
        try:
            return self._map_getter(url, engine=engine, fallback_playwright=fallback_playwright)
        except TypeError as exc:
            if "unexpected keyword" in str(exc):
                raise RuntimeError(f"O adaptador {self.source_id} não implementa mecanismo/fallback para leitura do mapa.") from exc
            raise
    @property
    def supports_catalog_search(self):
        return callable(self._search_catalog)

    def search_catalog(self, query: str, engine="native", fallback_playwright=True):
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
            if not title or not url or not self.matches_url(url):
                continue
            clean.append({**item, "title": title, "url": url, "source_id": self.source_id,
                          "source_name": self.display_name})
        return clean
    def get_metadata(self, work: dict, engine="native", fallback_playwright=True):
        if not self._metadata_getter:
            raise NotImplementedError(f"A fonte {self.source_id} não implementa metadados.")
        try:
            return self._metadata_getter(work, engine=engine, fallback_playwright=fallback_playwright)
        except TypeError as exc:
            if "unexpected keyword" in str(exc):
                raise RuntimeError(f"O adaptador {self.source_id} não implementa mecanismo/fallback para metadados.") from exc
            raise
    def download(self, work: dict, interval=None, engine="native", fallback_playwright=True):
        try:
            return self._download(work, interval, engine=engine, fallback_playwright=fallback_playwright)
        except TypeError as exc:
            if "unexpected keyword" in str(exc):
                raise RuntimeError(f"O adaptador {self.source_id} não implementa mecanismo/fallback para downloads.") from exc
            raise
    def verify_work(self, work: dict, detailed=True): return self._verify(work, detailed=detailed)
    def reconcile_work(self, work: dict, apply=False): return self._reconcile(work, apply=apply)

    def validate_text(self, folder):
        if self.content_kind != "text": raise TypeError("Esta fonte não fornece capítulos textuais.")
        return self._module.validate_text(folder)

    def read_text_content(self, folder):
        if self.content_kind != "text": raise TypeError("Esta fonte não fornece capítulos textuais.")
        return self._module.read_text_content(folder)

    def read_comments(self, folder):
        if not self.supports_comments: return None
        return self._module.read_comments(folder)


class SourceRegistry:
    def __init__(self): self._by_id = {}; self._adapters = []

    @property
    def image_hosts(self) -> tuple[str, ...]:
        """Hosts HTTPS explicitamente declarados pelos adaptadores carregados."""
        hosts = set()
        for adapter in self._adapters:
            declared = getattr(adapter, "image_hosts", ()) or ()
            if isinstance(declared, str):
                declared = (declared,)
            for raw_host in declared:
                host = str(raw_host or "").strip().rstrip(".").encode("idna").decode("ascii").lower()
                # Somente nomes DNS exatos. Não aceitar URL, porta, caminho ou wildcard.
                if not host or len(host) > 253 or not re.fullmatch(
                    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", host
                ):
                    raise ValueError(f"Host de imagem inválido declarado por {adapter.source_id}: {raw_host!r}")
                hosts.add(host)
        return tuple(sorted(hosts))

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
        matches = [a for a in self._adapters if a.matches_url(url)]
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
        package = directory.resolve() == Path(__file__).resolve().parent / "adapters"
        # LycanToons primeiro: é a fonte padrão de registros antigos sem o campo `fonte`.
        first = {"lycantoons": 0, "illusia": 1}
        for path in sorted(directory.glob("*.py"), key=lambda p: (first.get(p.stem, 2), p.name.casefold())):
            if path.name.startswith("_") or path.stem.casefold() in self._by_id:
                continue
            module_name = f"mneme_source_plugin_{path.stem}"
            try:
                if package:
                    # Mesmo módulo que um `import` normal: o estado não é duplicado.
                    module = import_module(f"mneme.sources.adapters.{path.stem}")
                else:
                    spec = spec_from_file_location(module_name, path)
                    if not spec or not spec.loader:
                        raise ImportError("Não foi possível preparar o módulo.")
                    module = module_from_spec(spec)
                    spec.loader.exec_module(module)
                factory = getattr(module, "create_adapter", None)
                if not callable(factory):
                    raise TypeError("O plugin precisa exportar create_adapter(context).")
                runtime = None
                plugin_context = context or {}
                core = plugin_context.get("core") if isinstance(plugin_context, dict) else None
                # OWN_LIMITS: a fonte já guarda os próprios limites e contagem em arquivo seu.
                if (core is not None and hasattr(core, "DailyChapterBudget")
                        and not getattr(module, "OWN_LIMITS", False)):
                    # Cada fonte recebe limites, esperas e bloqueio próprios.
                    runtime = runtime_for(core, path.stem)
                    plugin_context = {**plugin_context, "core": ScopedCore(core, runtime)}
                adapter = factory(plugin_context)
                if not isinstance(adapter, SourceAdapter):
                    raise TypeError("create_adapter(context) deve retornar SourceAdapter.")
                if runtime is not None:
                    if adapter.source_id != path.stem:
                        raise ValueError("O nome do arquivo precisa ser igual ao source_id do adaptador.")
                    runtime.name = adapter.display_name
                if not adapter.base_url:
                    adapter.base_url = str(getattr(module, "SITE", "") or "")
                self.register(adapter)
                loaded.append(adapter.source_id)
            except Exception as exc:
                errors.append({"file": path.name, "error": f"{type(exc).__name__}: {exc}"})
        return {"loaded": loaded, "errors": errors}
