"""Banco SQLite: esquema, conexão por requisição e criação automática das tabelas.

Datas ficam como texto ISO sem fuso no formato fixo YYYY-MM-DDTHH:MM:SS, o que permite
comparar com < e > direto no SQL (CHECK, TRIGGER e índice dependem disso).
"""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "workhub.db"

MSG_CONFLITO = "Conflito de horário: já existe uma reserva ativa para esta sala no período solicitado."

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS unidade (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    nome     TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    endereco TEXT NOT NULL,
    cidade   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sala (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    unidade_id INTEGER NOT NULL REFERENCES unidade(id),
    nome       TEXT NOT NULL,
    capacidade INTEGER NOT NULL CHECK (capacidade > 0),
    situacao   TEXT NOT NULL DEFAULT 'DISPONIVEL' CHECK (situacao IN ('DISPONIVEL', 'INDISPONIVEL')),
    descricao  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS cliente (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    nome      TEXT NOT NULL,
    email     TEXT NOT NULL UNIQUE,  -- sempre gravado em minúsculas pela API
    telefone  TEXT NOT NULL DEFAULT '',
    documento TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS reserva (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo          TEXT NOT NULL DEFAULT '',
    cliente_id      INTEGER NOT NULL REFERENCES cliente(id),
    sala_id         INTEGER NOT NULL REFERENCES sala(id),
    inicio          TEXT NOT NULL,
    fim             TEXT NOT NULL,
    participantes   INTEGER NOT NULL CHECK (participantes > 0),
    status          TEXT NOT NULL DEFAULT 'AGENDADA' CHECK (status IN ('AGENDADA', 'REALIZADA', 'CANCELADA')),
    idempotency_key TEXT UNIQUE,  -- NULL é permitido várias vezes; chaves preenchidas são únicas
    criado_em       TEXT NOT NULL,
    cancelado_em    TEXT,
    CHECK (fim > inicio)
);

CREATE INDEX IF NOT EXISTS idx_reserva_sala_periodo ON reserva (sala_id, inicio, fim);
CREATE INDEX IF NOT EXISTS idx_reserva_cliente ON reserva (cliente_id);

-- Última linha de defesa contra reservas sobrepostas (a API também checa antes, para dar a mensagem certa).
-- Intervalos [inicio, fim): reservas que apenas encostam não se sobrepõem.
CREATE TRIGGER IF NOT EXISTS trg_reserva_sem_sobreposicao_insert
BEFORE INSERT ON reserva
WHEN NEW.status != 'CANCELADA'
BEGIN
    SELECT RAISE(ABORT, '{MSG_CONFLITO}')
    WHERE EXISTS (
        SELECT 1 FROM reserva r
        WHERE r.sala_id = NEW.sala_id
          AND r.status != 'CANCELADA'
          AND r.inicio < NEW.fim
          AND NEW.inicio < r.fim
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_reserva_sem_sobreposicao_update
BEFORE UPDATE OF sala_id, inicio, fim, status ON reserva
WHEN NEW.status != 'CANCELADA'
BEGIN
    SELECT RAISE(ABORT, '{MSG_CONFLITO}')
    WHERE EXISTS (
        SELECT 1 FROM reserva r
        WHERE r.id != NEW.id
          AND r.sala_id = NEW.sala_id
          AND r.status != 'CANCELADA'
          AND r.inicio < NEW.fim
          AND NEW.inicio < r.fim
    );
END;
"""


def db_path() -> str:
    return os.environ.get("WORKHUB_DB", str(DEFAULT_DB))


def agora() -> datetime:
    """Horário local sem fuso (naive), usado em todo o sistema."""
    return datetime.now()


def agora_iso() -> str:
    return agora().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    """Abre uma conexão nova (uma por requisição). Os PRAGMAs valem só para esta conexão,
    exceto o journal_mode=WAL, que fica gravado no arquivo do banco."""
    # isolation_level=None: autocommit; as transações são abertas manualmente (BEGIN IMMEDIATE).
    # check_same_thread=False: o FastAPI abre e fecha a dependência get_db em threads diferentes do pool;
    # a conexão continua sendo de uma única requisição, nunca usada por duas threads ao mesmo tempo.
    conn = sqlite3.connect(db_path(), timeout=5, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")  # espera até 5 s por um lock em vez de falhar na hora
    conn.execute("PRAGMA journal_mode = WAL")  # leitores não bloqueiam o escritor
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite não verifica chaves estrangeiras por padrão
    return conn


def init_db() -> None:
    """Cria as tabelas, índices e triggers se ainda não existirem (chamado ao subir a API)."""
    conn = connect()
    try:
        conn.executescript(SCHEMA)
    finally:
        conn.close()


def get_db():
    """Dependência do FastAPI: uma conexão por requisição, fechada ao final."""
    conn = connect()
    try:
        # AGENDADA cujo fim já passou vira REALIZADA (igual ao mock).
        conn.execute(
            "UPDATE reserva SET status = 'REALIZADA' WHERE status = 'AGENDADA' AND fim < ?",
            (agora_iso(),),
        )
        yield conn
    finally:
        conn.close()
