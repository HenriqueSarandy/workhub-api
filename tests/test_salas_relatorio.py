"""GET /salas/{id}/reservas, GET /salas/disponiveis e GET /relatorios/reservas."""
import pytest

from tests.test_api import cenario, post_reserva, slot  # noqa: F401  (cenario é fixture)


def ids(r):
    return [x["id"] for x in r.json()]


def reservar(client, sala_id, s, participantes=1, cliente_id=1):
    r = post_reserva(client, cliente_id, sala_id, s, participantes)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def duas_salas(client, cenario):
    """Sala 1 (cap. 4, unid. 1), Sala 2 indisponível, Sala 3 (cap. 10) na unidade 2."""
    u2 = client.post("/unidades", json={"nome": "Norte", "endereco": "Rua B, 2", "cidade": "Recife"}).json()
    s3 = client.post("/salas", json={"unidade_id": u2["id"], "nome": "Sala Grande", "capacidade": 10}).json()
    return {**cenario, "u2": u2, "grande": s3}


# ---------------- GET /salas/{id}/reservas ----------------
def test_reservas_da_sala_ordem_crescente(client, cenario):
    d = cenario["dia"]
    tarde = reservar(client, 1, slot(d, 14, 1))
    manha = reservar(client, 1, slot(d, 8, 1))
    outro_dia = reservar(client, 1, slot(d - 1, 9, 1))
    r = client.get("/salas/1/reservas")
    assert r.status_code == 200
    assert ids(r) == [outro_dia["id"], manha["id"], tarde["id"]]


def test_reservas_da_sala_inclui_canceladas_e_ignora_outras_salas(client, duas_salas):
    d = duas_salas["dia"]
    a = reservar(client, 1, slot(d, 8, 1))
    reservar(client, duas_salas["grande"]["id"], slot(d, 8, 1))
    client.patch(f"/reservas/{a['id']}/cancelar")
    r = client.get("/salas/1/reservas")
    assert ids(r) == [a["id"]]
    assert r.json()[0]["status"] == "CANCELADA"


def test_reservas_da_sala_filtro_de_periodo(client, cenario):
    d = cenario["dia"]
    a = reservar(client, 1, slot(d, 8, 2))  # 08-10
    b = reservar(client, 1, slot(d, 14, 1))  # 14-15
    get = lambda i, f: ids(client.get("/salas/1/reservas", params={"inicio": i, "fim": f}))  # noqa: E731
    assert get(slot(d, 9)["inicio"], slot(d, 12)["inicio"]) == [a["id"]]
    assert get(slot(d, 10)["inicio"], slot(d, 14)["inicio"]) == []  # só encosta
    assert ids(client.get("/salas/1/reservas", params={"inicio": slot(d, 9)["inicio"]})) == [a["id"], b["id"]]
    assert ids(client.get("/salas/1/reservas", params={"fim": slot(d, 9)["inicio"]})) == [a["id"]]
    assert ids(client.get("/salas/1/reservas", params={"inicio": "", "fim": ""})) == [a["id"], b["id"]]


def test_reservas_da_sala_inexistente_404(client, cenario):
    r = client.get("/salas/99/reservas")
    assert (r.status_code, r.json()) == (404, {"detail": "Sala não encontrada."})


# ---------------- GET /salas/disponiveis ----------------
def disponiveis(client, s, **extra):
    return client.get("/salas/disponiveis", params={**s, **extra})


def test_disponiveis_exclui_indisponivel(client, duas_salas):
    r = disponiveis(client, slot(duas_salas["dia"], 10))
    assert r.status_code == 200
    assert ids(r) == [1, duas_salas["grande"]["id"]]  # a sala "off" (id 2) fica de fora


def test_disponiveis_exclui_sala_com_reserva_sobreposta(client, duas_salas):
    d = duas_salas["dia"]
    reservar(client, 1, slot(d, 10, 2))  # 10-12
    assert 1 not in ids(disponiveis(client, slot(d, 11, 2)))
    assert 1 not in ids(disponiveis(client, slot(d, 9, 2)))
    assert 1 in ids(disponiveis(client, slot(d, 12, 2)))  # só encosta
    assert 1 in ids(disponiveis(client, slot(d, 8, 2)))


def test_disponiveis_cancelada_libera_a_sala(client, duas_salas):
    d = duas_salas["dia"]
    res = reservar(client, 1, slot(d, 10, 2))
    client.patch(f"/reservas/{res['id']}/cancelar")
    assert 1 in ids(disponiveis(client, slot(d, 10, 2)))


def test_disponiveis_filtra_capacidade_e_unidade(client, duas_salas):
    s = slot(duas_salas["dia"], 10)
    grande = duas_salas["grande"]["id"]
    assert ids(disponiveis(client, s, participantes=4)) == [1, grande]
    assert ids(disponiveis(client, s, participantes=5)) == [grande]
    assert ids(disponiveis(client, s, participantes=11)) == []
    assert ids(disponiveis(client, s, unidade_id=duas_salas["u2"]["id"])) == [grande]
    assert ids(disponiveis(client, s, participantes="", unidade_id="")) == [1, grande]  # vazio = ausente


def test_disponiveis_parametros_invalidos_422(client, cenario):
    msg = {"detail": 'Informe os parâmetros "inicio" e "fim" no formato ISO 8601.'}
    for params in ({}, {"inicio": "x", "fim": "y"}, {"inicio": slot(1, 10)["inicio"]}, {"inicio": "", "fim": ""}):
        r = client.get("/salas/disponiveis", params=params)
        assert (r.status_code, r.json()) == (422, msg)
    s = slot(cenario["dia"], 10)
    r = client.get("/salas/disponiveis", params={"inicio": s["fim"], "fim": s["inicio"]})
    assert (r.status_code, r.json()) == (422, {"detail": "O horário final deve ser posterior ao horário inicial."})
    r = client.get("/salas/disponiveis", params={"inicio": s["inicio"], "fim": s["inicio"]})
    assert r.status_code == 422


# ---------------- GET /relatorios/reservas ----------------
def test_relatorio_sem_reservas_lista_todas_as_salas_com_zeros(client, duas_salas):
    r = client.get("/relatorios/reservas")
    assert r.status_code == 200
    linhas = r.json()
    assert [l["sala_id"] for l in linhas] == [1, 2, 3]  # empate em 0: ordem por id
    assert linhas[0] == {
        "sala_id": 1, "sala_nome": "Sala 1", "unidade_nome": "Centro", "total_reservas": 0,
        "agendadas": 0, "realizadas": 0, "canceladas": 0, "horas_reservadas": 0,
    }
    assert linhas[2]["unidade_nome"] == "Norte"


def test_relatorio_contagens_horas_e_ordem(client, duas_salas):
    d = duas_salas["dia"]
    grande = duas_salas["grande"]["id"]
    reservar(client, 1, slot(d, 8, 1))  # 1 h
    cancelada = reservar(client, 1, slot(d, 10, 3))  # 3 h, cancelada: não conta nas horas
    client.patch(f"/reservas/{cancelada['id']}/cancelar")
    reservar(client, grande, slot(d, 8, 2))  # 2 h
    reservar(client, grande, slot(d, 12, 1))  # 1 h
    meia = slot(d, 15, 1)
    meia["fim"] = meia["fim"].replace(":00:00", ":30:00")  # 1,5 h
    reservar(client, grande, meia)

    linhas = {l["sala_id"]: l for l in client.get("/relatorios/reservas").json()}
    assert (linhas[1]["total_reservas"], linhas[1]["agendadas"], linhas[1]["canceladas"]) == (1, 1, 1)
    assert linhas[1]["horas_reservadas"] == 1
    assert (linhas[grande]["total_reservas"], linhas[grande]["horas_reservadas"]) == (3, 4.5)
    assert linhas[2]["total_reservas"] == 0
    # total_reservas decrescente
    assert [l["sala_id"] for l in client.get("/relatorios/reservas").json()] == [grande, 1, 2]


def test_relatorio_realizadas(client, duas_salas):
    import sqlite3

    from app.database import db_path

    reservar(client, 1, slot(duas_salas["dia"], 8, 1))
    reservar(client, 1, slot(duas_salas["dia"], 10, 1))
    with sqlite3.connect(db_path()) as c:
        c.execute("UPDATE reserva SET inicio='2020-01-01T10:00:00', fim='2020-01-01T12:00:00' WHERE id=1")
    linha = client.get("/relatorios/reservas").json()[0]
    assert (linha["total_reservas"], linha["agendadas"], linha["realizadas"]) == (2, 1, 1)
    assert linha["horas_reservadas"] == 3  # 2 h + 1 h


def test_relatorio_filtro_de_periodo_mantem_salas_sem_reservas(client, duas_salas):
    d = duas_salas["dia"]
    reservar(client, 1, slot(d, 8, 1))
    reservar(client, 1, slot(d + 5, 8, 1))
    r = client.get("/relatorios/reservas", params={"inicio": slot(d + 3, 0)["inicio"], "fim": slot(d + 9, 0)["inicio"]})
    linhas = {l["sala_id"]: l for l in r.json()}
    assert sorted(linhas) == [1, 2, 3]  # todas as salas continuam na lista
    assert linhas[1]["total_reservas"] == 1
    r = client.get("/relatorios/reservas", params={"inicio": slot(d + 20, 0)["inicio"]})
    assert all(l["total_reservas"] == 0 for l in r.json())
    r = client.get("/relatorios/reservas", params={"inicio": "", "fim": ""})
    assert {l["sala_id"]: l["total_reservas"] for l in r.json()}[1] == 2
