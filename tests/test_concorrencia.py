"""Concorrência com a API rodando de verdade (uvicorn em outro processo, no banco de testes)."""
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from app.database import connect

from tests.test_api import slot

RAIZ = Path(__file__).resolve().parent.parent
CONFLITO = "Conflito de horário: já existe uma reserva ativa para esta sala no período solicitado."
THREADS = 20


def porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def api(banco):
    """Sobe a API de verdade (uvicorn) apontando para o banco de testes, já vazio, e devolve a URL."""
    porta = porta_livre()
    url = f"http://127.0.0.1:{porta}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(porta), "--log-level", "warning"],
        cwd=RAIZ,
        env={**os.environ},  # DATABASE_URL já aponta para o banco de testes (conftest)
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)
        else:
            pytest.fail("A API não subiu a tempo.")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def preparar(url: str) -> dict:
    u = httpx.post(f"{url}/unidades", json={"nome": "Centro", "endereco": "Rua A, 1", "cidade": "SP"}).json()
    sala = httpx.post(f"{url}/salas", json={"unidade_id": u["id"], "nome": "Sala 1", "capacidade": 4}).json()
    cli = httpx.post(f"{url}/clientes", json={"nome": "Ana", "email": "ana@exemplo.com"}).json()
    return {"sala_id": sala["id"], "cliente_id": cli["id"]}


def disparar(url: str, corpo_por_thread, chave_por_thread):
    """Dispara THREADS requisições POST /reservas ao mesmo tempo (barreira) e devolve as respostas."""
    barreira = threading.Barrier(THREADS)

    def tentar(i):
        with httpx.Client(timeout=30) as cli:
            cli.get(f"{url}/health")  # abre a conexão antes da largada
            barreira.wait()
            return cli.post(
                f"{url}/reservas", json=corpo_por_thread(i), headers={"Idempotency-Key": chave_por_thread(i)}
            )

    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        return list(pool.map(tentar, range(THREADS)))


def contar() -> int:
    conn = connect()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM reserva").fetchone()["n"]
    finally:
        conn.close()


def test_20_threads_mesmo_horario_so_uma_confirmada(api):
    url = api
    ids = preparar(url)
    s = slot(30, 10, 2)
    corpo = {**ids, **s, "participantes": 2}

    respostas = disparar(url, lambda i: corpo, lambda i: str(uuid4()))

    codigos = sorted(r.status_code for r in respostas)
    assert codigos == [201] + [409] * (THREADS - 1), codigos
    for r in respostas:
        if r.status_code == 409:
            assert r.json() == {"detail": CONFLITO}
    assert contar() == 1
    assert len(httpx.get(f"{url}/reservas").json()) == 1


def test_20_threads_horarios_diferentes_todas_confirmadas(api):
    url = api
    ids = preparar(url)
    # 20 blocos de 1 h que apenas encostam entre si, em dias diferentes: nenhuma conflita.
    respostas = disparar(
        url,
        lambda i: {**ids, **slot(10 + i, 10, 1), "participantes": 1},
        lambda i: str(uuid4()),
    )
    assert [r.status_code for r in respostas] == [201] * THREADS
    assert contar() == THREADS


def test_20_threads_mesma_idempotency_key_cria_uma_reserva(api):
    url = api
    ids = preparar(url)
    corpo = {**ids, **slot(30, 10, 2), "participantes": 2}

    respostas = disparar(url, lambda i: corpo, lambda i: "chave-unica")

    codigos = sorted(r.status_code for r in respostas)
    assert codigos == [200] * (THREADS - 1) + [201], codigos
    assert len({r.json()["id"] for r in respostas}) == 1  # todas devolvem a mesma reserva
    assert contar() == 1
