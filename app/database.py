"""Acesso ao SQLite: caminho do banco, criação das tabelas e conexão por requisição."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "workhub.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS unidades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    nome_lower TEXT NOT NULL UNIQUE,
    endereco TEXT NOT NULL,
    cidade TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS salas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unidade_id INTEGER NOT NULL REFERENCES unidades(id),
    nome TEXT NOT NULL,
    capacidade INTEGER NOT NULL,
    situacao TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    telefone TEXT NOT NULL DEFAULT '',
    documento TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS reservas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL DEFAULT '',
    cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    sala_id INTEGER NOT NULL REFERENCES salas(id),
    inicio TEXT NOT NULL,      -- como recebido do cliente
    fim TEXT NOT NULL,         -- como recebido do cliente
    ini_n TEXT NOT NULL,       -- normalizado (YYYY-MM-DDTHH:MM:SS) para comparar
    fim_n TEXT NOT NULL,
    participantes INTEGER NOT NULL,
    status TEXT NOT NULL,
    criado_em TEXT NOT NULL,
    cancelado_em TEXT
);
CREATE INDEX IF NOT EXISTS idx_reservas_sala ON reservas(sala_id, ini_n, fim_n);
CREATE INDEX IF NOT EXISTS idx_reservas_cliente ON reservas(cliente_id);
CREATE TABLE IF NOT EXISTS idempotency (
    chave TEXT PRIMARY KEY,
    reserva_id INTEGER NOT NULL REFERENCES reservas(id)
);
"""


def db_path() -> str:
    return os.environ.get("WORKHUB_DB", str(DEFAULT_DB))


def agora() -> datetime:
    """Horário local sem fuso (naive), usado em todo o sistema."""
    return datetime.now()


def agora_iso() -> str:
    return agora().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    # isolation_level=None: autocommit; as transações são abertas manualmente (BEGIN IMMEDIATE).
    conn = sqlite3.connect(db_path(), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
    finally:
        conn.close()


def get_db():
    """Dependência do FastAPI: abre a conexão, atualiza status vencidos e fecha ao final."""
    conn = connect()
    try:
        # AGENDADA cujo fim já passou vira REALIZADA (igual ao mock).
        conn.execute(
            "UPDATE reservas SET status = 'REALIZADA' WHERE status = 'AGENDADA' AND fim_n < ?",
            (agora_iso(),),
        )
        yield conn
    finally:
        conn.close()
