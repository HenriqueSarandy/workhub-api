"""Rotas de unidades, salas e clientes: códigos HTTP e mensagens iguais às do mock-api.js."""
import pytest

UNIDADE = {"nome": "Unidade Teste", "endereco": "Rua A, 1", "cidade": "Recife — PE"}


@pytest.fixture()
def unidade(client):
    r = client.post("/unidades", json=UNIDADE)
    assert r.status_code == 201
    return r.json()


# ---------------- Unidades ----------------
def test_unidades_listagem_vazia(client):
    r = client.get("/unidades")
    assert r.status_code == 200
    assert r.json() == []


def test_unidade_criada_aparece_na_listagem(client):
    r = client.post("/unidades", json=UNIDADE)
    assert r.status_code == 201
    assert r.json() == {"id": 1, **UNIDADE}
    assert client.get("/unidades").json() == [r.json()]


@pytest.mark.parametrize("nome", ["Unidade Teste", "UNIDADE teste", "  unidade TESTE  "])
def test_unidade_nome_repetido_409(client, unidade, nome):
    r = client.post("/unidades", json={**UNIDADE, "nome": nome})
    assert r.status_code == 409
    assert r.json() == {"detail": "Já existe uma unidade com este nome."}


def test_unidade_campos_ausentes_422(client):
    r = client.post("/unidades", json={"nome": "Z", "endereco": "  "})
    assert r.status_code == 422
    assert r.json() == {"detail": "Campos obrigatórios ausentes: endereco, cidade."}


# ---------------- Salas ----------------
def test_salas_listagem_vazia(client):
    assert client.get("/salas").json() == []


def test_sala_valida_usa_padroes(client, unidade):
    r = client.post("/salas", json={"unidade_id": unidade["id"], "nome": "Sala 1", "capacidade": 10})
    assert r.status_code == 201
    assert r.json() == {
        "id": 1, "unidade_id": 1, "nome": "Sala 1", "capacidade": 10, "situacao": "DISPONIVEL", "descricao": "",
    }
    assert client.get("/salas").json() == [r.json()]


def test_sala_indisponivel_com_descricao(client, unidade):
    corpo = {"unidade_id": 1, "nome": "Sala 2", "capacidade": 4, "situacao": "INDISPONIVEL", "descricao": "obra"}
    r = client.post("/salas", json=corpo)
    assert r.status_code == 201
    assert r.json()["situacao"] == "INDISPONIVEL"
    assert r.json()["descricao"] == "obra"


def test_sala_situacao_desconhecida_vira_disponivel(client, unidade):
    r = client.post("/salas", json={"unidade_id": 1, "nome": "S", "capacidade": 4, "situacao": "XYZ"})
    assert r.status_code == 201
    assert r.json()["situacao"] == "DISPONIVEL"


def test_sala_campos_ausentes_422(client):
    r = client.post("/salas", json={"nome": "Sala"})
    assert r.status_code == 422
    assert r.json() == {"detail": "Campos obrigatórios ausentes: unidade_id, capacidade."}


def test_sala_unidade_inexistente_404(client):
    r = client.post("/salas", json={"unidade_id": 99, "nome": "S", "capacidade": 5})
    assert r.status_code == 404
    assert r.json() == {"detail": "Unidade não encontrada."}


@pytest.mark.parametrize("capacidade", [0, -3, 2.5, "abc"])
def test_sala_capacidade_invalida_422(client, unidade, capacidade):
    r = client.post("/salas", json={"unidade_id": 1, "nome": "S", "capacidade": capacidade})
    assert r.status_code == 422
    assert r.json() == {"detail": "A capacidade deve ser um número inteiro maior que zero."}


# ---------------- Clientes ----------------
def test_clientes_listagem_vazia(client):
    assert client.get("/clientes").json() == []


def test_cliente_valido_grava_email_em_minusculas(client):
    r = client.post("/clientes", json={"nome": "Ana", "email": "ANA@Teste.com", "telefone": "1"})
    assert r.status_code == 201
    assert r.json() == {"id": 1, "nome": "Ana", "email": "ana@teste.com", "telefone": "1", "documento": ""}
    assert client.get("/clientes").json() == [r.json()]


def test_cliente_email_repetido_409(client):
    client.post("/clientes", json={"nome": "Ana", "email": "ana@teste.com"})
    r = client.post("/clientes", json={"nome": "Outra", "email": "ANA@teste.com"})
    assert r.status_code == 409
    assert r.json() == {"detail": "Já existe um cliente com este e-mail."}


@pytest.mark.parametrize("email", ["bia-sem-arroba", "bia@", "@x.com", "bia@x", "b ia@x.com"])
def test_cliente_email_invalido_422(client, email):
    r = client.post("/clientes", json={"nome": "Bia", "email": email})
    assert r.status_code == 422
    assert r.json() == {"detail": "E-mail inválido."}


def test_cliente_campos_ausentes_422(client):
    r = client.post("/clientes", json={})
    assert r.status_code == 422
    assert r.json() == {"detail": "Campos obrigatórios ausentes: nome, email."}
