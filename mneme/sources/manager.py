# -*- coding: utf-8 -*-
"""Gerenciamento persistente de fontes, com snapshots e restauração segura.

Este módulo gerencia cadastro/configuração. Ele não transforma automaticamente
um site arbitrário em um conector de download: isso exige um adaptador.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SCHEMA_VERSION = 1
SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")
LANGUAGES = {"pt-BR", "en", "pt", "es", "ja", "ko", "zh", "other"}


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def normalize_base_url(value: str) -> str:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Informe uma URL HTTP/HTTPS válida da página inicial da fonte.")
    if parsed.username or parsed.password:
        raise ValueError("URLs com usuário ou senha embutidos não são permitidas.")
    if parsed.query or parsed.fragment:
        raise ValueError("Informe a URL-base, sem parâmetros ou fragmentos.")
    if parsed.port and not (1 <= parsed.port <= 65535):
        raise ValueError("Porta inválida.")
    host = parsed.hostname.encode("idna").decode("ascii").lower()
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme.lower()}://{host}{(':' + str(parsed.port)) if parsed.port else ''}{path}"


def validate_source(record: dict) -> dict:
    if not isinstance(record, dict):
        raise ValueError("O cadastro da fonte precisa ser um objeto.")
    source_id = str(record.get("id") or "").strip().lower()
    if not SOURCE_ID_RE.fullmatch(source_id):
        raise ValueError("ID inválido. Use 2–48 caracteres: letras minúsculas, números, _ ou -.")
    name = str(record.get("name") or "").strip()
    if not name or len(name) > 80:
        raise ValueError("Informe um nome de fonte com até 80 caracteres.")
    base_url = normalize_base_url(record.get("base_url"))
    language = str(record.get("language") or "pt-BR")
    if language not in LANGUAGES:
        raise ValueError("Idioma não reconhecido.")
    adapter_id = record.get("adapter_id")
    if adapter_id is not None:
        adapter_id = str(adapter_id).strip().lower()
        if not SOURCE_ID_RE.fullmatch(adapter_id):
            raise ValueError("Identificador de adaptador inválido.")
    engine = str(record.get("engine") or ("playwright" if source_id == "lycantoons" else "native")).lower()
    if engine not in {"native", "playwright"}:
        raise ValueError("Mecanismo inválido. Use 'native' ou 'playwright'.")
    fallback_value = record.get("fallback_playwright", True)
    if not isinstance(fallback_value, bool):
        raise ValueError("A opção fallback_playwright precisa ser booleana.")
    return {
        "id": source_id,
        "name": name,
        "base_url": base_url,
        "language": language,
        "adapter_id": adapter_id,
        "enabled": bool(record.get("enabled", True)),
        "status": str(record.get("status") or ("ready" if adapter_id else "needs_adapter")),
        "capabilities": list(record.get("capabilities") or []),
        "engine": str(record.get("engine") or ("playwright" if source_id == "lycantoons" else "native")).lower(),
        "fallback_playwright": fallback_value,
        "created_at": str(record.get("created_at") or _utc_now()),
        "updated_at": str(record.get("updated_at") or _utc_now()),
    }


class SourceManager:
    def __init__(self, config_path, backup_dir, builtins=()):
        self.config_path = Path(config_path)
        self.backup_dir = Path(backup_dir)
        self.builtins = tuple(builtins)
        self.adapter_records = ()
        self.required_builtin_ids = {str(x.get("id") or "").casefold() for x in self.builtins}
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if not self.config_path.exists():
            records = [validate_source(x) for x in self.builtins]
            self._write({"schema_version": SCHEMA_VERSION, "sources": records})
        else:
            self._read()  # fail loudly on malformed persisted configuration

    def sync_adapters(self, records):
        """Cadastra ou vincula sozinho todo adaptador instalado (sem passo manual)."""
        self.adapter_records = tuple(records)
        data = self._read()
        sources, changed = data["sources"], False
        removed = set(data.get("removed") or ())
        for record in self.adapter_records:
            try:
                item = validate_source(record)
            except ValueError:
                continue
            if item["id"] in removed:
                continue
            current = next((x for x in sources if x["id"] == item["id"]), None)
            if current is None:
                # Endereço já cadastrado à mão com outro nome: o adaptador assume o cadastro.
                pending = next((x for x in sources if not x["adapter_id"]
                                and x["base_url"].casefold() == item["base_url"].casefold()), None)
                if pending is not None:
                    sources.remove(pending)
                sources.append(item)
                changed = True
            elif not current["adapter_id"]:
                current.update(adapter_id=item["id"], status="ready",
                               capabilities=item["capabilities"], updated_at=_utc_now())
                changed = True
        if changed:
            if json.loads(self.config_path.read_text(encoding="utf-8-sig")).get("sources"):
                self._snapshot("antes_atualizar")
            self._write(data)
        return changed

    def _read(self):
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Não foi possível ler o cadastro de fontes: {exc}") from exc
        if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION or not isinstance(data.get("sources"), list):
            raise ValueError("Formato de cadastro de fontes inválido ou versão não suportada.")
        ids = set()
        normalized_sources = []
        for item in data["sources"]:
            normalized = validate_source(item)
            if normalized["id"] in ids:
                raise ValueError(f"ID de fonte duplicado no arquivo: {normalized['id']}")
            ids.add(normalized["id"])
            normalized_sources.append(normalized)
        data["sources"] = normalized_sources
        missing = self.required_builtin_ids - ids - set(data.get("removed") or ())
        if missing:
            raise ValueError("O cadastro não pode remover fontes nativas obrigatórias: " + ", ".join(sorted(missing)))
        return data

    def _write(self, data):
        _atomic_json(self.config_path, data)

    def _snapshot(self, reason):
        if not self.config_path.exists():
            return None
        raw = self.config_path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()[:12]
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        target = self.backup_dir / f"fontes_{stamp}_{reason}_{digest}.json"
        target.write_bytes(raw)
        return target.name

    def list_sources(self):
        data = self._read()
        return [dict(x) for x in data["sources"]]

    def get(self, source_id):
        key = str(source_id or "").casefold()
        return next((dict(x) for x in self.list_sources() if x["id"] == key), None)

    def add(self, record):
        data = self._read()
        item = validate_source(record)
        removed = set(data.get("removed") or ())
        # Recadastrar uma fonte removida que tem adaptador instalado já a religa a ele.
        for adapter in self.adapter_records:
            known = validate_source(adapter)
            if known["id"] in removed and (known["id"] == item["id"]
                                           or known["base_url"].casefold() == item["base_url"].casefold()):
                item = known
                break
        data["removed"] = sorted(removed - {item["id"]})
        if any(x["id"] == item["id"] for x in data["sources"]):
            raise ValueError("Já existe uma fonte com esse identificador.")
        if any(x["base_url"].casefold() == item["base_url"].casefold() for x in data["sources"]):
            raise ValueError("Essa URL já está cadastrada em outra fonte.")
        backup = self._snapshot("antes_adicionar")
        data["sources"].append(item)
        self._write(data)
        return {"source": item, "backup": backup}

    def update(self, source_id, changes):
        if not isinstance(changes, dict):
            raise ValueError("Alterações inválidas.")
        data = self._read()
        index = next((i for i, x in enumerate(data["sources"]) if x["id"] == str(source_id).casefold()), None)
        if index is None:
            raise LookupError("Fonte não encontrada.")
        current = dict(data["sources"][index])
        allowed = {"name", "base_url", "language", "enabled", "adapter_id", "status", "capabilities", "engine", "fallback_playwright"}
        if set(changes) - allowed:
            raise ValueError("A alteração contém campos não permitidos.")
        current.update(changes)
        current["updated_at"] = _utc_now()
        item = validate_source(current)
        if any(i != index and x["base_url"].casefold() == item["base_url"].casefold() for i, x in enumerate(data["sources"])):
            raise ValueError("Essa URL já está cadastrada em outra fonte.")
        backup = self._snapshot("antes_atualizar")
        data["sources"][index] = item
        self._write(data)
        return {"source": item, "backup": backup}

    def remove(self, source_id):
        data = self._read()
        key = str(source_id or "").casefold()
        item = next((x for x in data["sources"] if x["id"] == key), None)
        if item is None:
            raise LookupError("Fonte não encontrada.")
        backup = self._snapshot("antes_remover")
        data["sources"] = [x for x in data["sources"] if x["id"] != key]
        # Lembrado para o adaptador instalado não recadastrar a fonte ao reiniciar.
        data["removed"] = sorted(set(data.get("removed") or ()) | {key})
        self._write(data)
        return {"removed": key, "backup": backup}

    def backups(self):
        items = []
        for path in sorted(self.backup_dir.glob("fontes_*.json"), key=lambda p: p.name, reverse=True):
            items.append({"name": path.name, "size": path.stat().st_size, "modified": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()})
        return items[:100]

    def restore(self, backup_name):
        raw_name = str(backup_name or "")
        name = Path(raw_name).name
        if name != raw_name or not name.startswith("fontes_") or not name.endswith(".json"):
            raise ValueError("Identificador de backup inválido.")
        source = self.backup_dir / name
        if not source.is_file():
            raise LookupError("Backup não encontrado.")
        restored = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(restored, dict) or restored.get("schema_version") != SCHEMA_VERSION or not isinstance(restored.get("sources"), list):
            raise ValueError("O backup não possui um formato compatível.")
        ids = set()
        normalized = []
        for item in restored["sources"]:
            valid = validate_source(item)
            if valid["id"] in ids:
                raise ValueError("Backup contém identificadores duplicados.")
            ids.add(valid["id"])
            normalized.append(valid)
        removed = sorted(set(restored.get("removed") or ()) - ids)
        missing = self.required_builtin_ids - ids - set(removed)
        if missing:
            raise ValueError("O backup não contém todas as fontes nativas obrigatórias: " + ", ".join(sorted(missing)))
        safety = self._snapshot("antes_restaurar")
        self._write({"schema_version": SCHEMA_VERSION, "sources": normalized, "removed": removed})
        self.sync_adapters(self.adapter_records)
        return {"restored": name, "safety_backup": safety, "count": len(normalized)}
