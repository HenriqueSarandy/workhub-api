"""Rotas de reservas: sucesso e erros, na ordem de validação do mock-api.js."""
import sqlite3
from datetime import datetime, timedelta

import pytest

from app.database import db_path, get_db
from app.main import app
from tests.test_api import cenario, post_reserva, slot  # noqa: F401  (cenario é fixture)

CONFLITO = "Conflito de horário: já existe uma reserva ativa para esta sala no período solicitado."


def criar(client, c, s=None, participantes=2, chave=None):
    r = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s or slot(c["dia"], 10), participantes, chave)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------- POST /reservas: sucesso ----------------
def test_criar_reserva(client, cenario):
    s = slot(cenario["dia"], 10)
    r = post_reserva(client, 1, 1, s, 3)
    assert r.status_code == 201
    j = r.json()
    assert j["id"] == 1
    assert j["codigo"] == "CH-" + str(100000 + 7919)[-6:]
    assert (j["cliente_id"], j["sala_id"], j["participantes"], j["status"]) == (1, 1, 3, "AGENDADA")
    assert (j["inicio"], j["fim"]) == (s["inicio"], s["fim"])
    assert j["cancelado_em"] is None
    assert abs(datetime.fromisoformat(j["criado_em"]) - datetime.now()) < timedelta(seconds=10)


def test_idempotency_key_repetida_devolve_200_sem_duplicar(client, cenario):
    primeira = criar(client, cenario, chave="abc")
    # Mesmo com corpo diferente (e inválido), a chave já usada vence a validação.
    r = client.post("/reservas", json={"sala_id": 999}, headers={"Idempotency-Key": "abc"})
    assert r.status_code == 200
    assert r.json() == primeira
    assert len(client.get("/reservas").json()) == 1


def test_idempotency_key_no_corpo(client, cenario):
    corpo = {"cliente_id": 1, "sala_id": 1, **slot(cenario["dia"], 10), "participantes": 1, "idempotency_key": "k1"}
    assert client.post("/reservas", json=corpo).status_code == 201
    assert client.post("/reservas", json=corpo).status_code == 200


# ---------------- POST /reservas: erros, na ordem ----------------
def test_campos_obrigatorios_422(client, cenario):
    r = client.post("/reservas", json={"cliente_id": 1, "participantes": "  "}, headers={"Idempotency-Key": "x"})
    assert r.status_code == 422
    assert r.json() == {"detail": "Campos obrigatórios ausentes: sala_id, inicio, fim, participantes."}


def test_cliente_inexistente_404(client, cenario):
    r = post_reserva(client, 99, 1, slot(cenario["dia"], 10))
    assert (r.status_code, r.json()) == (404, {"detail": "Cliente não encontrado."})


def test_sala_inexistente_404(client, cenario):
    r = post_reserva(client, 1, 99, slot(cenario["dia"], 10))
    assert (r.status_code, r.json()) == (404, {"detail": "Sala não encontrada."})


def test_sala_indisponivel_409(client, cenario):
    r = post_reserva(client, 1, cenario["off"]["id"], slot(cenario["dia"], 10))
    assert (r.status_code, r.json()) == (409, {"detail": "A sala está temporariamente indisponível."})


def test_sala_indisponivel_vem_antes_da_validacao_de_datas(client, cenario):
    s = {"inicio": "lixo", "fim": "lixo"}
    assert post_reserva(client, 1, cenario["off"]["id"], s).status_code == 409


def test_datas_invalidas_422(client, cenario):
    r = post_reserva(client, 1, 1, {"inicio": "amanhã", "fim": "depois"})
    assert (r.status_code, r.json()) == (422, {"detail": "Datas inválidas. Utilize o formato ISO 8601."})


def test_fim_nao_posterior_ao_inicio_422(client, cenario):
    s = slot(cenario["dia"], 10)
    for fim in (s["inicio"], slot(cenario["dia"], 9)["inicio"]):
        r = post_reserva(client, 1, 1, {"inicio": s["inicio"], "fim": fim})
        assert (r.status_code, r.json()) == (422, {"detail": "O horário final deve ser posterior ao horário inicial."})


def test_inicio_no_passado_422(client, cenario):
    r = post_reserva(client, 1, 1, slot(-1, 10))
    assert (r.status_code, r.json()) == (422, {"detail": "Não é possível reservar um horário no passado."})


@pytest.mark.parametrize("participantes", [0, -1, 1.5, "abc"])
def test_participantes_invalidos_422(client, cenario, participantes):
    r = post_reserva(client, 1, 1, slot(cenario["dia"], 10), participantes)
    assert (r.status_code, r.json()) == (422, {"detail": "Informe ao menos 1 participante."})


def test_participantes_acima_da_capacidade_422(client, cenario):
    r = post_reserva(client, 1, 1, slot(cenario["dia"], 10), 5)
    assert (r.status_code, r.json()) == (422, {"detail": "A sala comporta no máximo 4 pessoas."})
    assert post_reserva(client, 1, 1, slot(cenario["dia"], 10), 4).status_code == 201


def test_conflito_de_horario_409(client, cenario):
    criar(client, cenario, slot(cenario["dia"], 10, 2))  # 10:00-12:00
    for s in (slot(cenario["dia"], 11, 2), slot(cenario["dia"], 9, 2), slot(cenario["dia"], 10, 1)):
        r = post_reserva(client, 1, 1, s)
        assert (r.status_code, r.json()) == (409, {"detail": CONFLITO})


def test_horarios_que_encostam_nao_conflitam(client, cenario):
    criar(client, cenario, slot(cenario["dia"], 10, 2))
    assert post_reserva(client, 1, 1, slot(cenario["dia"], 12, 2)).status_code == 201
    assert post_reserva(client, 1, 1, slot(cenario["dia"], 8, 2)).status_code == 201


class ConexaoCega(sqlite3.Connection):
    """Finge que as checagens prévias da API não encontram nada, como numa corrida entre requisições."""

    def execute(self, sql, *args):
        if "WHERE idempotency_key" in sql:
            sql += " AND 0"
        elif "status != 'CANCELADA' AND inicio < ?" in sql:
            sql += " AND 0"
        return super().execute(sql, *args)


@pytest.fixture()
def corrida(client):
    def get_db_cego():
        conn = sqlite3.connect(db_path(), timeout=5, isolation_level=None, factory=ConexaoCega)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    app.dependency_overrides[get_db] = get_db_cego
    yield
    app.dependency_overrides.clear()


def test_trigger_do_banco_vira_409(client, cenario, corrida):
    criar(client, cenario, slot(cenario["dia"], 10, 2))
    r = post_reserva(client, 1, 1, slot(cenario["dia"], 11, 2))  # a API não vê o conflito; o trigger recusa
    assert (r.status_code, r.json()) == (409, {"detail": CONFLITO})
    assert len(client.get("/reservas").json()) == 1


def test_unique_da_idempotency_key_vira_409(client, cenario, corrida):
    criar(client, cenario, slot(cenario["dia"], 10), chave="dup")
    r = post_reserva(client, 1, 1, slot(cenario["dia"], 14), chave="dup")  # a API não vê a chave; o UNIQUE recusa
    assert (r.status_code, r.json()) == (409, {"detail": "Já existe uma reserva com esta chave de idempotência."})
    assert len(client.get("/reservas").json()) == 1


# ---------------- PATCH /reservas/{id}/cancelar ----------------
def test_cancelar_reserva(client, cenario):
    criar(client, cenario)
    r = client.patch("/reservas/1/cancelar")
    assert r.status_code == 200
    assert r.json()["status"] == "CANCELADA"
    assert abs(datetime.fromisoformat(r.json()["cancelado_em"]) - datetime.now()) < timedelta(seconds=10)


def test_cancelar_inexistente_404(client, cenario):
    r = client.patch("/reservas/99/cancelar")
    assert (r.status_code, r.json()) == (404, {"detail": "Reserva não encontrada."})


def test_cancelar_duas_vezes_409(client, cenario):
    criar(client, cenario)
    client.patch("/reservas/1/cancelar")
    r = client.patch("/reservas/1/cancelar")
    assert (r.status_code, r.json()) == (409, {"detail": "Esta reserva já está cancelada."})


def test_cancelar_realizada_409(client, cenario):
    criar(client, cenario)
    with sqlite3.connect(db_path()) as c:  # envelhece a reserva: fim no passado
        c.execute("UPDATE reserva SET inicio='2020-01-01T10:00:00', fim='2020-01-01T12:00:00' WHERE id=1")
    r = client.patch("/reservas/1/cancelar")
    assert (r.status_code, r.json()) == (409, {"detail": "Reservas realizadas não podem ser canceladas."})


def test_cancelada_libera_o_horario(client, cenario):
    s = slot(cenario["dia"], 10)
    criar(client, cenario, s)
    client.patch("/reservas/1/cancelar")
    assert post_reserva(client, 1, 1, s).status_code == 201


# ---------------- GET ----------------
def test_obter_reserva(client, cenario):
    nova = criar(client, cenario)
    r = client.get("/reservas/1")
    assert (r.status_code, r.json()) == (200, nova)


def test_obter_reserva_inexistente_404(client, cenario):
    r = client.get("/reservas/99")
    assert (r.status_code, r.json()) == (404, {"detail": "Reserva não encontrada."})


def test_id_nao_numerico_cai_em_rota_inexistente(client):
    r = client.get("/reservas/abc")
    assert (r.status_code, r.json()) == (404, {"detail": "Rota não encontrada: GET /reservas/abc"})


def test_listar_reservas_ordem_e_filtros(client, cenario):
    d = cenario["dia"]
    a = criar(client, cenario, slot(d, 8, 1))
    b = criar(client, cenario, slot(d, 14, 1))
    c = criar(client, cenario, slot(d + 1, 9, 1))
    client.patch(f"/reservas/{b['id']}/cancelar")

    ids = lambda r: [x["id"] for x in r.json()]  # noqa: E731
    assert ids(client.get("/reservas")) == [c["id"], b["id"], a["id"]]  # inicio decrescente
    assert ids(client.get("/reservas", params={"status": "CANCELADA"})) == [b["id"]]
    assert ids(client.get("/reservas", params={"status": "AGENDADA"})) == [c["id"], a["id"]]
    assert ids(client.get("/reservas", params={"status": ""})) == [c["id"], b["id"], a["id"]]  # vazio = ausente

    # Período: entra se fim_reserva > inicio e inicio_reserva < fim.
    s = slot(d, 0)
    assert ids(client.get("/reservas", params={"inicio": s["inicio"], "fim": slot(d + 1, 0)["inicio"]})) == [
        b["id"], a["id"],
    ]
    assert ids(client.get("/reservas", params={"inicio": slot(d, 9)["inicio"], "fim": slot(d, 14)["inicio"]})) == []
    assert ids(client.get("/reservas", params={"inicio": slot(d, 14)["inicio"], "fim": slot(d, 15)["inicio"]})) == [
        b["id"]
    ]


def test_reservas_do_cliente(client, cenario):
    outro = client.post("/clientes", json={"nome": "Bia", "email": "bia@exemplo.com"}).json()
    d = cenario["dia"]
    a = criar(client, cenario, slot(d, 8, 1))
    b = criar(client, cenario, slot(d + 1, 8, 1))
    r = post_reserva(client, outro["id"], 1, slot(d, 12, 1))
    assert r.status_code == 201

    r = client.get("/clientes/1/reservas")
    assert r.status_code == 200
    assert [x["id"] for x in r.json()] == [b["id"], a["id"]]  # inicio decrescente, só do cliente 1
    assert client.get("/clientes/99/reservas").json() == {"detail": "Cliente não encontrado."}
    assert client.get("/clientes/99/reservas").status_code == 404


# ---------------- AGENDADA vencida vira REALIZADA ----------------
def test_agendada_vencida_vira_realizada_antes_de_cada_consulta(client, cenario):
    criar(client, cenario, slot(cenario["dia"], 10))
    criar(client, cenario, slot(cenario["dia"] + 1, 10))
    with sqlite3.connect(db_path()) as c:
        c.execute("UPDATE reserva SET inicio='2020-01-01T10:00:00', fim='2020-01-01T12:00:00' WHERE id=1")
        assert c.execute("SELECT status FROM reserva WHERE id=1").fetchone()[0] == "AGENDADA"

    assert client.get("/reservas/1").json()["status"] == "REALIZADA"
    assert client.get("/reservas/2").json()["status"] == "AGENDADA"
    assert client.get("/reservas", params={"status": "REALIZADA"}).json()[0]["id"] == 1
    assert [x["status"] for x in client.get("/clientes/1/reservas").json()] == ["AGENDADA", "REALIZADA"]
