"""O front é servido pela API em /app (pasta configurável por WORKHUB_FRONT)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import registrar_handlers
from app.frontend import montar_front


@pytest.fixture()
def front(tmp_path, monkeypatch):
    (tmp_path / "css").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "index.html").write_text("<h1>CINEHUB</h1>", encoding="utf-8")
    (tmp_path / "css" / "styles.css").write_text("body{}", encoding="utf-8")
    (tmp_path / ".git" / "config").write_text("segredo", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=x", encoding="utf-8")
    monkeypatch.setenv("WORKHUB_FRONT", str(tmp_path))
    app = FastAPI()
    registrar_handlers(app)
    assert montar_front(app) is True
    return TestClient(app)


def test_serve_arquivos_do_front(front):
    r = front.get("/app/index.html")
    assert (r.status_code, r.text) == (200, "<h1>CINEHUB</h1>")
    assert front.get("/app/css/styles.css").status_code == 200
    assert front.get("/app/").text == "<h1>CINEHUB</h1>"  # pasta serve o index.html


def test_raiz_redireciona_para_o_front_em_modo_real(front):
    r = front.get("/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/app/index.html?api=real"


@pytest.mark.parametrize("caminho", ["/app/.git/config", "/app/.env", "/app/.git/", "/app/css/../.env"])
def test_nao_entrega_arquivos_ocultos(front, caminho):
    r = front.get(caminho)
    assert r.status_code == 404
    assert "segredo" not in r.text and "TOKEN" not in r.text


def test_arquivo_inexistente_404_em_json(front):
    r = front.get("/app/nao-existe.js")
    assert r.status_code == 404
    assert isinstance(r.json()["detail"], str)


def test_sem_pasta_do_front_nada_e_montado(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKHUB_FRONT", str(tmp_path / "nao-existe"))
    app = FastAPI()
    assert montar_front(app) is False
    assert TestClient(app).get("/app/index.html").status_code == 404


def test_api_continua_funcionando_com_o_front_montado(client):
    """O app real (com o front irmão, se existir) mantém as rotas e o formato de erro da API."""
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/unidades").status_code == 200
    r = client.get("/rota-que-nao-existe")
    assert (r.status_code, r.json()) == (404, {"detail": "Rota não encontrada: GET /rota-que-nao-existe"})
