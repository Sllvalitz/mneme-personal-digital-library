"""Atividades (o que o sistema fez) e notificações (o que merece atenção), em SQLite."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEVERITIES = ("info", "aviso", "erro", "critico")

SCHEMA = """
CREATE TABLE IF NOT EXISTS execucoes(
  id INTEGER PRIMARY KEY, tipo TEXT, titulo TEXT, inicio TEXT, fim TEXT,
  status TEXT, detalhes TEXT);
CREATE TABLE IF NOT EXISTS notificacoes(
  id INTEGER PRIMARY KEY, criada TEXT, atualizada TEXT, severidade TEXT, categoria TEXT,
  titulo TEXT, mensagem TEXT, chave TEXT, vezes INTEGER DEFAULT 1, lida TEXT,
  resolvida TEXT, exige_acao INTEGER DEFAULT 0, execucao INTEGER);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Events:
    def __init__(self, path):
        self.path = Path(path)

    def _run(self, work):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.executescript(SCHEMA)
            with db:  # transação
                return work(db)

    def start(self, kind, title):
        return self._run(lambda db: db.execute(
            "INSERT INTO execucoes(tipo,titulo,inicio,status) VALUES(?,?,?,'em_andamento')",
            (kind, title, _now())).lastrowid)

    def finish(self, run_id, status, details=""):
        self._run(lambda db: db.execute(
            "UPDATE execucoes SET fim=?,status=?,detalhes=? WHERE id=?",
            (_now(), status, str(details)[:2000], run_id)))

    def notify(self, severity, category, title, message="", key=None, action=False, run_id=None):
        """Eventos iguais ainda não resolvidos se agrupam em uma única notificação."""
        def work(db):
            row = key and db.execute(
                "SELECT id FROM notificacoes WHERE chave=? AND resolvida IS NULL", (key,)).fetchone()
            now = _now()
            if row:
                db.execute("UPDATE notificacoes SET atualizada=?,severidade=?,titulo=?,mensagem=?,"
                           "vezes=vezes+1,lida=NULL,exige_acao=?,execucao=? WHERE id=?",
                           (now, severity, title, message[:2000], int(action), run_id, row["id"]))
                return row["id"]
            return db.execute(
                "INSERT INTO notificacoes(criada,atualizada,severidade,categoria,titulo,mensagem,chave,exige_acao,execucao)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (now, now, severity, category, title, message[:2000], key, int(action), run_id)).lastrowid
        return self._run(work)

    def resolve(self, key):
        self._run(lambda db: db.execute(
            "UPDATE notificacoes SET resolvida=? WHERE chave=? AND resolvida IS NULL", (_now(), key)))

    def mark_read(self, ident=None):
        sql, args = "UPDATE notificacoes SET lida=? WHERE lida IS NULL", [_now()]
        if ident is not None:
            sql, args = sql + " AND id=?", args + [int(ident)]
        self._run(lambda db: db.execute(sql, args))

    def summary(self):
        row = self._run(lambda db: db.execute(
            "SELECT COALESCE(SUM(lida IS NULL),0) AS n,"
            " COALESCE(SUM(severidade='critico' AND resolvida IS NULL),0) AS c FROM notificacoes").fetchone())
        return {"nao_lidas": row["n"], "criticas": row["c"]}

    def _list(self, table, stamp, filters, days, limit=200):
        clauses, args = [], []
        for column, value in filters:
            if value:
                clauses.append(f"{column}=?")
                args.append(value)
        if days:
            clauses.append(f"{stamp}>=?")
            args.append((datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds"))
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        return self._run(lambda db: [dict(r) for r in db.execute(
            f"SELECT * FROM {table}{where} ORDER BY {stamp} DESC, id DESC LIMIT {int(limit)}", args)])

    def notifications(self, severity=None, category=None, days=0):
        return self._list("notificacoes", "atualizada",
                          (("severidade", severity), ("categoria", category)), days)

    def runs(self, kind=None, days=0):
        return self._list("execucoes", "inicio", (("tipo", kind),), days)

    def recover(self):
        """Chamado só na inicialização: o que estava em andamento foi interrompido."""
        rows = self._run(lambda db: db.execute(
            "SELECT id,titulo FROM execucoes WHERE status='em_andamento'").fetchall())
        for row in rows:
            self.finish(row["id"], "falhou", "O programa foi encerrado durante a operação.")
            self.notify("erro", "sistema", "Operação interrompida",
                        f"{row['titulo']}: o programa foi encerrado antes de terminar.",
                        key=f"interrompida:{row['id']}", action=True, run_id=row["id"])
        return len(rows)
