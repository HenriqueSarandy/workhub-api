"""Testes das regras que o próprio banco garante (inserindo direto no PostgreSQL, sem passar pela API)."""
import pytest
from psycopg import errors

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
        R + " VALUES (1, %s, %s, %s, %s, %s, %s, '2030-01-01T00:00:00') RETURNING id",
        (sala, ini, fim, part, status, chave),
    ).fetchone()["id"]


def test_tabelas_indice_e_exclusion_constraint_existem(conn):
    tabelas = {r["tablename"] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    assert {"unidade", "sala", "cliente", "reserva"} <= tabelas
    indices = {r["indexname"]: r["indexdef"] for r in conn.execute("SELECT indexname, indexdef FROM pg_indexes")}
    assert "(sala_id, inicio, fim)" in indices["idx_reserva_sala_periodo"]
    excl = conn.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint WHERE contype = 'x'").fetchone()["d"]
    assert "EXCLUDE USING gist" in excl and "sala_id WITH =" in excl and "CANCELADA" in excl
    colunas = {
        r["column_name"]: r["data_type"]
        for r in conn.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'reserva'")
    }
    assert colunas["inicio"] == colunas["fim"] == colunas["criado_em"] == "timestamp without time zone"


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO sala (unidade_id, nome, capacidade) VALUES (1, 'X', 0)",
        "INSERT INTO sala (unidade_id, nome, capacidade) VALUES (1, 'X', -3)",
        "INSERT INTO sala (unidade_id, nome, capacidade, situacao) VALUES (1, 'X', 2, 'ATIVA')",
    ],
)
def test_checks_de_sala(conn, sql):
    with pytest.raises(errors.CheckViolation):
        conn.execute(sql)


def test_checks_de_reserva(conn):
    with pytest.raises(errors.CheckViolation):
        reservar(conn, part=0)
    with pytest.raises(errors.CheckViolation):
        reservar(conn, ini="2030-01-01T12:00:00", fim="2030-01-01T12:00:00")  # fim == inicio
    with pytest.raises(errors.CheckViolation):
        reservar(conn, ini="2030-01-01T12:00:00", fim="2030-01-01T10:00:00")  # fim < inicio
    with pytest.raises(errors.CheckViolation):
        reservar(conn, status="PENDENTE")


def test_unique(conn):
    with pytest.raises(errors.UniqueViolation):
        conn.execute("INSERT INTO unidade (nome, endereco, cidade) VALUES ('CENTRO', 'x', 'y')")
    with pytest.raises(errors.UniqueViolation):
        conn.execute("INSERT INTO cliente (nome, email) VALUES ('Outra', 'ana@x.com')")
    reservar(conn, chave="k1")
    with pytest.raises(errors.UniqueViolation):
        reservar(conn, sala=2, chave="k1")
    # chaves ausentes (NULL) podem se repetir
    reservar(conn, sala=2, ini="2030-02-01T10:00:00", fim="2030-02-01T11:00:00")
    reservar(conn, sala=2, ini="2030-03-01T10:00:00", fim="2030-03-01T11:00:00")


def test_chaves_estrangeiras(conn):
    with pytest.raises(errors.ForeignKeyViolation):
        conn.execute("INSERT INTO sala (unidade_id, nome, capacidade) VALUES (99, 'X', 2)")
    with pytest.raises(errors.ForeignKeyViolation):
        conn.execute(R + " VALUES (99, 1, '2030-01-01T10:00:00', '2030-01-01T11:00:00', 1, 'AGENDADA', NULL, '2030-01-01')")
    with pytest.raises(errors.ForeignKeyViolation):
        reservar(conn, sala=99)


def test_exclusion_constraint_impede_sobreposicao(conn):
    reservar(conn, ini="2030-01-01T10:00:00", fim="2030-01-01T12:00:00")
    for ini, fim in [
        ("2030-01-01T11:00:00", "2030-01-01T13:00:00"),  # entra no meio
        ("2030-01-01T09:00:00", "2030-01-01T10:30:00"),  # invade o começo
        ("2030-01-01T10:30:00", "2030-01-01T11:00:00"),  # contida
        ("2030-01-01T09:00:00", "2030-01-01T13:00:00"),  # envolve
    ]:
        with pytest.raises(errors.ExclusionViolation):  # código 23P01
            reservar(conn, ini=ini, fim=fim)
    reservar(conn, ini="2030-01-01T12:00:00", fim="2030-01-01T13:00:00")  # encosta no fim: permitido
    reservar(conn, ini="2030-01-01T09:00:00", fim="2030-01-01T10:00:00")  # encosta no início: permitido
    reservar(conn, sala=2, ini="2030-01-01T10:00:00", fim="2030-01-01T12:00:00")  # outra sala: permitido


def test_exclusion_constraint_ignora_canceladas_e_protege_reativacao(conn):
    cancelada_id = reservar(conn, status="CANCELADA")
    ativa_id = reservar(conn)  # mesmo horário da cancelada: permitido
    with pytest.raises(errors.ExclusionViolation):
        reservar(conn)
    reservar(conn, status="CANCELADA")  # cancelada nunca conflita
    with pytest.raises(errors.ExclusionViolation):
        conn.execute("UPDATE reserva SET status = 'AGENDADA' WHERE id = %s", (cancelada_id,))
    conn.execute("UPDATE reserva SET status = 'CANCELADA' WHERE id = %s", (ativa_id,))
    conn.execute("UPDATE reserva SET status = 'AGENDADA' WHERE id = %s", (cancelada_id,))  # agora liberou


def test_seed_e_idempotente_e_reset(banco):
    def contagens():
        c = connect()
        try:
            return [c.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] for t in ("unidade", "sala", "cliente")]
        finally:
            c.close()

    seed.main()
    assert contagens() == [3, 6, 6]
    c = connect()
    assert c.execute("SELECT situacao FROM sala WHERE id = 6").fetchone()["situacao"] == "INDISPONIVEL"
    seed.main()  # segunda execução não duplica
    assert contagens() == [3, 6, 6]
    # a sequência avançou: um cadastro novo não colide com os ids do seed
    assert c.execute("INSERT INTO unidade (nome, endereco, cidade) VALUES ('Nova', 'x', 'y') RETURNING id").fetchone()["id"] == 4
    c.execute("INSERT INTO cliente (nome, email) VALUES ('Ana', 'ana@x.com')")
    c.execute(R + " VALUES (1, 1, '2030-01-01T10:00:00', '2030-01-01T11:00:00', 1, 'AGENDADA', NULL, '2030-01-01')")
    seed.main(reset=True)  # apaga tudo (inclusive reservas e cadastros extras) e recria
    assert contagens() == [3, 6, 6]
    assert c.execute("SELECT COUNT(*) AS n FROM reserva").fetchone()["n"] == 0
    c.close()
