"""Os testes usam SEMPRE o TEST_DATABASE_URL (branch dev do Neon), nunca o banco de produção."""
import os

import pytest
from dotenv import load_dotenv

load_dotenv()
_teste = os.environ.get("TEST_DATABASE_URL", "").strip()
_producao = os.environ.get("DATABASE_URL", "").strip()
if not _teste:
    pytest.exit("TEST_DATABASE_URL não definida no .env: os testes precisam de um banco próprio (branch dev).", 2)
if _teste == _producao:
    pytest.exit("TEST_DATABASE_URL é igual à DATABASE_URL: recusando rodar testes no banco de produção.", 2)
os.environ["DATABASE_URL"] = _teste  # a aplicação (e o uvicorn dos testes de concorrência) passa a usar o banco de testes

from fastapi.testclient import TestClient  # noqa: E402

from app.database import TABELAS, close_pool, connect, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def _conexao_de_limpeza():
    """Uma única conexão (e uma única criação do schema) para a sessão inteira: o banco é remoto e cada ida e volta custa."""
    init_db()
    conn = connect()
    yield conn
    conn.close()
    close_pool()


@pytest.fixture()
def banco(_conexao_de_limpeza):
    """Cada teste começa com as tabelas vazias e os ids reiniciados em 1."""
    _conexao_de_limpeza.execute(f"TRUNCATE {', '.join(TABELAS)} RESTART IDENTITY CASCADE")


@pytest.fixture()
def client(banco):
    with TestClient(app) as c:
        yield c

