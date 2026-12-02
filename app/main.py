"""WorkHub API (FastAPI + SQLite).

O comportamento segue o mock do front (../workhub-front/js/mock-api.js):
mesmas rotas, mensagens, códigos HTTP, ordem de validação e ordenação.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import init_db
from .errors import registrar_handlers
from .frontend import montar_front
from .routers import clientes, health, relatorios, reservas, salas, unidades

ORIGENS = ["http://127.0.0.1:5500", "http://localhost:5500"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="WorkHub API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENS,
    allow_methods=["*"],
    allow_headers=["*"],
)
registrar_handlers(app)

for r in (health, unidades, salas, clientes, reservas, relatorios):
    app.include_router(r.router)

montar_front(app)  # por último: o front fica em /app e não interfere nas rotas da API
