import re
from typing import Any

from fastapi import APIRouter, Body, Depends
from psycopg import Connection

from ..database import get_db
from ..errors import erro
from ..schemas import Cliente, Reserva
from ..utils import cliente_dict, corpo, obrigatorios, reserva_dict, transaction

router = APIRouter(prefix="/clientes", tags=["Clientes"])

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@router.get("", response_model=list[Cliente])
def listar_clientes(conn: Connection = Depends(get_db)):
    return [cliente_dict(r) for r in conn.execute("SELECT * FROM cliente ORDER BY id")]


@router.post("", status_code=201, response_model=Cliente)
def criar_cliente(body: Any = Body(default=None), conn: Connection = Depends(get_db)):
    body = corpo(body)
    obrigatorios(body, ["nome", "email"])
    email = str(body["email"]).strip().lower()
    if not EMAIL_RE.match(email):
        raise erro(422, "E-mail inválido.")
    with transaction(conn):
        if conn.execute("SELECT 1 FROM cliente WHERE email = %s", (email,)).fetchone():
            raise erro(409, "Já existe um cliente com este e-mail.")
        row = conn.execute(
            "INSERT INTO cliente (nome, email, telefone, documento) VALUES (%s, %s, %s, %s) RETURNING *",
            (str(body["nome"]).strip(), email, body.get("telefone") or "", body.get("documento") or ""),
        ).fetchone()
    return cliente_dict(row)


@router.get("/{cliente_id:int}/reservas", response_model=list[Reserva])
def reservas_do_cliente(cliente_id: int, conn: Connection = Depends(get_db)):
    if not conn.execute("SELECT 1 FROM cliente WHERE id = %s", (cliente_id,)).fetchone():
        raise erro(404, "Cliente não encontrado.")
    rows = conn.execute(
        "SELECT * FROM reserva WHERE cliente_id = %s ORDER BY inicio DESC, id DESC", (cliente_id,)
    )
    return [reserva_dict(r) for r in rows]
