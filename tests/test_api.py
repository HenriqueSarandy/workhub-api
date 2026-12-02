"""Testes do contrato da API (espelham js/tests.js do front e as regras do mock-api.js)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app


def slot(dia: int, hora: int, duracao: int = 2) -> dict:
    s = (datetime.now() + timedelta(days=dia)).replace(hour=hora, minute=0, second=0, microsecond=0)
    e = s + timedelta(hours=duracao)
    return {"inicio": s.isoformat(timespec="seconds"), "fim": e.isoformat(timespec="seconds")}


def post_reserva(c, cliente_id, sala_id, s, participantes=1, chave=None):
    return c.post(
        "/reservas",
        json={"cliente_id": cliente_id, "sala_id": sala_id, **s, "participantes": participantes},
        headers={"Idempotency-Key": chave or str(uuid4())},
    )


@pytest.fixture()
def cenario(client):
    u = client.post("/unidades", json={"nome": "Centro", "endereco": "Rua A, 1", "cidade": "São Paulo"}).json()
    sala = client.post("/salas", json={"unidade_id": u["id"], "nome": "Sala 1", "capacidade": 4}).json()
    off = client.post(
        "/salas", json={"unidade_id": u["id"], "nome": "Sala Off", "capacidade": 4, "situacao": "INDISPONIVEL"}
    ).json()
    cli = client.post("/clientes", json={"nome": "Ana", "email": "ana@exemplo.com"}).json()
    return {"unidade": u, "sala": sala, "off": off, "cliente": cli, "dia": 30}


def test_health(client):
    r = client.get("/health")
    assert (r.status_code, r.json()) == (200, {"status": "ok"})


# ---------------- Cadastros ----------------
def test_cadastros(client):
    r = client.post("/unidades", json={"nome": "Centro", "endereco": "Rua A", "cidade": "SP"})
    assert r.status_code == 201 and r.json() == {"id": 1, "nome": "Centro", "endereco": "Rua A", "cidade": "SP"}
    r = client.post("/salas", json={"unidade_id": 1, "nome": "S1", "capacidade": 4})
    assert r.status_code == 201
    assert r.json() == {"id": 1, "unidade_id": 1, "nome": "S1", "capacidade": 4, "situacao": "DISPONIVEL", "descricao": ""}
    r = client.post("/clientes", json={"nome": "Ana", "email": "ANA@Exemplo.com "})
    assert r.status_code == 201 and r.json()["email"] == "ana@exemplo.com"
    assert len(client.get("/unidades").json()) == 1
    assert len(client.get("/salas").json()) == 1
    assert len(client.get("/clientes").json()) == 1


def test_unidade_duplicada_e_campos(client):
    client.post("/unidades", json={"nome": "Centro", "endereco": "x", "cidade": "y"})
    r = client.post("/unidades", json={"nome": " centro ", "endereco": "x", "cidade": "y"})
    assert (r.status_code, r.json()) == (409, {"detail": "Já existe uma unidade com este nome."})
    r = client.post("/unidades", json={"nome": "Z"})
    assert (r.status_code, r.json()) == (422, {"detail": "Campos obrigatórios ausentes: endereco, cidade."})


def test_sala_erros(client, cenario):
    r = client.post("/salas", json={"unidade_id": 999, "nome": "X", "capacidade": 2})
    assert (r.status_code, r.json()) == (404, {"detail": "Unidade não encontrada."})
    r = client.post("/salas", json={"unidade_id": 1, "nome": "X", "capacidade": 0})
    assert (r.status_code, r.json()) == (422, {"detail": "A capacidade deve ser um número inteiro maior que zero."})


def test_cliente_erros(client, cenario):
    r = client.post("/clientes", json={"nome": "X", "email": "invalido"})
    assert (r.status_code, r.json()) == (422, {"detail": "E-mail inválido."})
    r = client.post("/clientes", json={"nome": "X", "email": "ANA@exemplo.com"})
    assert (r.status_code, r.json()) == (409, {"detail": "Já existe um cliente com este e-mail."})


# ---------------- Reservas ----------------
def test_reserva_valida_e_idempotencia(client, cenario):
    c, s = cenario, slot(cenario["dia"], 10)
    chave = str(uuid4())
    r1 = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s, 3, chave)
    assert r1.status_code == 201
    res = r1.json()
    assert res["status"] == "AGENDADA" and res["codigo"] == "CH-107919" and res["cancelado_em"] is None
    assert res["inicio"] == s["inicio"] and res["fim"] == s["fim"] and res["participantes"] == 3
    r2 = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s, 3, chave)
    assert r2.status_code == 200 and r2.json()["id"] == res["id"]
    assert len(client.get("/reservas").json()) == 1


def test_conflito_de_horario(client, cenario):
    c = cenario
    assert post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 10)).status_code == 201
    r = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 11))
    assert r.status_code == 409
    assert r.json()["detail"].startswith("Conflito de horário")


def test_horarios_que_apenas_encostam_sao_permitidos(client, cenario):
    c = cenario
    assert post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 10)).status_code == 201
    assert post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 12)).status_code == 201


def test_concorrencia_apenas_uma_confirmada(client, cenario):
    c, s = cenario, slot(cenario["dia"], 15, 1)

    def tentar(_):
        with TestClient(app) as cli:
            return post_reserva(cli, c["cliente"]["id"], c["sala"]["id"], s).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codigos = sorted(pool.map(tentar, [1, 2]))
    assert codigos == [201, 409]


def test_validacoes_de_reserva(client, cenario):
    c, d = cenario, cenario["dia"]
    cid, sid = c["cliente"]["id"], c["sala"]["id"]

    r = post_reserva(client, cid, sid, slot(d, 18, 1), 10)
    assert (r.status_code, r.json()) == (422, {"detail": "A sala comporta no máximo 4 pessoas."})

    s = slot(d, 19, 1)
    r = post_reserva(client, cid, sid, {"inicio": s["fim"], "fim": s["inicio"]})
    assert (r.status_code, r.json()) == (422, {"detail": "O horário final deve ser posterior ao horário inicial."})

    r = post_reserva(client, 99999, sid, slot(d, 20, 1))
    assert (r.status_code, r.json()) == (404, {"detail": "Cliente não encontrado."})
    r = post_reserva(client, cid, 99999, slot(d, 20, 1))
    assert (r.status_code, r.json()) == (404, {"detail": "Sala não encontrada."})

    r = post_reserva(client, cid, c["off"]["id"], slot(d, 9, 1))
    assert (r.status_code, r.json()) == (409, {"detail": "A sala está temporariamente indisponível."})

    r = post_reserva(client, cid, sid, slot(-2, 10, 1))
    assert (r.status_code, r.json()) == (422, {"detail": "Não é possível reservar um horário no passado."})

    r = post_reserva(client, cid, sid, slot(d, 8, 1), 0)
    assert (r.status_code, r.json()) == (422, {"detail": "Informe ao menos 1 participante."})

    r = post_reserva(client, cid, sid, {"inicio": "banana", "fim": "lixo"})
    assert (r.status_code, r.json()) == (422, {"detail": "Datas inválidas. Utilize o formato ISO 8601."})

    r = client.post("/reservas", json={"cliente_id": cid})
    assert (r.status_code, r.json()) == (
        422,
        {"detail": "Campos obrigatórios ausentes: sala_id, inicio, fim, participantes."},
    )


# ---------------- Consultas ----------------
def test_consultas(client, cenario):
    c, s = cenario, slot(cenario["dia"], 10)
    res = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s, 2).json()

    assert client.get(f"/reservas/{res['id']}").json()["id"] == res["id"]
    assert client.get("/reservas/9999").json() == {"detail": "Reserva não encontrada."}

    lista = client.get(f"/clientes/{c['cliente']['id']}/reservas").json()
    assert [r["id"] for r in lista] == [res["id"]]
    assert client.get("/clientes/9999/reservas").status_code == 404

    dia = s["inicio"][:10]
    da_sala = client.get(f"/salas/{c['sala']['id']}/reservas", params={"inicio": dia + "T00:00:00", "fim": dia + "T23:59:00"})
    assert len(da_sala.json()) == 1
    fora = client.get(f"/salas/{c['sala']['id']}/reservas", params={"inicio": dia + "T12:00:00"})
    assert fora.json() == []
    assert client.get("/salas/9999/reservas").status_code == 404

    filtro = client.get("/reservas", params={"status": "CANCELADA"})
    assert filtro.json() == []


def test_ordenacao_das_listas(client, cenario):
    c = cenario
    a = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 14, 1)).json()
    b = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 9, 1)).json()
    assert [r["id"] for r in client.get(f"/salas/{c['sala']['id']}/reservas").json()] == [b["id"], a["id"]]
    assert [r["id"] for r in client.get("/reservas").json()] == [a["id"], b["id"]]
    assert [r["id"] for r in client.get(f"/clientes/{c['cliente']['id']}/reservas").json()] == [a["id"], b["id"]]


def test_salas_disponiveis(client, cenario):
    c, s = cenario, slot(cenario["dia"], 10)
    ids = lambda r: [x["id"] for x in r.json()]  # noqa: E731
    assert ids(client.get("/salas/disponiveis", params=s)) == [c["sala"]["id"]]  # a indisponível não aparece
    post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s)
    assert ids(client.get("/salas/disponiveis", params=s)) == []
    outro = slot(cenario["dia"], 14)
    assert ids(client.get("/salas/disponiveis", params={**outro, "participantes": 5})) == []
    assert ids(client.get("/salas/disponiveis", params={**outro, "participantes": 4})) == [c["sala"]["id"]]
    assert ids(client.get("/salas/disponiveis", params={**outro, "unidade_id": 999})) == []
    r = client.get("/salas/disponiveis")
    assert (r.status_code, r.json()) == (422, {"detail": 'Informe os parâmetros "inicio" e "fim" no formato ISO 8601.'})
    r = client.get("/salas/disponiveis", params={"inicio": s["fim"], "fim": s["inicio"]})
    assert r.status_code == 422


# ---------------- Cancelamento ----------------
def test_cancelamento_e_novo_agendamento(client, cenario):
    c, s = cenario, slot(cenario["dia"], 10)
    res = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s).json()
    r = client.patch(f"/reservas/{res['id']}/cancelar")
    assert r.status_code == 200 and r.json()["status"] == "CANCELADA" and r.json()["cancelado_em"]
    r = client.patch(f"/reservas/{res['id']}/cancelar")
    assert (r.status_code, r.json()) == (409, {"detail": "Esta reserva já está cancelada."})
    assert client.patch("/reservas/9999/cancelar").status_code == 404
    assert post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s, 2).status_code == 201


def test_reserva_vencida_vira_realizada(client, cenario, monkeypatch):
    c, s = cenario, slot(cenario["dia"], 10)
    res = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], s).json()
    import app.database as db

    futuro = datetime.now() + timedelta(days=cenario["dia"] + 1)
    monkeypatch.setattr(db, "agora", lambda: futuro)
    r = client.get(f"/reservas/{res['id']}")
    assert r.json()["status"] == "REALIZADA"
    r = client.patch(f"/reservas/{res['id']}/cancelar")
    assert (r.status_code, r.json()) == (409, {"detail": "Reservas realizadas não podem ser canceladas."})


# ---------------- Relatório ----------------
def test_relatorio(client, cenario):
    c = cenario
    post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 10, 2))
    cancelada = post_reserva(client, c["cliente"]["id"], c["sala"]["id"], slot(c["dia"], 14, 1)).json()
    client.patch(f"/reservas/{cancelada['id']}/cancelar")
    linhas = client.get("/relatorios/reservas").json()
    assert [l["sala_id"] for l in linhas] == [c["sala"]["id"], c["off"]["id"]]  # ordenado por total desc
    assert linhas[0] == {
        "sala_id": c["sala"]["id"],
        "sala_nome": "Sala 1",
        "unidade_nome": "Centro",
        "total_reservas": 1,
        "agendadas": 1,
        "realizadas": 0,
        "canceladas": 1,
        "horas_reservadas": 2.0,
    }
    assert linhas[1]["total_reservas"] == 0  # sala sem reservas também aparece


# ---------------- Convenções gerais ----------------
def test_rota_inexistente_e_formato_de_erro(client):
    r = client.get("/nada")
    assert (r.status_code, r.json()) == (404, {"detail": "Rota não encontrada: GET /nada"})
    r = client.delete("/reservas")
    assert (r.status_code, r.json()) == (404, {"detail": "Rota não encontrada: DELETE /reservas"})
    assert client.get("/reservas/abc").json() == {"detail": "Rota não encontrada: GET /reservas/abc"}
    r = client.post("/unidades", content="{quebrado", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


@pytest.mark.parametrize("origem", ["http://127.0.0.1:5500", "http://localhost:5500"])
def test_cors(client, origem):
    r = client.options(
        "/reservas",
        headers={
            "Origin": origem,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,idempotency-key",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == origem
    assert "idempotency-key" in r.headers["access-control-allow-headers"].lower()
    r = client.get("/unidades", headers={"Origin": origem})
    assert r.headers["access-control-allow-origin"] == origem
