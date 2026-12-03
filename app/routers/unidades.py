from typing import Any

from fastapi import APIRouter, Body, Depends
from psycopg import Connection

from ..database import get_db
from ..errors import erro
from ..schemas import Unidade
from ..utils import corpo, obrigatorios, transaction, unidade_dict

router = APIRouter(prefix="/unidades", tags=["Unidades"])


@router.get("", response_model=list[Unidade])
def listar_unidades(conn: Connection = Depends(get_db)):
    return [unidade_dict(r) for r in conn.execute("SELECT * FROM unidade ORDER BY id")]


@router.post("", status_code=201, response_model=Unidade)
def criar_unidade(body: Any = Body(default=None), conn: Connection = Depends(get_db)):
    body = corpo(body)
    obrigatorios(body, ["nome", "endereco", "cidade"])
    nome = str(body["nome"]).strip()
    with transaction(conn):
        # Checagem em Python (cobre acentos); o índice único em lower(nome) do banco é a garantia final.
        if any(r["nome"].lower() == nome.lower() for r in conn.execute("SELECT nome FROM unidade")):
            raise erro(409, "Já existe uma unidade com este nome.")
        row = conn.execute(
            "INSERT INTO unidade (nome, endereco, cidade) VALUES (%s, %s, %s) RETURNING *",
            (nome, str(body["endereco"]).strip(), str(body["cidade"]).strip()),
        ).fetchone()
    return unidade_dict(row)
