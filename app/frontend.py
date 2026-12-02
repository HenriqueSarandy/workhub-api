"""Serve o front-end (pasta irmã ../workhub-front) pela própria API, em http://localhost:8000/app/.

Se a pasta não existir (por exemplo, quem clonou só a API), nada é montado e a API funciona normalmente.
Use a variável de ambiente WORKHUB_FRONT para apontar para outra pasta.
"""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

PREFIXO = "/app"
FRONT_PADRAO = Path(__file__).resolve().parent.parent.parent / "workhub-front"


def pasta_do_front() -> Path:
    return Path(os.environ.get("WORKHUB_FRONT", FRONT_PADRAO))


class ArquivosDoFront(StaticFiles):
    """StaticFiles que nunca entrega arquivos ou pastas ocultas (.git, .env, .vscode...)."""

    async def get_response(self, path: str, scope):
        if any(parte.startswith(".") for parte in Path(path).parts):
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)


def montar_front(app: FastAPI) -> bool:
    pasta = pasta_do_front()
    if not (pasta / "index.html").is_file():
        return False

    # Abre o front já no modo "API real": o ?api=real fica salvo no navegador (localStorage),
    # então o front não precisa ser alterado.
    @app.get("/", include_in_schema=False)
    def inicio():
        return RedirectResponse(f"{PREFIXO}/index.html?api=real")

    app.mount(PREFIXO, ArquivosDoFront(directory=pasta, html=True), name="front")
    return True
