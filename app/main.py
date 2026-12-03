"""WorkHub API (FastAPI + PostgreSQL).

O comportamento segue o mock do front (../workhub-front/js/mock-api.js):
mesmas rotas, mensagens, códigos HTTP, ordem de validação e ordenação.
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import close_pool, init_db
from .errors import registrar_handlers
from .frontend import montar_front
from .routers import clientes, health, relatorios, reservas, salas, unidades

ORIGENS_PADRAO = ["http://127.0.0.1:5500", "http://localhost:5500"]


def origens_permitidas() -> list[str]:
    """Origens do CORS: CORS_ORIGINS (separadas por vírgula) mais localhost:5500 e 127.0.0.1:5500 (padrão)."""
    extras = [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    return ORIGENS_PADRAO + [o for o in extras if o not in ORIGENS_PADRAO]


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()  # cria extensão, tabelas, índices e a exclusion constraint se ainda não existirem
    yield
    close_pool()


app = FastAPI(title="WorkHub API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origens_permitidas(),
    allow_methods=["*"],
    allow_headers=["*"],
)
registrar_handlers(app)

for r in (health, unidades, salas, clientes, reservas, relatorios):
    app.include_router(r.router)

montar_front(app)  # por último: o front fica em /app e não interfere nas rotas da API
