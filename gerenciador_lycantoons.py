#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Núcleo legado de catálogo, download e integridade do Μνήμη.

A camada `fontes.registry` despacha operações para os conectores disponíveis.
Este módulo mantém compatibilidade com o backend LycanToons original.
Usa Edge visível via Playwright e não contorna controles de acesso.
"""
from __future__ import annotations
import hashlib, json, re, sys, time, shutil, logging, threading
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse
from fila_tarefas import carregar_fila, salvar_fila, adicionar_tarefa, atualizar_status, tarefas_pendentes
import estrutura
estrutura.prepare_layout()

import requests
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
except ImportError:
    sync_playwright = None
    PlaywrightTimeoutError = type("PlaywrightTimeoutError", (Exception,), {})

RETRYABLE_NETWORK_ERRORS = (requests.exceptions.ConnectionError, requests.exceptions.Timeout, PlaywrightTimeoutError)

BASE = Path(__file__).resolve().parent
# Código/assets ficam na raiz; dados persistentes e obras ficam separados.
ROOT = estrutura.DATA_DIR
WORKS_ROOT = estrutura.WORKS_DIR
CATALOGO = ROOT / "catalogo.json"
FILA_PATH = ROOT / "fila_tarefas.json"
SITE = "https://lycantoons.com"
API = SITE + "/api/chapters/{id}/view-pages"
CONFIG_PATH = BASE / "config.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36 Edg/158.0.0.0")
HEADERS = {"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"}
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif"}
CANCEL_DOWNLOAD = threading.Event()

class DesafioCloudflare(RuntimeError): pass

class SiteBlockedError(RuntimeError):
    """O servidor recusou a requisição e o bloqueio foi persistido."""

class PersistentBlockError(RuntimeError):
    """Há um bloqueio persistente; nenhuma requisição externa foi iniciada."""

class JsonLineFormatter(logging.Formatter):
    """Serializa eventos de log como JSON Lines, sem registrar URLs ou segredos."""
    ALLOWED_CONTEXT = {
        "work_id", "work_name", "chapter_id", "chapter_number", "operation",
        "http_status", "attempt", "duration_ms", "error_type", "pages_total",
        "pages_downloaded", "daily_used", "daily_limit", "window_used",
        "window_limit", "wait_seconds", "request_label",
    }

    def format(self, record):
        payload = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": getattr(record, "event", "message"),
            "message": record.getMessage(),
        }
        for key in self.ALLOWED_CONTEXT:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["error_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configurar_logging(config, root=ROOT):
    """Configura log rotativo JSONL; falha visivelmente se não puder persistir logs."""
    section = config["logging"]
    logger = logging.getLogger("lycantoons")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    if not section["enabled"]:
        return logger
    log_dir = Path(root) / section["directory"]
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "lycantoons.log", maxBytes=section["max_bytes"],
            backupCount=section["backup_count"], encoding="utf-8",
        )
        handler.setFormatter(JsonLineFormatter())
        logger.addHandler(handler)
    except OSError as exc:
        raise RuntimeError(f"Não foi possível inicializar os logs em {log_dir}: {exc}. Execução cancelada.") from exc
    return logger


def log_event(level, event, message, **context):
    """Emite apenas campos contextuais permitidos pelo formatador."""
    extra = {k: v for k, v in context.items() if k in JsonLineFormatter.ALLOWED_CONTEXT and v is not None}
    getattr(logging.getLogger("lycantoons"), level)(message, extra={"event": event, **extra})


class RequestController:
    """Serializa e espaça todas as requisições externas do programa.

    O intervalo é um limitador local de carga, não uma garantia contra bloqueios.
    Não faz retries, troca de IP, simulação de usuário ou contorno de desafios.
    """
    BLOCK_STATUSES = {403, 429, 503}

    RETRYABLE_HTTP_STATUSES = {500, 502, 504}

    def __init__(self, min_interval_seconds=10.0, clock=None, sleeper=None, state_path=None,
                 retry_base_seconds=5.0, retry_max_attempts=3, retry_max_delay_seconds=60.0):
        if min_interval_seconds < 0:
            raise ValueError("O intervalo mínimo não pode ser negativo.")
        self.min_interval_seconds = float(min_interval_seconds)
        self._clock = clock or time.monotonic
        self._sleep = sleeper or time.sleep
        self._last_request_at = None
        self.request_count = 0
        self.total_wait_seconds = 0.0
        self.state_path = Path(state_path) if state_path else None
        if retry_base_seconds < 0 or retry_max_attempts < 1 or retry_max_delay_seconds < 0:
            raise ValueError("Parâmetros de retry inválidos.")
        self.retry_base_seconds = float(retry_base_seconds)
        self.retry_max_attempts = int(retry_max_attempts)
        self.retry_max_delay_seconds = float(retry_max_delay_seconds)
        self.retry_count = 0

    def block_state(self):
        """Lê o estado persistido a cada operação, inclusive entre execuções."""
        if self.state_path is None or not self.state_path.exists():
            return None
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(state, dict):
                raise ValueError("O estado precisa ser um objeto JSON.")
            return state
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            # Falha fechada: estado ilegível nunca libera acesso por engano.
            raise PersistentBlockError(
                f"Não foi possível validar {self.state_path.name}; requisições externas bloqueadas. Motivo: {exc}"
            ) from exc

    def ensure_allowed(self):
        state = self.block_state()
        if state and state.get("blocked") is True:
            status = state.get("http_status") or "não registrado"
            when = state.get("blocked_at_utc", "data desconhecida")
            reason = state.get("reason", "bloqueio registrado")
            raise PersistentBlockError(
                f"Bloqueio persistente ativo (HTTP {status}, {when}): {reason}. "
                "Nenhuma requisição foi iniciada. A liberação exige confirmação manual."
            )

    def activate_block(self, label, status, reason=None):
        """Persiste o bloqueio antes de devolver o controle ao chamador."""
        state = {
            "blocked": True,
            "http_status": int(status),
            "request_label": str(label),
            "blocked_at_utc": datetime.now(timezone.utc).isoformat(),
            "reason": reason or f"Servidor respondeu HTTP {status}.",
        }
        if self.state_path is not None:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.state_path)
        log_event("error", "circuit_breaker_activated", "Bloqueio persistente ativado", request_label=label, http_status=status)
        return state

    def clear_block(self, release_note="Liberação manual confirmada"):
        """Registra liberação manual; não verifica se o servidor realmente liberou."""
        if self.state_path is None:
            return
        state = self.block_state()
        if not state or state.get("blocked") is not True:
            return
        released = {
            "blocked": False,
            "previous_http_status": state.get("http_status"),
            "previous_blocked_at_utc": state.get("blocked_at_utc"),
            "released_at_utc": datetime.now(timezone.utc).isoformat(),
            "release_note": str(release_note),
        }
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(released, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)
        log_event("warning", "circuit_breaker_released", "Liberação manual registrada; servidor não foi testado", request_label=state.get("request_label"))

    def execute(self, label, operation):
        """Aguarda o intervalo global e executa exatamente uma tentativa."""
        self.ensure_allowed()
        now = self._clock()
        if self._last_request_at is not None:
            remaining = self.min_interval_seconds - (now - self._last_request_at)
            if remaining > 0:
                self._sleep(remaining)
                self.total_wait_seconds += remaining
        # Contabiliza a tentativa antes de chamar a operação, inclusive se falhar.
        self._last_request_at = self._clock()
        self.request_count += 1
        started = time.monotonic()
        try:
            response = operation()
        except Exception as exc:
            log_event("error", "request_failed", "Falha durante requisição externa", operation=label,
                      duration_ms=round((time.monotonic() - started) * 1000), error_type=type(exc).__name__)
            raise
        status = getattr(response, "status_code", None)
        if status is None:
            status = getattr(response, "status", None)
        log_event("info" if status == 200 else "warning", "request_finished", "Requisição externa finalizada",
                  operation=label, http_status=status, duration_ms=round((time.monotonic() - started) * 1000))
        if status in self.BLOCK_STATUSES:
            self.activate_block(label, status)
            raise SiteBlockedError(
                f"O servidor recusou a requisição {label} (HTTP {status}). "
                f"Bloqueio persistido em {self.state_path.name if self.state_path else 'estado local'}. "
                "A operação foi interrompida; não haverá novas tentativas automáticas."
            )
        return response

    @staticmethod
    def _retry_after_seconds(response):
        """Interpreta Retry-After em segundos ou como data HTTP; None se ausente/inválido."""
        headers = getattr(response, "headers", {}) or {}
        value = headers.get("Retry-After") or headers.get("retry-after")
        if value is None:
            return None
        try:
            return max(0.0, float(value.strip()))
        except (TypeError, ValueError):
            try:
                when = parsedate_to_datetime(value)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return None

    def execute_with_retry(self, label, operation, retryable_exceptions=(),
                           max_attempts=None, base_delay=None):
        """Repete apenas falhas transitórias explicitamente autorizadas.

        HTTP 403/429/503 continua sendo tratado por execute() como bloqueio fatal.
        Respostas 500/502/504 podem ser repetidas, respeitando Retry-After.
        Exceções fora de retryable_exceptions são propagadas sem repetição.
        """
        attempts_limit = self.retry_max_attempts if max_attempts is None else int(max_attempts)
        base = self.retry_base_seconds if base_delay is None else float(base_delay)
        if attempts_limit < 1 or base < 0:
            raise ValueError("Limite de tentativas e atraso base precisam ser válidos.")

        for attempt in range(1, attempts_limit + 1):
            try:
                response = self.execute(label, operation)
            except (SiteBlockedError, PersistentBlockError):
                raise
            except Exception as exc:
                if not retryable_exceptions or not isinstance(exc, retryable_exceptions) or attempt >= attempts_limit:
                    raise
                delay = min(self.retry_max_delay_seconds, base * (2 ** (attempt - 1)))
                self._sleep(delay)
                self.total_wait_seconds += delay
                self.retry_count += 1
                log_event("warning", "retry_scheduled", "Nova tentativa após falha transitória", operation=label,
                          attempt=attempt + 1, wait_seconds=delay, error_type=type(exc).__name__)
                continue

            status = getattr(response, "status_code", None)
            if status is None:
                status = getattr(response, "status", None)
            if status not in self.RETRYABLE_HTTP_STATUSES or attempt >= attempts_limit:
                return response

            retry_after = self._retry_after_seconds(response)
            exponential = min(self.retry_max_delay_seconds, base * (2 ** (attempt - 1)))
            delay = max(exponential, retry_after or 0.0)
            self._sleep(delay)
            self.total_wait_seconds += delay
            self.retry_count += 1
            log_event("warning", "retry_scheduled", "Nova tentativa após resposta HTTP transitória", operation=label,
                      attempt=attempt + 1, wait_seconds=delay, http_status=status)

        raise RuntimeError("Fluxo de retry terminou inesperadamente.")

    def snapshot(self):
        return {
            "requests": self.request_count,
            "retries": self.retry_count,
            "intervalo_minimo_segundos": self.min_interval_seconds,
            "espera_acumulada_segundos": round(self.total_wait_seconds, 3),
        }

DEFAULT_CONFIG = {
    "requests": {"min_interval_seconds": 10.0},
    "retry": {"max_attempts": 3, "base_delay_seconds": 5.0, "max_delay_seconds": 60.0},
    "timeouts": {"http_seconds": 40, "browser_navigation_ms": 60000},
    "download": {"page_interval_seconds": 2.0, "chapter_interval_seconds": 5.0},
    "limits": {"daily_chapter_limit": 60, "rolling_window_chapter_limit": 30, "rolling_window_hours": 6},
    "logging": {"enabled": True, "directory": "logs", "max_bytes": 2097152, "backup_count": 5},
}


def _validar_config(config):
    """Valida esquema e limites; não aceita chaves desconhecidas silenciosamente."""
    if not isinstance(config, dict) or set(config) != set(DEFAULT_CONFIG):
        raise ValueError("config.json: seções inválidas. Esperadas: requests, retry, timeouts, download, limits e logging.")
    for section, defaults in DEFAULT_CONFIG.items():
        value = config.get(section)
        if not isinstance(value, dict) or set(value) != set(defaults):
            raise ValueError(f"config.json: chaves inválidas na seção '{section}'.")
        for key, default in defaults.items():
            item = value[key]
            if isinstance(default, bool):
                valid = isinstance(item, bool)
            elif isinstance(default, str):
                valid = isinstance(item, str)
            elif isinstance(default, int):
                valid = isinstance(item, int) and not isinstance(item, bool)
            else:
                valid = isinstance(item, (int, float)) and not isinstance(item, bool)
            if not valid:
                raise ValueError(f"config.json: '{section}.{key}' tem tipo inválido.")
            if isinstance(item, (int, float)) and not isinstance(item, bool) and item < 0:
                raise ValueError(f"config.json: '{section}.{key}' não pode ser negativo.")
    if (config["retry"]["max_attempts"] < 1 or config["timeouts"]["http_seconds"] < 1
            or config["timeouts"]["browser_navigation_ms"] < 1
            or config["limits"]["daily_chapter_limit"] < 1
            or config["limits"]["rolling_window_chapter_limit"] < 1
            or config["limits"]["rolling_window_hours"] <= 0
            or config["logging"]["max_bytes"] < 1
            or config["logging"]["backup_count"] < 0
            or not isinstance(config["logging"]["enabled"], bool)
            or not isinstance(config["logging"]["directory"], str)
            or not config["logging"]["directory"].strip()):
        raise ValueError("config.json: tentativas e timeouts precisam ser maiores que zero; limites e parâmetros de log precisam ser válidos.")
    return config


def carregar_config(path=CONFIG_PATH):
    """Carrega config.json; cria defaults somente quando o arquivo não existe."""
    path = Path(path)
    if not path.exists():
        config = json.loads(json.dumps(DEFAULT_CONFIG))
        path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return config
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Não foi possível ler {path.name}: {exc}. Corrija o arquivo; nenhuma configuração padrão será aplicada silenciosamente.") from exc
    try:
        return _validar_config(config)
    except ValueError as exc:
        raise RuntimeError(str(exc) + " Nenhuma requisição será iniciada até corrigir o arquivo.") from exc


class DailyLimitReached(RuntimeError):
    """O orçamento diário local de capítulos foi atingido."""


class RollingWindowLimitReached(RuntimeError):
    """O limite de capítulos na janela móvel foi atingido."""


class DailyChapterBudget:
    """Limites persistentes: máximo diário e máximo em qualquer janela móvel.

    Reservas de capítulos iniciados contam mesmo se houver interrupção/falha.
    O contador diário usa a data local; a janela móvel usa timestamps absolutos
    e, portanto, continua valendo ao atravessar a meia-noite.
    """
    def __init__(self, state_path, daily_limit, rolling_limit=30, window_hours=6,
                 now_provider=None, today_provider=None):
        for name, value in (("daily_limit", daily_limit), ("rolling_limit", rolling_limit)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} precisa ser um inteiro maior que zero.")
        if isinstance(window_hours, bool) or not isinstance(window_hours, (int, float)) or window_hours <= 0:
            raise ValueError("window_hours precisa ser maior que zero.")
        self.state_path = Path(state_path)
        self.daily_limit = daily_limit
        self.rolling_limit = rolling_limit
        self.window_hours = float(window_hours)
        self._now = now_provider or (lambda: datetime.now().astimezone())
        self._today_override = today_provider

    def _current(self):
        now = self._now()
        if now.tzinfo is None:
            raise RuntimeError("Relógio do orçamento retornou horário sem fuso; reservas bloqueadas.")
        return now.astimezone()

    def _today(self, now=None):
        if self._today_override:
            return self._today_override()
        return (now or self._current()).date().isoformat()

    def _load(self, now):
        if not self.state_path.exists():
            return {"date": self._today(now), "reserved": [], "events": []}
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("date"), str):
                raise ValueError("estrutura inválida")
            reserved = data.get("reserved")
            if not isinstance(reserved, list) or not all(isinstance(x, str) for x in reserved):
                raise ValueError("lista de reservas inválida")
            events = data.get("events")
            if events is None:
                # Migração conservadora do formato da etapa 5: reservas antigas
                # são tratadas como feitas agora, evitando zerar a janela por upgrade.
                stamp = now.isoformat()
                events = [{"key": key, "at": stamp} for key in reserved]
            if not isinstance(events, list):
                raise ValueError("lista de eventos inválida")
            for event in events:
                if (not isinstance(event, dict) or not isinstance(event.get("key"), str)
                        or not isinstance(event.get("at"), str)):
                    raise ValueError("evento de reserva inválido")
                datetime.fromisoformat(event["at"])
            return {"date": data["date"], "reserved": reserved, "events": events}
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            raise RuntimeError(f"Estado do orçamento ilegível ({self.state_path.name}); downloads bloqueados: {exc}") from exc

    def _save(self, data):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.state_path)

    def _recent_events(self, data, now):
        cutoff = now.timestamp() - self.window_hours * 3600
        recent = []
        for event in data["events"]:
            stamp = datetime.fromisoformat(event["at"])
            if stamp.tzinfo is None:
                raise RuntimeError("Evento de orçamento sem fuso horário; downloads bloqueados.")
            if stamp.timestamp() > now.timestamp() + 60:
                raise RuntimeError("Estado do orçamento contém reserva futura; downloads bloqueados.")
            if stamp.timestamp() > cutoff:
                recent.append(event)
        return recent

    def _current_data(self, now):
        data = self._load(now)
        today = self._today(now)
        if data["date"] != today:
            data["date"] = today
            data["reserved"] = []
        data["events"] = self._recent_events(data, now)
        return data

    def snapshot(self):
        now = self._current()
        data = self._current_data(now)
        daily_used = len(data["reserved"])
        window_used = len(data["events"])
        return {
            "date": self._today(now), "used": daily_used, "limit": self.daily_limit,
            "remaining": max(0, self.daily_limit - daily_used),
            "window_used": window_used, "window_limit": self.rolling_limit,
            "window_remaining": max(0, self.rolling_limit - window_used),
            "window_hours": self.window_hours,
        }

    def reserve(self, work_id, chapter_id):
        key = f"{work_id}:{chapter_id}"
        now = self._current()
        data = self._current_data(now)
        if key in data["reserved"]:
            return self.snapshot()
        if len(data["reserved"]) >= self.daily_limit:
            log_event("warning", "daily_budget_reached", "Limite diário de capítulos atingido",
                      daily_used=len(data["reserved"]), daily_limit=self.daily_limit)
            raise DailyLimitReached(
                f"Limite diário atingido: {len(data['reserved'])}/{self.daily_limit} capítulos. "
                "Nenhuma nova consulta foi iniciada. O orçamento será renovado na próxima data local."
            )
        if len(data["events"]) >= self.rolling_limit:
            oldest = min(datetime.fromisoformat(event["at"]) for event in data["events"])
            release_at = oldest + timedelta(hours=self.window_hours)
            wait_seconds = max(0, int((release_at - now).total_seconds()))
            log_event("warning", "rolling_window_limit_reached", "Limite da janela móvel atingido",
                      window_used=len(data["events"]), window_limit=self.rolling_limit, wait_seconds=wait_seconds)
            raise RollingWindowLimitReached(
                f"Limite móvel atingido: {len(data['events'])}/{self.rolling_limit} capítulos nas últimas "
                f"{self.window_hours:g} horas. Próxima vaga estimada em {release_at.astimezone().strftime('%H:%M:%S')} "
                f"(aguarde aproximadamente {wait_seconds // 60} min)."
            )
        data["reserved"].append(key)
        data["events"].append({"key": key, "at": now.isoformat()})
        self._save(data)
        result = self.snapshot()
        log_event("info", "chapter_reserved", "Capítulo reservado no orçamento local",
                  work_id=str(work_id), chapter_id=str(chapter_id), daily_used=result["used"],
                  daily_limit=result["limit"], window_used=result["window_used"], window_limit=result["window_limit"])
        return result


CONFIG = carregar_config()
LOGGER = configurar_logging(CONFIG, ROOT)
log_event("info", "program_initialized", "Gerenciador iniciado", operation="startup")
DAILY_BUDGET = DailyChapterBudget(
    ROOT / "quota_state.json", CONFIG["limits"]["daily_chapter_limit"],
    CONFIG["limits"]["rolling_window_chapter_limit"], CONFIG["limits"]["rolling_window_hours"],
)
REQUEST_CONTROLLER = RequestController(
    min_interval_seconds=CONFIG["requests"]["min_interval_seconds"],
    state_path=ROOT / "session_state.json",
    retry_base_seconds=CONFIG["retry"]["base_delay_seconds"],
    retry_max_attempts=CONFIG["retry"]["max_attempts"],
    retry_max_delay_seconds=CONFIG["retry"]["max_delay_seconds"],
)


def pausa(seconds):
    """Pausa fixa entre operações locais de download; não simula comportamento humano."""
    seconds = float(seconds)
    if seconds > 0:
        time.sleep(seconds)

def iniciar_status_pagina(indice, total):
    """Exibe a confirmação clássica antes de obter uma página no Edge."""
    print(f"  Página {indice}/{total}: obtendo no Edge...", end=" ", flush=True)

def finalizar_status_pagina():
    """Fecha a linha clássica de confirmação após validar e salvar a imagem."""
    print("OK", flush=True)
class DownloadProgress:
    """Painel textual compacto; ETA limitado às páginas conhecidas do capítulo atual."""
    def __init__(self, output=None, clock=None):
        self.output = output or sys.stdout
        self.clock = clock or time.monotonic
        self.started_at = self.clock()
        self.chapter_started_at = None
        self.chapter_index = 0
        self.chapter_total = 0
        self.chapter_number = "-"
        self.pages_total = 0
        self.pages_done = 0
        self.pages_downloaded = 0
        self.session_pages_downloaded = 0
        self.last_line_length = 0
        self.budget_label = "limites indisponíveis"

    @staticmethod
    def _duration(seconds):
        seconds = max(0, int(seconds))
        hours, rem = divmod(seconds, 3600)
        minutes, secs = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"

    def _render(self, state="baixando"):
        now = self.clock()
        elapsed = max(0.0, now - self.started_at)
        rate = self.session_pages_downloaded / elapsed if elapsed > 0 else 0.0
        remaining = max(0, self.pages_total - self.pages_done)
        chapter_elapsed = max(0.001, now - self.chapter_started_at) if self.chapter_started_at is not None else 0.001
        page_rate = self.pages_downloaded / chapter_elapsed
        eta = self._duration(remaining / page_rate) if page_rate > 0 and remaining > 0 else (
            "00:00" if remaining == 0 and self.pages_total else "calculando")
        line = (f"[{self.chapter_index}/{self.chapter_total}] Cap. {self.chapter_number} | "
                f"Páginas {self.pages_done}/{self.pages_total} | Velocidade {rate * 60:.1f} pág/min | "
                f"Decorrido {self._duration(elapsed)} | ETA capítulo {eta} | {state} | {self.budget_label}")
        width = min(180, max(80, self.last_line_length, len(line)))
        self.output.write("\r" + line[:180].ljust(width))
        self.output.flush()
        self.last_line_length = width

    def start_chapter(self, index, total, number, pages_total, budget):
        self.chapter_started_at = self.clock()
        self.chapter_index, self.chapter_total = index, total
        self.chapter_number = str(number)
        self.pages_total, self.pages_done, self.pages_downloaded = pages_total, 0, 0
        self.budget_label = f"dia {budget['used']}/{budget['limit']} | 6h {budget['window_used']}/{budget['window_limit']}"
        self._render()

    def page_completed(self, downloaded=True):
        self.pages_done = min(self.pages_total, self.pages_done + 1)
        if downloaded:
            self.pages_downloaded += 1
            self.session_pages_downloaded += 1
        self._render()

    def chapter_finished(self, state="concluído"):
        self._render(state)
        self.output.write("\n")
        self.output.flush()

    def interrupted(self, state="interrompido"):
        if self.chapter_started_at is not None:
            self._render(state)
            self.output.write("\n")
            self.output.flush()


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
    return WORKS_ROOT / str(obra["pasta"])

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
                        destino = WORKS_ROOT / pasta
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
        destino = WORKS_ROOT / "Necromante_Catastrofico_necromante-catastrofico"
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
                    "url": SITE + "/series/necromante-catastrofico", "fonte": "lycantoons",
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
    WORKS_ROOT.mkdir(parents=True, exist_ok=True)
    for pasta in sorted(WORKS_ROOT.iterdir(), key=lambda x: x.name.casefold()):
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
            "url": f"{SITE}/series/{slug}", "fonte": "lycantoons", "pasta": pasta.name,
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
                obra["diretorio"] = str((WORKS_ROOT / obra["pasta"]).resolve())
        except (OSError, json.JSONDecodeError, ValueError, KeyError):
            print("AVISO: catálogo inválido. Não será sobrescrito automaticamente.")
            raise

    # Importa pastas que já contêm mapas válidos, sem tocar nas imagens ou nos mapas.
    slugs = {str(o.get("slug", "")).casefold() for o in dados}
    ids = {str(o.get("id", "")).casefold() for o in dados}
    pastas = {str(o.get("pasta", "")).casefold() for o in dados}
    novas = [o for o in descobrir_obras_locais()
             if o["slug"].casefold() not in slugs and o["id"].casefold() not in ids
             and o["pasta"].casefold() not in pastas]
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
        r = REQUEST_CONTROLLER.execute_with_retry("mapa_da_obra", lambda: requests.get(url, headers=HEADERS, timeout=CONFIG["timeouts"]["http_seconds"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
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
            if isinstance(erro_online, (DesafioCloudflare, SiteBlockedError, PersistentBlockError)):
                raise erro_online
            raise RuntimeError("Consulta do mapa cancelada ou HTML local não fornecido.")
        arquivo = Path(caminho).expanduser()
        if not arquivo.is_file():
            raise FileNotFoundError(f"Arquivo HTML não encontrado: {arquivo}")
        html = arquivo.read_text(encoding="utf-8", errors="replace")
        obj, caps = extrair_series(html)

    nome = str(obj.get("nome") or obj.get("titulo") or slug.replace("-", " ").title())
    return {"id": str(obj["id"]), "slug": slug, "nome": nome, "url": f"{SITE}/series/{slug}", "fonte": "lycantoons", "capitulos": caps}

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
        destino = WORKS_ROOT / info["pasta"]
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


def carregar_manifesto_indice(pasta):
    """Lê manifesto tolerando linhas inválidas; mantém o último registro por página."""
    indice = {}
    caminho = pasta / "manifesto.jsonl"
    if not caminho.exists():
        return indice
    try:
        with caminho.open("r", encoding="utf-8") as arquivo:
            for linha in arquivo:
                try:
                    registro = json.loads(linha)
                    pagina = registro.get("pagina")
                    if isinstance(pagina, int) and pagina > 0:
                        indice[pagina] = registro
                except (json.JSONDecodeError, AttributeError):
                    continue
    except OSError:
        return indice
    return indice


def validar_arquivo_pagina(pasta, indice, manifesto=None):
    """Valida assinatura real da imagem e, quando disponível, o SHA-256 do manifesto."""
    candidatos = arquivos_cap(pasta, indice)
    if len(candidatos) != 1:
        return False, None, "ausente" if not candidatos else "arquivos duplicados para a página"
    arquivo = candidatos[0]
    try:
        conteudo = arquivo.read_bytes()
    except OSError as exc:
        return False, arquivo, f"erro de leitura: {exc}"
    extensao = detectar_ext(conteudo)
    if not extensao or extensao != arquivo.suffix.lower():
        return False, arquivo, "assinatura da imagem inválida ou extensão incompatível"
    if len(conteudo) < 500:
        return False, arquivo, "arquivo menor que o mínimo operacional de 500 bytes"
    registro = (manifesto or {}).get(indice)
    if registro:
        nome_registrado = registro.get("arquivo")
        hash_registrado = registro.get("sha256")
        if nome_registrado and Path(str(nome_registrado)).name != arquivo.name:
            return False, arquivo, "arquivo não corresponde ao manifesto"
        if hash_registrado and hashlib.sha256(conteudo).hexdigest().lower() != str(hash_registrado).lower():
            return False, arquivo, "SHA-256 divergente do manifesto"
    return True, arquivo, "válido"


def capitulo_completo_local(pasta, total_paginas):
    if not isinstance(total_paginas, int) or total_paginas < 1:
        return False
    manifesto = carregar_manifesto_indice(pasta)
    if any(pasta.glob("*.part")):
        return False
    return all(validar_arquivo_pagina(pasta, i, manifesto)[0] for i in range(1, total_paginas + 1))


def _mover_para_quarentena(arquivo, pasta):
    """Preserva arquivos suspeitos sem apagá-los nem sobrescrever versões anteriores."""
    destino_dir = pasta / "quarentena"
    destino_dir.mkdir(parents=True, exist_ok=True)
    base = f"{arquivo.name}.{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.suspeito"
    destino = destino_dir / base
    contador = 1
    while destino.exists():
        destino = destino_dir / f"{base}.{contador}"
        contador += 1
    arquivo.replace(destino)
    return destino


def reconciliar_capitulo(pasta, total_paginas, aplicar=False):
    """Audita um capítulo e, opcionalmente, corrige apenas marcadores/arquivos locais.

    Nunca apaga conteúdo: arquivos inválidos, duplicados e .part são movidos para
    quarentena. O manifesto original é preservado integralmente.
    """
    pasta = Path(pasta)
    manifesto = carregar_manifesto_indice(pasta)
    validos = []
    problemas = []
    para_quarentena = []
    for numero in range(1, total_paginas + 1):
        ok, arquivo, motivo = validar_arquivo_pagina(pasta, numero, manifesto)
        if ok:
            validos.append(numero)
        else:
            problemas.append((numero, motivo))
            if arquivo is not None:
                para_quarentena.append(arquivo)
            # Duplicatas: todos os arquivos dessa página precisam sair do caminho ativo.
            if motivo == "arquivos duplicados para a página":
                para_quarentena.extend(arquivos_cap(pasta, numero))
    temporarios = [x for x in pasta.glob("*.part") if x.is_file()]
    if temporarios:
        problemas.extend((0, f"temporário interrompido: {x.name}") for x in temporarios)
        para_quarentena.extend(temporarios)
    completo = len(validos) == total_paginas and not temporarios
    marcador = pasta / ".ok"
    marcador_antes = marcador.exists()
    acoes = []
    if aplicar:
        for arquivo in dict.fromkeys(para_quarentena):
            if arquivo.exists():
                destino = _mover_para_quarentena(arquivo, pasta)
                acoes.append(f"movido para quarentena: {destino.name}")
        # Recalcula após a quarentena, sem confiar no estado anterior.
        completo = capitulo_completo_local(pasta, total_paginas)
        if completo and not marcador.exists():
            marcador.touch()
            acoes.append("marcador .ok criado")
        elif not completo and marcador.exists():
            marcador.unlink()
            acoes.append("marcador .ok removido por inconsistência")
    return {
        "total": total_paginas, "validos": len(validos), "faltantes_ou_invalidos": problemas,
        "completo": completo, "marcador_ok": marcador_antes,
        "marcador_consistente": marcador_antes == completo, "acoes": acoes,
    }


def reconciliar_obra(obra, aplicar=False):
    """Audita todos os capítulos com contagem conhecida; padrão é somente leitura."""
    raiz = raiz_obra(obra)
    resultados = []
    for capitulo in carregar_caps(obra):
        numero = chave(capitulo["numero"])
        pasta = raiz / pasta_cap(numero)
        cache = raiz / "api_cache" / f"{capitulo['id']}.json"
        esperado = capitulo.get("pageCount")
        if not esperado and cache.exists():
            try:
                esperado = len(json.loads(cache.read_text(encoding="utf-8-sig")).get("pages", []))
            except (OSError, json.JSONDecodeError, AttributeError, TypeError):
                esperado = None
        if not esperado:
            resultados.append((numero, None, "sem contagem de páginas"))
            continue
        resultado = reconciliar_capitulo(pasta, int(esperado), aplicar=aplicar)
        resultados.append((numero, resultado, None))
    return resultados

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
        manifesto = carregar_manifesto_indice(pasta)
        faltam = [i for i in range(1, int(esperado)+1) if not validar_arquivo_pagina(pasta, i, manifesto)[0]]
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

def api_dados(c, raiz, page=None):
    cache = raiz / "api_cache" / f"{c['id']}.json"
    if cache.exists():
        dados = json.loads(cache.read_text(encoding="utf-8-sig"))
    elif page is not None:
        r = REQUEST_CONTROLLER.execute_with_retry("api_capitulo", lambda: page.goto(API.format(id=c["id"]), wait_until="domcontentloaded", timeout=CONFIG["timeouts"]["browser_navigation_ms"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
        if r is None or r.status != 200:
            status = r.status if r else "sem resposta"
            raise RuntimeError(f"API não disponível (HTTP {status}).")
        ct = (r.headers.get("content-type") or "").lower()
        if "json" not in ct: raise RuntimeError(f"A API não retornou JSON (Content-Type: {ct}).")
        dados = r.json()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        response = REQUEST_CONTROLLER.execute_with_retry("api_capitulo_http", lambda: requests.get(API.format(id=c["id"]), headers=HEADERS, timeout=CONFIG["timeouts"]["http_seconds"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
        if response.status_code in (403,429,503):
            REQUEST_CONTROLLER.activate_block("api_capitulo_http", response.status_code, "A fonte recusou o acesso à API do capítulo.")
            raise RuntimeError(f"HTTP {response.status_code}: acesso recusado.")
        response.raise_for_status()
        if "json" not in (response.headers.get("content-type") or "").lower():
            raise RuntimeError("A API não retornou JSON.")
        dados=response.json()
        cache.parent.mkdir(parents=True,exist_ok=True)
        cache.write_text(json.dumps(dados,ensure_ascii=False,indent=2),encoding="utf-8")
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

def filtrar_capitulos_intervalo(capitulos, intervalo=None):
    """Filtra capítulos por intervalo inclusivo; None representa a obra inteira."""
    ordenados = sorted(capitulos, key=lambda c: float(c["numero"]))
    if intervalo is None:
        return ordenados
    inicio, fim = map(float, intervalo)
    if inicio > fim:
        raise ValueError("Capítulo inicial deve ser menor ou igual ao final.")
    return [c for c in ordenados if inicio <= float(c["numero"]) <= fim]


def baixar_obra(obra, intervalo=None, engine="playwright", fallback_playwright=True):
    CANCEL_DOWNLOAD.clear()
    if (engine == "playwright" or fallback_playwright) and sync_playwright is None:
        print("Playwright não instalado. Execute: python -m pip install playwright")
        if engine == "playwright": return {"status": "failed", "reason": "playwright_unavailable"}
        fallback_playwright = False
    caps = filtrar_capitulos_intervalo(carregar_caps(obra), intervalo); raiz = raiz_obra(obra)
    if not caps:
            print("Nenhum capítulo encontrado no intervalo informado.")
            return {"status": "failed", "reason": "empty_interval", "chapters": 0}
    print(f"\nPreparando Edge para: {obra['nome']}")
    log_event("info", "download_session_started", "Sessão de download iniciada",
              work_id=str(obra.get("id", obra.get("slug", "obra"))), work_name=obra.get("nome"), operation="download")
    manager = pw = browser = page = None
    def ensure_browser():
        nonlocal manager, pw, browser, page
        if page is None:
            if sync_playwright is None: raise RuntimeError("Playwright não está instalado para o fallback.")
            manager = sync_playwright(); pw = manager.start()
            browser = pw.chromium.launch(channel="msedge", headless=False)
            page = browser.new_page()
        return page
    try:
        if engine == "playwright": ensure_browser()
        total = len(caps); processados = 0; erros = 0; motivo_parada = "completed"
        painel = DownloadProgress()
        for pos, c in enumerate(caps, 1):
            if CANCEL_DOWNLOAD.is_set():
                motivo_parada = "cancelled"
                break
            n = chave(c["numero"]); pasta = raiz / pasta_cap(n); pasta.mkdir(parents=True, exist_ok=True)
            esperado_local = c.get("pageCount")
            cache_local = raiz / "api_cache" / f"{c['id']}.json"
            if not esperado_local and cache_local.exists():
                try: esperado_local = len(json.loads(cache_local.read_text(encoding="utf-8-sig")).get("pages", []))
                except Exception: esperado_local = None
            if (pasta / ".ok").exists() and esperado_local and capitulo_completo_local(pasta, int(esperado_local)):
                continue
            if (pasta / ".ok").exists():
                (pasta / ".ok").unlink(missing_ok=True)
            try:
                budget = DAILY_BUDGET.reserve(obra.get("id", obra.get("slug", "obra")), c["id"])
            except DailyLimitReached as e:
                print(f"\nLIMITE DIÁRIO: {e}")
                motivo_parada = "paused_limit"
                break
            except RollingWindowLimitReached as e:
                print(f"\nLIMITE DA JANELA MÓVEL: {e}")
                motivo_parada = "paused_limit"
                break
            log_event("info", "chapter_started", "Processamento do capítulo iniciado",
                      work_id=str(obra.get("id", obra.get("slug", "obra"))), work_name=obra.get("nome"),
                      chapter_id=str(c["id"]), chapter_number=str(n), daily_used=budget["used"],
                      daily_limit=budget["limit"], window_used=budget["window_used"], window_limit=budget["window_limit"])
            print(f"\n[{pos}/{total}] Capítulo {n} — consultando páginas... "
                  f"(dia: {budget['used']}/{budget['limit']} | 6h: {budget['window_used']}/{budget['window_limit']})")
            try:
                try:
                    urls = api_dados(c, raiz, page if engine == "playwright" else None)
                except Exception as api_exc:
                    msg=str(api_exc).casefold()
                    denied=any(x in msg for x in ("http 403","http 429","http 503","persistentblockerror","siteblockederror"))
                    if engine != "native" or not fallback_playwright or denied: raise
                    urls = api_dados(c, raiz, ensure_browser())
                painel.start_chapter(pos, total, n, len(urls), budget)
                print()
                baixadas = 0
                manifesto_local = carregar_manifesto_indice(pasta)
                for i, url in enumerate(urls, 1):
                    if CANCEL_DOWNLOAD.is_set():
                        motivo_parada = "cancelled"
                        break
                    valido, arquivo_existente, motivo = validar_arquivo_pagina(pasta, i, manifesto_local)
                    for temporario in pasta.glob(f"{i:04d}.part"):
                        if temporario.is_file():
                            _mover_para_quarentena(temporario, pasta)
                    if valido:
                        painel.page_completed(downloaded=False)
                        continue
                    if arquivo_existente is not None:
                        _mover_para_quarentena(arquivo_existente, pasta)
                    print()
                    iniciar_status_pagina(i, len(urls))
                    try:
                        if page is not None:
                            resposta = REQUEST_CONTROLLER.execute_with_retry("imagem_capitulo", lambda: page.goto(url, wait_until="domcontentloaded", timeout=CONFIG["timeouts"]["browser_navigation_ms"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
                            if resposta is None or resposta.status != 200:
                                status = resposta.status if resposta else "sem resposta"
                                raise RuntimeError(f"HTTP {status}: imagem não disponível.")
                            ct = (resposta.headers.get("content-type") or "").lower(); corpo = resposta.body()
                        else:
                            resposta = REQUEST_CONTROLLER.execute_with_retry("imagem_capitulo_http", lambda: requests.get(url, headers=HEADERS, timeout=CONFIG["timeouts"]["http_seconds"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
                            if resposta.status_code in (403,429,503):
                                REQUEST_CONTROLLER.activate_block("imagem_capitulo_http", resposta.status_code, "A fonte recusou o acesso à imagem.")
                                raise RuntimeError(f"HTTP {resposta.status_code}: acesso recusado.")
                            resposta.raise_for_status(); ct=(resposta.headers.get("content-type") or "").lower(); corpo=resposta.content
                        if not ct.startswith("image/"): raise RuntimeError(f"Resposta não é imagem ({ct}).")
                        ext = detectar_ext(corpo)
                        if not ext or len(corpo) < 500: raise RuntimeError("Conteúdo recebido não passou na validação de imagem.")
                    except Exception as image_exc:
                        msg=str(image_exc).casefold()
                        denied=any(x in msg for x in ("http 403","http 429","http 503","persistentblockerror","siteblockederror"))
                        if engine != "native" or not fallback_playwright or denied: raise
                        resposta=REQUEST_CONTROLLER.execute_with_retry("imagem_capitulo_browser_fallback", lambda: ensure_browser().goto(url, wait_until="domcontentloaded", timeout=CONFIG["timeouts"]["browser_navigation_ms"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
                        if resposta is None or resposta.status != 200: raise RuntimeError(f"HTTP {resposta.status if resposta else 'sem resposta'} no fallback de imagem.")
                        ct=(resposta.headers.get("content-type") or "").lower(); corpo=resposta.body()
                        if not ct.startswith("image/"): raise RuntimeError(f"Fallback não retornou imagem ({ct}).")
                        ext = detectar_ext(corpo)
                        if not ext or len(corpo) < 500: raise RuntimeError("Imagem do fallback não passou na validação.")
                    tmp = pasta / f"{i:04d}.part"; destino = pasta / f"{i:04d}{ext}"
                    tmp.write_bytes(corpo); tmp.replace(destino)
                    registrar(pasta, {"pagina":i,"url_origem":url,"arquivo":destino.name,"bytes":len(corpo),"sha256":hashlib.sha256(corpo).hexdigest(),"coletado_em_utc":datetime.now(timezone.utc).isoformat(),"metodo_coleta":"Playwright/Microsoft Edge" if page is not None else "requests"})
                    finalizar_status_pagina()
                    baixadas += 1
                    painel.page_completed(downloaded=True)
                    pausa(CONFIG["download"]["page_interval_seconds"])
                if motivo_parada == "cancelled":
                    painel.interrupted("cancelado pelo operador")
                    break
                manifesto_atualizado = carregar_manifesto_indice(pasta)
                faltam = [i for i in range(1, len(urls)+1)
                          if not validar_arquivo_pagina(pasta, i, manifesto_atualizado)[0]]
                if not faltam:
                    (pasta / ".ok").touch(); painel.chapter_finished("concluído")
                    print(f"  CONCLUÍDO: {len(urls)} páginas.")
                    log_event("info", "chapter_completed", "Capítulo concluído", work_id=str(obra.get("id", obra.get("slug", "obra"))),
                              work_name=obra.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n),
                              pages_total=len(urls), pages_downloaded=baixadas)
                else:
                    painel.chapter_finished(f"incompleto: {len(faltam)} faltantes")
                    print(f"  INCOMPLETO: faltam {len(faltam)} páginas.")
                    log_event("warning", "chapter_incomplete", "Capítulo ficou incompleto", work_id=str(obra.get("id", obra.get("slug", "obra"))),
                              work_name=obra.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n),
                              pages_total=len(urls), pages_downloaded=baixadas)
                processados += 1; pausa(CONFIG["download"]["chapter_interval_seconds"])
            except Exception as e:
                painel.interrupted("falha")
                erros += 1; print(f"  ERRO: {e}")
                log_event("error", "chapter_failed", "Falha no processamento do capítulo",
                          work_id=str(obra.get("id", obra.get("slug", "obra"))), work_name=obra.get("nome"),
                          chapter_id=str(c.get("id", "")), chapter_number=str(n), error_type=type(e).__name__)
                with (raiz / "falhas.txt").open("a", encoding="utf-8") as f: f.write(f"Capítulo {n}: {e}\n")
                if isinstance(e, (SiteBlockedError, PersistentBlockError)) or "HTTP 403" in str(e) or "HTTP 429" in str(e) or "HTTP 503" in str(e) or "Content-Type" in str(e):
                    print("\nAcesso recusado ou bloqueio persistente. Para evitar novas requisições, o download foi encerrado.")
                    motivo_parada = "blocked"
                    break
        print(f"\nSessão encerrada. Capítulos tentados: {processados}; falhas: {erros}; "
              f"páginas baixadas: {painel.session_pages_downloaded}; "
              f"tempo total: {painel._duration(time.monotonic() - painel.started_at)}.")
        log_event("info", "download_session_finished", "Sessão de download encerrada",
                  work_id=str(obra.get("id", obra.get("slug", "obra"))), work_name=obra.get("nome"),
                  operation="download", attempt=processados, error_type="none" if erros == 0 else "chapter_errors")
        status_final = motivo_parada if motivo_parada != "completed" else ("failed" if erros else "completed")
        return {"status": status_final, "chapters": processados, "errors": erros, "pages_downloaded": painel.session_pages_downloaded}
    finally:
        try:
            if browser is not None: browser.close()
        finally:
            if pw is not None: pw.stop()
            elif manager is not None:
                try: manager.stop()
                except Exception: pass

def menu_fila(obras):
    """Gerencia fila persistente. Só executa downloads após ação explícita do usuário."""
    while True:
        try:
            data = carregar_fila(FILA_PATH)
        except ValueError as exc:
            print(f"\nFILA NÃO CARREGADA: {exc}")
            return
        titulo("FILA DE TAREFAS")
        pendentes = len(tarefas_pendentes(data))
        print(f"Tarefas: {len(data['tasks'])} | Pendentes/retomáveis: {pendentes}")
        print(" 1. Adicionar obra inteira")
        print(" 2. Adicionar intervalo de capítulos")
        print(" 3. Listar tarefas")
        print(" 4. Executar / retomar fila")
        print(" 5. Recolocar tarefas com falha na fila")
        print(" 0. Voltar")
        op = input("\nEscolha: ").strip()
        if op == "0":
            return
        if op in {"1", "2"}:
            obra = selecionar_obra(obras)
            if not obra:
                continue
            if op == "1":
                adicionar_tarefa(data, obra, "obra_inteira")
            else:
                try:
                    inicio = input("Capítulo inicial: ").strip()
                    fim = input("Capítulo final: ").strip()
                    adicionar_tarefa(data, obra, "intervalo", inicio, fim)
                except (ValueError, TypeError) as exc:
                    print(f"Intervalo inválido: {exc}")
                    aguardar()
                    continue
            salvar_fila(FILA_PATH, data)
            print("Tarefa adicionada e salva. Nenhuma conexão externa foi iniciada.")
            aguardar()
        elif op == "3":
            if not data["tasks"]:
                print("Fila vazia.")
            for i, task in enumerate(data["tasks"], 1):
                faixa = "obra inteira" if task["mode"] == "obra_inteira" else f"capítulos {task['start']}–{task['end']}"
                print(f" {i:02d}. [{task['status']}] {task['work_name']} — {faixa} — ID {task['id']}")
            aguardar()
        elif op == "5":
            falhas = [t for t in data["tasks"] if t["status"] == "failed"]
            if not falhas:
                print("Não há tarefas com falha para reprogramar.")
            else:
                confirmar = input(f"Recolocar {len(falhas)} tarefa(s) com falha como pendente? (s/N): ").strip().lower()
                if confirmar == "s":
                    for task in falhas:
                        atualizar_status(data, task["id"], "pending", None)
                    salvar_fila(FILA_PATH, data)
                    print("Tarefas reprogramadas. Nenhuma requisição foi iniciada.")
            aguardar()
        elif op == "4":
            if not tarefas_pendentes(data):
                print("Não há tarefas pendentes ou interrompidas.")
                aguardar()
                continue
            confirmar = input("Executar a fila agora? Isso fará requisições ao site. Digite EXECUTAR para confirmar: ").strip()
            if confirmar != "EXECUTAR":
                print("Execução cancelada; fila preservada.")
                aguardar()
                continue
            for task in tarefas_pendentes(data):
                obra = next((o for o in obras if str(o.get("id", "")) == task["work_id"] or o.get("slug") == task["slug"]), None)
                if obra is None:
                    atualizar_status(data, task["id"], "failed", {"reason": "work_not_in_catalog"})
                    salvar_fila(FILA_PATH, data)
                    print(f"Obra não encontrada no catálogo: {task['work_name']}. Tarefa marcada como falha.")
                    continue
                atualizar_status(data, task["id"], "running")
                salvar_fila(FILA_PATH, data)
                intervalo = (task["start"], task["end"]) if task["mode"] == "intervalo" else None
                try:
                    resultado = baixar_obra(obra, intervalo=intervalo)
                    status = (resultado or {}).get("status", "failed")
                except KeyboardInterrupt:
                    atualizar_status(data, task["id"], "interrupted", {"reason": "user_interrupt"})
                    salvar_fila(FILA_PATH, data)
                    print("Fila interrompida. A tarefa poderá ser retomada posteriormente.")
                    raise
                except Exception as exc:
                    resultado = {"reason": type(exc).__name__}
                    status = "failed"
                atualizar_status(data, task["id"], "interrupted" if status == "blocked" else (status if status in {"completed", "failed", "paused_limit", "interrupted"} else "failed"), resultado)
                salvar_fila(FILA_PATH, data)
                estado_bloqueio = REQUEST_CONTROLLER.block_state()
                if estado_bloqueio and estado_bloqueio.get("blocked") is True:
                    print("Bloqueio persistente detectado. A fila foi pausada sem iniciar outras tarefas.")
                    break
                if status == "paused_limit":
                    print("Orçamento atingido. Fila pausada; tarefas restantes foram preservadas.")
                    break
            aguardar()
        else:
            print("Opção inválida.")
            pausa(0.5)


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

def menu_estado_acesso():
    """Exibe o bloqueio persistente e permite liberação somente após confirmação."""
    titulo("ESTADO DE ACESSO")
    try:
        estado = REQUEST_CONTROLLER.block_state()
    except PersistentBlockError as exc:
        print(f"\nESTADO INCONSISTENTE: {exc}")
        print("Nenhuma requisição externa será permitida até corrigir o arquivo de estado.")
        return

    if not estado or estado.get("blocked") is not True:
        print("\nNenhum bloqueio persistente registrado.")
        return

    print("\nBLOQUEIO ATIVO — requisições externas desabilitadas")
    print(f"HTTP: {estado.get('http_status', 'desconhecido')}")
    print(f"Data UTC: {estado.get('blocked_at_utc') or 'não registrada'}")
    print(f"Operação: {estado.get('request_label', 'desconhecida')}")
    print(f"Motivo: {estado.get('reason', 'não informado')}")
    print("\nSó libere após o prazo de bloqueio e confirmação de que o acesso foi restabelecido por um canal autorizado.")
    confirmacao = input('Digite LIBERAR para registrar a liberação manual: ').strip()
    if confirmacao == "LIBERAR":
        REQUEST_CONTROLLER.clear_block("Liberação manual confirmada pelo operador após o prazo e verificação externa")
        print("\nLiberação manual registrada. Isso não confirma que o servidor aceitará novas requisições.")
    else:
        print("\nBloqueio mantido.")


def menu_obra(obra, obras):
    while True:
        titulo(obra["nome"])
        print(" 1. Continuar / iniciar download")
        print(" 2. Verificar capítulos e páginas baixadas")
        print(" 3. Atualizar lista de capítulos no site")
        print(" 4. Abrir pasta da obra")
        print(" 5. Remover obra do catálogo (mantém os arquivos)")
        print(" 6. Reconciliar arquivos e marcadores (.ok)")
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
            elif op == "6":
                titulo("RECONCILIAÇÃO LOCAL")
                print("A auditoria não acessa o site. Por padrão, apenas identifica inconsistências.")
                resultados = reconciliar_obra(obra, aplicar=False)
                for numero, resultado, erro in resultados:
                    if erro:
                        print(f"Cap. {numero}: {erro}")
                    else:
                        estado = "COMPLETO" if resultado["completo"] else "INCOMPLETO"
                        print(f"Cap. {numero}: {estado} — {resultado['validos']}/{resultado['total']} páginas válidas; "
                              f"{len(resultado['faltantes_ou_invalidos'])} problema(s)")
                print("\nNenhum arquivo foi alterado durante a auditoria.")
                confirmar = input("Aplicar correções locais? Arquivos suspeitos serão preservados em quarentena. (s/N): ").strip().lower()
                if confirmar == "s":
                    aplicados = reconciliar_obra(obra, aplicar=True)
                    total_acoes = sum(len(r[1]["acoes"]) for r in aplicados if r[1])
                    print(f"Reconciliação aplicada. Ações executadas: {total_acoes}.")
                    log_event("info", "local_reconciliation_applied", "Reconciliação local aplicada",
                              work_id=str(obra.get("id", obra.get("slug", "obra"))), work_name=obra.get("nome"),
                              operation="reconciliation", attempt=total_acoes)
                else:
                    print("Auditoria concluída sem alterações.")
                aguardar()
            elif op == "0": return
            else: print("Opção inválida."); pausa(0.5)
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
        print(f"Obras cadastradas: {len(obras)} | Dados: {ROOT} | Obras: {WORKS_ROOT}")
        print(" 1. Adicionar nova obra pelo link")
        print(" 2. Continuar / gerenciar uma obra")
        print(" 3. Verificar todas as obras")
        print(" 4. Abrir pasta da biblioteca")
        print(" 5. Listar obras cadastradas")
        print(" 6. Estado de acesso / liberação manual")
        print(" 7. Orçamento diário de capítulos")
        print(" 8. Fila de tarefas (obras e intervalos)")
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
                WORKS_ROOT.mkdir(parents=True, exist_ok=True); os.startfile(str(WORKS_ROOT))
            elif op == "5":
                titulo("OBRAS CADASTRADAS")
                if not obras:
                    print("Nenhuma obra cadastrada no catálogo.")
                else:
                    for i, obra in enumerate(obras, 1):
                        print(f" {i:02d}. {obra.get('nome') or obra.get('slug') or obra.get('pasta') or 'Obra sem nome'}")
                    print(f"\nTotal: {len(obras)} obra(s)")
                aguardar()
            elif op == "6": menu_estado_acesso(); aguardar()
            elif op == "7":
                estado = DAILY_BUDGET.snapshot()
                titulo("ORÇAMENTO DE CAPÍTULOS")
                print(f"Data local: {estado['date']}")
                print(f"Limite diário: {estado['used']}/{estado['limit']} | Restantes: {estado['remaining']}")
                print(f"Janela móvel de {estado['window_hours']:g}h: {estado['window_used']}/{estado['window_limit']} | Restantes: {estado['window_remaining']}")
                print("Os dois limites são aplicados simultaneamente.")
                print("Capítulos iniciados contam, mesmo se interrompidos ou falharem.")
                print("A janela móvel atravessa a meia-noite; o limite diário reinicia na data local.")
                aguardar()
            elif op == "8": menu_fila(obras)
            elif op == "0":
                log_event("info", "program_terminated", "Gerenciador encerrado", operation="shutdown")
                print("Encerrado."); return
            else: print("Opção inválida."); pausa(0.5)
        except KeyboardInterrupt:
            print("\nOperação cancelada pelo usuário."); aguardar()

if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: print("\nPrograma encerrado. O progresso concluído foi preservado.")
