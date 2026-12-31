#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Núcleo compartilhado do Μνήμη: catálogo, download, limites e integridade.

A camada `mneme.sources.registry` despacha operações para os adaptadores das fontes;
este módulo traz a infraestrutura que todos eles usam.
Usa Edge visível via Playwright e não contorna controles de acesso.
"""
from __future__ import annotations
from mneme.core import browser as browser_factory
import os
import hashlib, json, re, sys, time, logging, threading
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from mneme.core import storage
from mneme.core.download_control import (CancelSignal, checkpoint, notify_retry, page_order, pause_up_to,
                                        random_wait, set_retry_listener)
from mneme.core import layout
layout.prepare_layout()

import requests
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
except ImportError:
    sync_playwright = None
    PlaywrightTimeoutError = type("PlaywrightTimeoutError", (Exception,), {})

RETRYABLE_NETWORK_ERRORS = (requests.exceptions.ConnectionError, requests.exceptions.Timeout, PlaywrightTimeoutError)

BASE = Path(__file__).resolve().parents[2]
# Código/assets ficam na raiz; dados persistentes e obras ficam separados.
ROOT = layout.DATA_DIR
WORKS_ROOT = layout.WORKS_DIR
CATALOG_PATH = ROOT / "catalogo.json"
QUEUE_PATH = ROOT / "fila_tarefas.json"
CONFIG_PATH = layout.CONFIG_DIR / "config.json"
UA = os.environ.get("MNEME_USER_AGENT") or (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36 Edg/158.0.0.0" if sys.platform == "win32" else
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"}
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif"}
CANCEL_DOWNLOAD = CancelSignal()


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


def configure_logging(config, root=ROOT):
    """Configura log rotativo JSONL; falha visivelmente se não puder persistir logs."""
    section = config["logging"]
    logger = logging.getLogger("mneme")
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
            log_dir / "mneme.log", maxBytes=section["max_bytes"],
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
    getattr(logging.getLogger("mneme"), level)(message, extra={"event": event, **extra})


class RequestController:
    """Serializa e espaça todas as requisições externas do programa.

    O intervalo é um limitador local de carga, não uma garantia contra bloqueios.
    Não faz retries, troca de IP, simulação de usuário ou contorno de desafios.
    """
    BLOCK_STATUSES = {403, 429, 503}

    RETRYABLE_HTTP_STATUSES = {500, 502, 504}

    def __init__(self, min_interval_seconds=10.0, clock=None, sleeper=None, state_path=None, randomize=False,
                 retry_base_seconds=5.0, retry_max_attempts=3, retry_max_delay_seconds=60.0):
        if min_interval_seconds < 0:
            raise ValueError("O intervalo mínimo não pode ser negativo.")
        self.min_interval_seconds = float(min_interval_seconds)
        self.randomize = bool(randomize)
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
            target = random_wait(self.min_interval_seconds, 0.5) if self.randomize else self.min_interval_seconds
            remaining = target - (now - self._last_request_at)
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
                notify_retry(attempt + 1, attempts_limit, delay)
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
            notify_retry(attempt + 1, attempts_limit, delay)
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


def _validate_config(config):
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


def load_config(path=CONFIG_PATH):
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
        return _validate_config(config)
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


CONFIG = load_config()
LOGGER = configure_logging(CONFIG, ROOT)
log_event("info", "program_initialized", "Mneme iniciado", operation="startup")
DAILY_BUDGET = DailyChapterBudget(
    ROOT / "quota_state.json", CONFIG["limits"]["daily_chapter_limit"],
    CONFIG["limits"]["rolling_window_chapter_limit"], CONFIG["limits"]["rolling_window_hours"],
)
REQUEST_CONTROLLER = RequestController(
    randomize=True,
    min_interval_seconds=CONFIG["requests"]["min_interval_seconds"],
    state_path=ROOT / "session_state.json",
    retry_base_seconds=CONFIG["retry"]["base_delay_seconds"],
    retry_max_attempts=CONFIG["retry"]["max_attempts"],
    retry_max_delay_seconds=CONFIG["retry"]["max_delay_seconds"],
)


def pause(seconds):
    """Pausa fixa entre operações locais de download; não simula comportamento humano."""
    seconds = float(seconds)
    if seconds > 0:
        time.sleep(seconds)

def _short(exc):
    """Primeira linha do erro, curta o bastante para caber no log."""
    text = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
    return text if len(text) <= 140 else text[:137] + "..."


def _spoken_duration(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min {secs} s" if minutes else f"{secs} s"


class DownloadProgress:
    """Log do download: uma barra que se atualiza no lugar e linhas só para o que importa."""
    BAR = 20

    def __init__(self, output=None, clock=None):
        self.output = output or sys.stdout
        self.clock = clock or time.monotonic
        self.started_at = self.clock()
        self.chapter_started_at = None
        self.chapter_number = "-"
        self.pages_total = self.pages_done = self.pages_downloaded = 0
        self.session_pages_downloaded = 0
        self.live = ""

    def _clear(self):
        if self.live:
            self.output.write("\r" + " " * len(self.live) + "\r")
            self.live = ""

    def _render(self):
        total = max(1, self.pages_total)
        filled = self.BAR * self.pages_done // total
        line = f"   {'━' * filled}{'─' * (self.BAR - filled)}  {self.pages_done}/{self.pages_total}"
        remaining = self.pages_total - self.pages_done
        if self.pages_downloaded and remaining > 0:
            eta = (self.clock() - self.chapter_started_at) / self.pages_downloaded * remaining
            line += f" · faltam ~{max(1, round(eta / 60))} min" if eta >= 60 else " · falta menos de 1 min"
        self.output.write("\r" + line.ljust(len(self.live)))
        self.output.flush()
        self.live = line

    def log(self, message):
        """Escreve uma linha própria sem embaralhar a barra."""
        self._clear()
        self.output.write(message + "\n")
        if self.chapter_started_at is not None:
            self._render()
        self.output.flush()

    def start_chapter(self, index, total, number, pages_total, budget):
        self.chapter_started_at = None
        self.chapter_number = str(number)
        self.pages_total, self.pages_done, self.pages_downloaded = pages_total, 0, 0
        self.log(f"── Capítulo {number} ({index} de {total}) · {pages_total} páginas ──")
        self.log(f"   Cota: {budget['used']}/{budget['limit']} capítulos hoje · "
                 f"{budget['window_used']}/{budget['window_limit']} na janela de {budget.get('window_hours', 6):g} h")
        self.chapter_started_at = self.clock()
        self._render()

    def page_completed(self, downloaded=True):
        self.pages_done = min(self.pages_total, self.pages_done + 1)
        if downloaded:
            self.pages_downloaded += 1
            self.session_pages_downloaded += 1
        self._render()

    def chapter_finished(self, missing=()):
        elapsed = _spoken_duration(self.clock() - self.chapter_started_at)
        self.close_chapter()
        total = self.pages_total
        if not missing:
            self.log(f"✓ Capítulo {self.chapter_number} completo · {total}/{total} páginas · {elapsed}")
            return
        shown = ", ".join(map(str, missing[:15])) + ("..." if len(missing) > 15 else "")
        self.log(f"⚠ Capítulo {self.chapter_number} incompleto · {total - len(missing)}/{total} páginas · "
                 f"{'falta a' if len(missing) == 1 else 'faltam as'} {shown}")

    def close_chapter(self):
        """Remove a barra quando o capítulo acaba, falha ou é cancelado."""
        self._clear()
        self.chapter_started_at = None


def number_key(n):
    f = float(n)
    return int(f) if f.is_integer() else f

def chapter_folder_name(n):
    n = number_key(n)
    if isinstance(n, int): return f"{n:03d}"
    integer, frac = str(n).split(".")
    return f"{int(integer):03d}_{frac}"

def work_root(work):
    return WORKS_ROOT / str(work["pasta"])

LOCAL_IMPORTERS = []


def register_local_importer(importer):
    """Registra uma função `importer(works_root) -> list[dict]` que reconhece obras já existentes em disco."""
    if importer not in LOCAL_IMPORTERS:
        LOCAL_IMPORTERS.append(importer)


def discover_local_works():
    """Pergunta a cada adaptador registrado quais pastas de obras ele reconhece."""
    found_works = []
    for importer in LOCAL_IMPORTERS:
        found_works.extend(importer(WORKS_ROOT))
    return found_works


def load_catalog():
    ROOT.mkdir(parents=True, exist_ok=True)
    data = storage.read_json(CATALOG_PATH, [], list)
    for work in data:
        work["diretorio"] = str((WORKS_ROOT / work["pasta"]).resolve())

    # Importa pastas que já contêm mapas válidos, sem tocar nas imagens ou nos mapas.
    slugs = {str(o.get("slug", "")).casefold() for o in data}
    ids = {str(o.get("id", "")).casefold() for o in data}
    folders = {str(o.get("pasta", "")).casefold() for o in data}
    new_items = [o for o in discover_local_works()
             if o["slug"].casefold() not in slugs and o["id"].casefold() not in ids
             and o["pasta"].casefold() not in folders
             and _may_import(o)]
    if new_items:
        data.extend(new_items)
        save_catalog(data)
        print(f"\nImportação local: {len(new_items)} obra(s) reconhecida(s) e cadastrada(s).")
        for work in new_items:
            print(f"  - {work['nome']} ({work['pasta']})")

    return data

def save_catalog(works):
    ROOT.mkdir(parents=True, exist_ok=True)
    storage.write_json(CATALOG_PATH, works)

REMOVED_MARKER = ".removido_do_catalogo"


def mark_removed(work):
    """Impede que a importação local recadastre uma obra removida do catálogo."""
    folder_path = work_root(work)
    if folder_path.is_dir():
        (folder_path / REMOVED_MARKER).touch()


def _may_import(work):
    folder_path = WORKS_ROOT / work["pasta"]
    if (folder_path / REMOVED_MARKER).exists():
        return False
    origin = storage.read_json(folder_path / "origem.json", {}, dict).get("fonte")
    return not origin or origin == work.get("fonte")

def safe_folder_name(name_value, slug):
    base = re.sub(r"[^\w.-]+", "_", name_value, flags=re.UNICODE).strip("._")[:55]
    return (base or slug) + "_" + slug[:24]

def save_map(info):
    destination = work_root(info)
    destination.mkdir(parents=True, exist_ok=True)
    previous = storage.read_json(destination / "capitulos.json", [], list)
    current = list(info["capitulos"])
    known = {number_key(c["numero"]) for c in current}
    # O que a fonte retirou continua no mapa: o conteúdo local nunca some da biblioteca.
    for chapter in previous:
        key = number_key(chapter["numero"])
        if key not in known:
            known.add(key)
            current.append({**chapter, "removido_na_fonte": True})
    storage.write_json(destination / "capitulos.json", current)
    ids = {str(number_key(c["numero"])): c["id"] for c in current}
    storage.write_json(destination / "ids.json", ids)
    if info.get("fonte"):
        storage.write_json(destination / "origem.json", {"fonte": info["fonte"]})
    (destination / REMOVED_MARKER).unlink(missing_ok=True)

def load_chapters(work):
    file_path = work_root(work) / "capitulos.json"
    if not file_path.exists(): raise RuntimeError("Mapa de capítulos não encontrado. Use Atualizar mapa.")
    caps = storage.read_json(file_path, [], list)
    return sorted(caps, key=lambda c: float(c["numero"]))

def page_files(folder_path, index_number):
    return [p for p in folder_path.glob(f"{index_number:04d}.*") if p.is_file() and p.suffix.lower() in EXTS and p.stat().st_size > 0]


def load_manifest_index(folder_path):
    """Lê manifesto tolerando linhas inválidas; mantém o último registro por página."""
    index_number = {}
    target_path = folder_path / "manifesto.jsonl"
    if not target_path.exists():
        return index_number
    try:
        with target_path.open("r", encoding="utf-8") as file:
            for row in file:
                try:
                    log_record = json.loads(row)
                    page_entry = log_record.get("pagina")
                    if isinstance(page_entry, int) and page_entry > 0:
                        index_number[page_entry] = log_record
                except (json.JSONDecodeError, AttributeError):
                    continue
    except OSError:
        return index_number
    return index_number


def validate_page_file(folder_path, index_number, manifest=None):
    """Valida assinatura real da imagem e, quando disponível, o SHA-256 do manifesto."""
    candidate_list = page_files(folder_path, index_number)
    if len(candidate_list) != 1:
        return False, None, "ausente" if not candidate_list else "arquivos duplicados para a página"
    file = candidate_list[0]
    try:
        raw_content = file.read_bytes()
    except OSError as exc:
        return False, file, f"erro de leitura: {exc}"
    extension = detect_ext(raw_content)
    if not extension or extension != file.suffix.lower():
        return False, file, "assinatura da imagem inválida ou extensão incompatível"
    if len(raw_content) < 500:
        return False, file, "arquivo menor que o mínimo operacional de 500 bytes"
    log_record = (manifest or {}).get(index_number)
    if log_record:
        recorded_name = log_record.get("arquivo")
        recorded_hash = log_record.get("sha256")
        if recorded_name and Path(str(recorded_name)).name != file.name:
            return False, file, "arquivo não corresponde ao manifesto"
        if recorded_hash and hashlib.sha256(raw_content).hexdigest().lower() != str(recorded_hash).lower():
            return False, file, "SHA-256 divergente do manifesto"
    return True, file, "válido"


def is_chapter_complete(folder_path, total_pages):
    if not isinstance(total_pages, int) or total_pages < 1:
        return False
    manifest = load_manifest_index(folder_path)
    if any(folder_path.glob("*.part")):
        return False
    return all(validate_page_file(folder_path, i, manifest)[0] for i in range(1, total_pages + 1))


def _move_to_quarantine(file, folder_path):
    """Preserva arquivos suspeitos sem apagá-los nem sobrescrever versões anteriores."""
    destination_dir = folder_path / "quarentena"
    destination_dir.mkdir(parents=True, exist_ok=True)
    base = f"{file.name}.{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.suspeito"
    destination = destination_dir / base
    count = 1
    while destination.exists():
        destination = destination_dir / f"{base}.{count}"
        count += 1
    file.replace(destination)
    return destination


def reconcile_chapter(folder_path, total_pages, apply=False):
    """Audita um capítulo e, opcionalmente, corrige apenas marcadores/arquivos locais.

    Nunca apaga conteúdo: arquivos inválidos, duplicados e .part são movidos para
    quarentena. O manifesto original é preservado integralmente.
    """
    folder_path = Path(folder_path)
    manifest = load_manifest_index(folder_path)
    valid_items = []
    problem_list = []
    to_quarantine = []
    for chapter_num in range(1, total_pages + 1):
        ok, file, reason_text = validate_page_file(folder_path, chapter_num, manifest)
        if ok:
            valid_items.append(chapter_num)
        else:
            problem_list.append((chapter_num, reason_text))
            if file is not None:
                to_quarantine.append(file)
            # Duplicatas: todos os arquivos dessa página precisam sair do caminho ativo.
            if reason_text == "arquivos duplicados para a página":
                to_quarantine.extend(page_files(folder_path, chapter_num))
    temp_files = [x for x in folder_path.glob("*.part") if x.is_file()]
    if temp_files:
        problem_list.extend((0, f"temporário interrompido: {x.name}") for x in temp_files)
        to_quarantine.extend(temp_files)
    is_complete = len(valid_items) == total_pages and not temp_files
    marker_value = folder_path / ".ok"
    previous_marker = marker_value.exists()
    actions = []
    if apply:
        for file in dict.fromkeys(to_quarantine):
            if file.exists():
                destination = _move_to_quarantine(file, folder_path)
                actions.append(f"movido para quarentena: {destination.name}")
        # Recalcula após a quarentena, sem confiar no estado anterior.
        is_complete = is_chapter_complete(folder_path, total_pages)
        if is_complete and not marker_value.exists():
            marker_value.touch()
            actions.append("marcador .ok criado")
        elif not is_complete and marker_value.exists():
            marker_value.unlink()
            actions.append("marcador .ok removido por inconsistência")
    return {
        "total": total_pages, "validos": len(valid_items), "faltantes_ou_invalidos": problem_list,
        "completo": is_complete, "marcador_ok": previous_marker,
        "marcador_consistente": previous_marker == is_complete, "acoes": actions,
    }


def reconcile_work(work, apply=False):
    """Audita todos os capítulos com contagem conhecida; padrão é somente leitura."""
    root_dir = work_root(work)
    outcomes = []
    for chapter_entry in load_chapters(work):
        chapter_num = number_key(chapter_entry["numero"])
        folder_path = root_dir / chapter_folder_name(chapter_num)
        cache = root_dir / "api_cache" / f"{chapter_entry['id']}.json"
        expected = chapter_entry.get("pageCount")
        if not expected and cache.exists():
            try:
                expected = len(json.loads(cache.read_text(encoding="utf-8-sig")).get("pages", []))
            except (OSError, json.JSONDecodeError, AttributeError, TypeError):
                expected = None
        if not expected:
            outcomes.append((chapter_num, None, "sem contagem de páginas"))
            continue
        outcome = reconcile_chapter(folder_path, int(expected), apply=apply)
        outcomes.append((chapter_num, outcome, None))
    return outcomes

def verify_work(work, detailed=True):
    caps = load_chapters(work)
    root_dir = work_root(work)
    complete_list = incomplete = without_data = ok_pages = missing_pages = 0
    report_text = []
    for c in caps:
        n = number_key(c["numero"]); folder_path = root_dir / chapter_folder_name(n)
        api_cache = root_dir / "api_cache" / f"{c['id']}.json"
        expected = c.get("pageCount")
        if not expected and api_cache.exists():
            try: expected = len(json.loads(api_cache.read_text(encoding="utf-8-sig")).get("pages", []))
            except Exception: expected = None
        if not expected:
            without_data += 1
            report_text.append((n, "SEM CONTAGEM", 0, None))
            continue
        manifest = load_manifest_index(folder_path)
        missing_count = [i for i in range(1, int(expected)+1) if not validate_page_file(folder_path, i, manifest)[0]]
        done_count = int(expected) - len(missing_count); ok_pages += done_count; missing_pages += len(missing_count)
        if not missing_count:
            complete_list += 1; status = "COMPLETO"
        else:
            incomplete += 1; status = "INCOMPLETO"
        report_text.append((n, status, done_count, int(expected), missing_count))
    print(f"Obra: {work['nome']}")
    print(f"Capítulos no mapa: {len(caps)} | Completos: {complete_list} | Incompletos: {incomplete} | Sem contagem: {without_data}")
    print(f"Páginas: {ok_pages} baixadas | {missing_pages} faltantes")
    if detailed:
        print("\nDetalhamento:")
        for item in report_text:
            n, status, done_count, total, *rest = item
            if status != "COMPLETO":
                if total is None: print(f"  Cap. {n}: sem contagem local de páginas")
                else: print(f"  Cap. {n}: {done_count}/{total} páginas; faltam {', '.join(map(str, rest[0][:15]))}{'...' if len(rest[0])>15 else ''}")
    return complete_list, incomplete, without_data

def detect_ext(data):
    if data[:3] == b"\xff\xd8\xff": return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n": return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP": return ".webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"): return ".avif"
    if data[:6] in (b"GIF87a", b"GIF89a"): return ".gif"
    return None

def append_record(folder_path, reg):
    with (folder_path / "manifesto.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")

def _write_page_total(folder_path, total):
    (folder_path / "paginas.json").write_text(json.dumps({"total": total}), encoding="utf-8")


def chapter_pages(folder_path, expected=None):
    """Total de páginas do capítulo e quais números não estão no disco."""
    present = {int(f.stem) for f in folder_path.glob("[0-9][0-9][0-9][0-9].*")
               if f.suffix.lower() in EXTS and f.stat().st_size > 0}
    try:
        expected = int(json.loads((folder_path / "paginas.json").read_text(encoding="utf-8"))["total"])
    except (OSError, ValueError, KeyError, TypeError):
        expected = expected if isinstance(expected, int) else None
    total = max([expected or 0, *present])
    return total, [i for i in range(1, total + 1) if i not in present]


def filter_chapter_range(chapter_list, interval=None):
    """Filtra capítulos por intervalo inclusivo; None representa a obra inteira."""
    sorted_items = sorted(chapter_list, key=lambda c: float(c["numero"]))
    if interval is None:
        return sorted_items
    start_value, end = map(float, interval)
    if start_value > end:
        raise ValueError("Capítulo inicial deve ser menor ou igual ao final.")
    return [c for c in sorted_items if start_value <= float(c["numero"]) <= end]


def _window_limit_message(quota):
    """Diz a partir de que horas a janela móvel libera um novo capítulo."""
    message = f"⏸ Limite da janela de {quota.window_hours:g} h atingido ({quota.rolling_limit} capítulos)."
    try:
        now = quota._current()
        oldest = min(datetime.fromisoformat(e["at"]) for e in quota._current_data(now)["events"])
        free = (oldest + timedelta(hours=quota.window_hours, minutes=1)).astimezone()
        day = "" if free.date() == now.date() else " de amanhã"
        return f"{message} Retome a fila depois das {free:%H:%M}{day}."
    except Exception:
        return message + " Retome a fila mais tarde."


def download_work(work, interval=None, engine="playwright", fallback_playwright=True, pages_provider=None,
                  controller=None, quota=None, options=None):
    """Baixa os capítulos de uma obra em imagens.

    `pages_provider(capitulo, raiz_da_obra, page)` devolve as URLs das páginas do capítulo; quem sabe
    consultar o site é o adaptador. `page` é a aba do navegador quando o mecanismo é o Playwright.
    """
    if pages_provider is None:
        raise ValueError("download_work precisa de pages_provider (função do adaptador que lista as páginas do capítulo).")
    controller = controller or REQUEST_CONTROLLER
    quota = quota or DAILY_BUDGET
    options = options or CONFIG["download"]
    CANCEL_DOWNLOAD.clear()
    if (engine == "playwright" or fallback_playwright) and sync_playwright is None:
        print("✗ Playwright não instalado. Rode: python -m pip install playwright")
        if engine == "playwright": return {"status": "failed", "reason": "playwright_unavailable"}
        fallback_playwright = False
    caps = filter_chapter_range(load_chapters(work), interval); root_dir = work_root(work)
    if not caps:
            print("✗ Nenhum capítulo no intervalo informado.")
            return {"status": "failed", "reason": "empty_interval", "chapters": 0}
    first, last = number_key(caps[0]["numero"]), number_key(caps[-1]["numero"])
    print(f"▶ {work['nome']} · " + (f"capítulo {first}" if first == last else f"capítulos {first} a {last}"))
    log_event("info", "download_session_started", "Sessão de download iniciada",
              work_id=str(work.get("id", work.get("slug", "obra"))), work_name=work.get("nome"), operation="download")
    manager = pw = browser = page = None
    def ensure_browser():
        nonlocal manager, pw, browser, page
        if page is None:
            if sync_playwright is None: raise RuntimeError("Playwright não está instalado para o fallback.")
            manager = sync_playwright(); pw = manager.start()
            browser = browser_factory.launch(pw)
            page = browser.new_page()
        return page
    try:
        if engine == "playwright": ensure_browser()
        total = len(caps); processed = 0; error_list = 0; stop_reason = "completed"
        panel = DownloadProgress()
        set_retry_listener(lambda attempt, maximum, delay: panel.log(
            f"↻ Falha temporária, tentativa {attempt} de {maximum} em {delay:g} s"))
        skipped = 0; incomplete = []; failed = []
        def report_skipped():
            nonlocal skipped
            if skipped:
                panel.log(f"↷ {skipped} capítulo(s) já baixado(s), pulado(s)")
                skipped = 0
        for pos, c in enumerate(caps, 1):
            if checkpoint():
                stop_reason = "cancelled"
                break
            n = number_key(c["numero"]); folder_path = root_dir / chapter_folder_name(n); folder_path.mkdir(parents=True, exist_ok=True)
            expected_local = c.get("pageCount")
            local_cache = root_dir / "api_cache" / f"{c['id']}.json"
            if not expected_local and local_cache.exists():
                try: expected_local = len(json.loads(local_cache.read_text(encoding="utf-8-sig")).get("pages", []))
                except Exception: expected_local = None
            if (folder_path / ".ok").exists() and expected_local and is_chapter_complete(folder_path, int(expected_local)):
                skipped += 1
                continue
            report_skipped()
            if c.get("removido_na_fonte"):
                panel.log(f"↷ Capítulo {n} não existe mais na fonte; arquivos locais mantidos")
                continue
            if (folder_path / ".ok").exists():
                (folder_path / ".ok").unlink(missing_ok=True)
            try:
                budget = quota.reserve(work.get("id", work.get("slug", "obra")), c["id"])
            except DailyLimitReached as e:
                panel.log(f"⏸ Limite diário atingido ({quota.daily_limit} capítulos). Retome a fila amanhã.")
                stop_reason = "paused_limit"
                break
            except RollingWindowLimitReached as e:
                panel.log(_window_limit_message(quota))
                stop_reason = "paused_limit"
                break
            log_event("info", "chapter_started", "Processamento do capítulo iniciado",
                      work_id=str(work.get("id", work.get("slug", "obra"))), work_name=work.get("nome"),
                      chapter_id=str(c["id"]), chapter_number=str(n), daily_used=budget["used"],
                      daily_limit=budget["limit"], window_used=budget["window_used"], window_limit=budget["window_limit"])
            panel.log(f"── Capítulo {n} ({pos} de {total}) · consultando páginas…")
            listed = False
            try:
                try:
                    urls = pages_provider(c, root_dir, page if engine == "playwright" else None)
                except Exception as api_exc:
                    msg=str(api_exc).casefold()
                    denied=any(x in msg for x in ("http 403","http 429","http 503","persistentblockerror","siteblockederror"))
                    if engine != "native" or not fallback_playwright or denied: raise
                    urls = pages_provider(c, root_dir, ensure_browser())
                listed = True
                panel.start_chapter(pos, total, n, len(urls), budget)
                downloaded_count = 0
                local_manifest = load_manifest_index(folder_path)
                _write_page_total(folder_path, len(urls))
                failed_in_a_row = 0
                saved = sum(validate_page_file(folder_path, i, local_manifest)[0] for i in range(1, len(urls) + 1))
                if 0 < saved < len(urls):
                    panel.log(f"↷ {saved} página(s) já salva(s), faltam {len(urls) - saved}")
                # Ordem sorteada; o nome do arquivo (0001, 0002...) mantém a ordem de leitura.
                for i in page_order(len(urls)):
                    url = urls[i - 1]
                    if checkpoint():
                        stop_reason = "cancelled"
                        break
                    is_valid, existing_file, reason_text = validate_page_file(folder_path, i, local_manifest)
                    for temp_file in folder_path.glob(f"{i:04d}.part"):
                        if temp_file.is_file():
                            _move_to_quarantine(temp_file, folder_path)
                    if is_valid:
                        panel.page_completed(downloaded=False)
                        continue
                    if existing_file is not None:
                        panel.log(f"⚠ Página {i} salva está inválida, baixando de novo")
                        _move_to_quarantine(existing_file, folder_path)
                    try:
                        try:
                            if page is not None:
                                response = controller.execute_with_retry("imagem_capitulo", lambda: page.goto(url, wait_until="domcontentloaded", timeout=CONFIG["timeouts"]["browser_navigation_ms"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
                                if response is None or response.status != 200:
                                    status = response.status if response else "sem resposta"
                                    raise RuntimeError(f"HTTP {status}: imagem não disponível.")
                                ct = (response.headers.get("content-type") or "").lower(); body = response.body()
                            else:
                                response = controller.execute_with_retry("imagem_capitulo_http", lambda: requests.get(url, headers=HEADERS, timeout=CONFIG["timeouts"]["http_seconds"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
                                if response.status_code in (403,429,503):
                                    controller.activate_block("imagem_capitulo_http", response.status_code, "A fonte recusou o acesso à imagem.")
                                    raise RuntimeError(f"HTTP {response.status_code}: acesso recusado.")
                                response.raise_for_status(); ct=(response.headers.get("content-type") or "").lower(); body=response.content
                            if not ct.startswith("image/"): raise RuntimeError(f"Resposta não é imagem ({ct}).")
                            ext = detect_ext(body)
                            if not ext or len(body) < 500: raise RuntimeError("Conteúdo recebido não passou na validação de imagem.")
                        except Exception as image_exc:
                            msg=str(image_exc).casefold()
                            denied=any(x in msg for x in ("http 403","http 429","http 503","persistentblockerror","siteblockederror"))
                            if engine != "native" or not fallback_playwright or denied: raise
                            panel.log(f"↻ Página {i}: download direto falhou, tentando pelo Edge")
                            response=controller.execute_with_retry("imagem_capitulo_browser_fallback", lambda: ensure_browser().goto(url, wait_until="domcontentloaded", timeout=CONFIG["timeouts"]["browser_navigation_ms"]), retryable_exceptions=RETRYABLE_NETWORK_ERRORS)
                            if response is None or response.status != 200: raise RuntimeError(f"HTTP {response.status if response else 'sem resposta'} no fallback de imagem.")
                            ct=(response.headers.get("content-type") or "").lower(); body=response.body()
                            if not ct.startswith("image/"): raise RuntimeError(f"Fallback não retornou imagem ({ct}).")
                            ext = detect_ext(body)
                            if not ext or len(body) < 500: raise RuntimeError("Imagem do fallback não passou na validação.")
                        destination = folder_path / f"{i:04d}{ext}"
                        storage.write_bytes(destination, body)
                        append_record(folder_path, {"pagina":i,"url_origem":url,"arquivo":destination.name,"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),"coletado_em_utc":datetime.now(timezone.utc).isoformat(),"metodo_coleta":"Playwright/Microsoft Edge" if page is not None else "requests"})
                        downloaded_count += 1
                        panel.page_completed(downloaded=True)
                        failed_in_a_row = 0
                    except Exception as page_exc:
                        msg = str(page_exc).casefold()
                        if isinstance(page_exc, (SiteBlockedError, PersistentBlockError)) or any(
                                x in msg for x in ("http 403", "http 429", "http 503", "persistentblockerror", "siteblockederror")):
                            raise
                        failed_in_a_row += 1
                        panel.log(f"✗ Página {i} não baixada: {_short(page_exc)}")
                        if failed_in_a_row >= 5:
                            raise RuntimeError(f"5 páginas seguidas falharam. Última: {_short(page_exc)}")
                    pause_up_to(options["page_interval_seconds"])
                if stop_reason == "cancelled":
                    panel.close_chapter()
                    break
                updated_manifest = load_manifest_index(folder_path)
                missing_count = [i for i in range(1, len(urls)+1)
                          if not validate_page_file(folder_path, i, updated_manifest)[0]]
                if not missing_count:
                    (folder_path / ".ok").touch(); panel.chapter_finished()
                    log_event("info", "chapter_completed", "Capítulo concluído", work_id=str(work.get("id", work.get("slug", "obra"))),
                              work_name=work.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n),
                              pages_total=len(urls), pages_downloaded=downloaded_count)
                else:
                    panel.chapter_finished(missing_count); incomplete.append(n)
                    log_event("warning", "chapter_incomplete", "Capítulo ficou incompleto", work_id=str(work.get("id", work.get("slug", "obra"))),
                              work_name=work.get("nome"), chapter_id=str(c["id"]), chapter_number=str(n),
                              pages_total=len(urls), pages_downloaded=downloaded_count)
                processed += 1
                if pos < total:
                    pause_up_to(options["chapter_interval_seconds"])
            except Exception as e:
                panel.close_chapter()
                error_list += 1; failed.append(n)
                panel.log(f"✗ Capítulo {n} interrompido: {_short(e)}" if listed
                          else f"✗ Capítulo {n}: não foi possível obter a lista de páginas ({_short(e)})")
                log_event("error", "chapter_failed", "Falha no processamento do capítulo",
                          work_id=str(work.get("id", work.get("slug", "obra"))), work_name=work.get("nome"),
                          chapter_id=str(c.get("id", "")), chapter_number=str(n), error_type=type(e).__name__)
                with (root_dir / "falhas.txt").open("a", encoding="utf-8") as f: f.write(f"Capítulo {n}: {e}\n")
                if isinstance(e, (SiteBlockedError, PersistentBlockError)) or "HTTP 403" in str(e) or "HTTP 429" in str(e) or "HTTP 503" in str(e) or "Content-Type" in str(e):
                    panel.log("⛔ O site recusou o acesso. Download encerrado. Espere, confira o site no navegador "
                              "e só então libere o bloqueio.")
                    stop_reason = "blocked"
                    break
        report_skipped()
        panel.log(f"── Sessão encerrada em {_spoken_duration(time.monotonic() - panel.started_at)} ──")
        panel.log(f"   Capítulos: {processed - len(incomplete)} completo(s) · {len(incomplete)} incompleto(s) · "
                  f"{len(failed)} com erro")
        panel.log(f"   Páginas baixadas: {panel.session_pages_downloaded}")
        if incomplete or failed:
            panel.log("   Pendências: " + ", ".join(f"cap. {x}" for x in incomplete + failed))
        status_final = stop_reason if stop_reason != "completed" else ("failed" if error_list or incomplete else "completed")
        return {"status": status_final, "chapters": processed, "errors": error_list, "incomplete": len(incomplete), "pages_downloaded": panel.session_pages_downloaded}
    finally:
        set_retry_listener(None)
        try:
            if browser is not None: browser.close()
        finally:
            if pw is not None: pw.stop()
            elif manager is not None:
                try: manager.stop()
                except Exception: pass
