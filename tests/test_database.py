"""Testes das regras que o próprio banco garante (inserindo direto no SQLite, sem passar pela API)."""
import sqlite3

import pytest

import seed
from app.database import connect

R = "INSERT INTO reserva (cliente_id, sala_id, inicio, fim, participantes, status, idempotency_key, criado_em)"


@pytest.fixture()
def conn(banco):
    c = connect()
    c.execute("INSERT INTO unidade (nome, endereco, cidade) VALUES ('Centro', 'Rua A', 'SP')")
    c.execute("INSERT INTO sala (unidade_id, nome, capacidade) VALUES (1, 'S1', 4)")
    c.execute("INSERT INTO sala (unidade_id, nome, capacidade) VALUES (1, 'S2', 4)")
    c.execute("INSERT INTO cliente (nome, email) VALUES ('Ana', 'ana@x.com')")
    yield c
    c.close()


def reservar(conn, sala=1, ini="2030-01-01T10:00:00", fim="2030-01-01T12:00:00", part=1, status="AGENDADA", chave=None):
    return conn.execute(
        R + " VALUES (1, ?, ?, ?, ?, ?, ?, '2030-01-01T00:00:00')", (sala, ini, fim, part, status, chave)
    )


def test_tabelas_indice_e_trigger_existem(conn):
    nomes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
    assert {"unidade", "sala", "cliente", "reserva", "idx_reserva_sala_periodo"} <= nomes
    assert any(n.startswith("trg_reserva_sem_sobreposicao") for n in nomes)
    colunas = [r["name"] for r in conn.execute("PRAGMA index_info(idx_reserva_sala_periodo)")]
    assert colunas == ["sala_id", "inicio", "fim"]


def test_pragmas_da_conexao(conn):
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO sala (unidade_id, nome, capacidade) VALUES (1, 'X', 0)",
        "INSERT INTO sala (unidade_id, nome, capacidade) VALUES (1, 'X', -3)",
        "INSERT INTO sala (unidade_id, nome, capacidade, situacao) VALUES (1, 'X', 2, 'ATIVA')",
    ],
)
def test_checks_de_sala(conn, sql):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


def test_checks_de_reserva(conn):
    with pytest.raises(sqlite3.IntegrityError):
        reservar(conn, part=0)
    with pytest.raises(sqlite3.IntegrityError):
        reservar(conn, ini="2030-01-01T12:00:00", fim="2030-01-01T12:00:00")  # fim == inicio
    with pytest.raises(sqlite3.IntegrityError):
        reservar(conn, ini="2030-01-01T12:00:00", fim="2030-01-01T10:00:00")  # fim < inicio
    with pytest.raises(sqlite3.IntegrityError):
        reservar(conn, status="PENDENTE")


def test_unique(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO unidade (nome, endereco, cidade) VALUES ('CENTRO', 'x', 'y')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO cliente (nome, email) VALUES ('Outra', 'ana@x.com')")
    reservar(conn, chave="k1")
    with pytest.raises(sqlite3.IntegrityError):
        reservar(conn, sala=2, chave="k1")
    # chaves ausentes (NULL) podem se repetir
    reservar(conn, sala=2, ini="2030-02-01T10:00:00", fim="2030-02-01T11:00:00")
    reservar(conn, sala=2, ini="2030-03-01T10:00:00", fim="2030-03-01T11:00:00")


def test_chaves_estrangeiras(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO sala (unidade_id, nome, capacidade) VALUES (99, 'X', 2)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(R + " VALUES (99, 1, '2030-01-01T10:00:00', '2030-01-01T11:00:00', 1, 'AGENDADA', NULL, 'x')")
    with pytest.raises(sqlite3.IntegrityError):
        reservar(conn, sala=99)


def test_trigger_impede_sobreposicao(conn):
    reservar(conn, ini="2030-01-01T10:00:00", fim="2030-01-01T12:00:00")
    for ini, fim in [
        ("2030-01-01T11:00:00", "2030-01-01T13:00:00"),  # entra no meio
        ("2030-01-01T09:00:00", "2030-01-01T10:30:00"),  # invade o começo
        ("2030-01-01T10:30:00", "2030-01-01T11:00:00"),  # contida
        ("2030-01-01T09:00:00", "2030-01-01T13:00:00"),  # envolve
    ]:
        with pytest.raises(sqlite3.IntegrityError, match="Conflito de horário"):
            reservar(conn, ini=ini, fim=fim)
    reservar(conn, ini="2030-01-01T12:00:00", fim="2030-01-01T13:00:00")  # encosta no fim: permitido
    reservar(conn, ini="2030-01-01T09:00:00", fim="2030-01-01T10:00:00")  # encosta no início: permitido
    reservar(conn, sala=2, ini="2030-01-01T10:00:00", fim="2030-01-01T12:00:00")  # outra sala: permitido


def test_trigger_ignora_canceladas_e_protege_reativacao(conn):
    reservar(conn, status="CANCELADA")
    ativa = reservar(conn)  # mesmo horário da cancelada: permitido
    with pytest.raises(sqlite3.IntegrityError):
        reservar(conn)
    reservar(conn, status="CANCELADA")  # cancelada nunca conflita
    cancelada_id = conn.execute("SELECT id FROM reserva WHERE status = 'CANCELADA' LIMIT 1").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError, match="Conflito de horário"):
        conn.execute("UPDATE reserva SET status = 'AGENDADA' WHERE id = ?", (cancelada_id,))
    conn.execute("UPDATE reserva SET status = 'CANCELADA' WHERE id = ?", (ativa.lastrowid,))
    conn.execute("UPDATE reserva SET status = 'AGENDADA' WHERE id = ?", (cancelada_id,))  # agora liberou


def test_seed_e_idempotente(banco):
    seed.main()
    c = connect()
    assert [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("unidade", "sala", "cliente")] == [3, 6, 6]
    assert c.execute("SELECT situacao FROM sala WHERE id = 6").fetchone()[0] == "INDISPONIVEL"
    seed.main()  # segunda execução não duplica
    assert c.execute("SELECT COUNT(*) FROM sala").fetchone()[0] == 6
    c.close()
