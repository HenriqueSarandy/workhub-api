import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, Header
from fastapi.responses import JSONResponse

from ..database import agora, agora_iso, get_db
from ..errors import erro
from ..schemas import Reserva
from ..utils import (
    buscar_reserva,
    codigo_reserva,
    corpo,
    inteiro,
    norm,
    obrigatorios,
    parse_dt,
    periodo_sql,
    q,
    reserva_dict,
    transaction,
)

router = APIRouter(prefix="/reservas", tags=["Reservas"])


@router.get("", response_model=list[Reserva])
def listar_reservas(
    inicio: Optional[str] = None,
    fim: Optional[str] = None,
    status: Optional[str] = None,
    conn: sqlite3.Connection = Depends(get_db),
):
    filtro, params = periodo_sql(parse_dt(q(inicio)), parse_dt(q(fim)))
    sql = f"SELECT * FROM reservas WHERE 1 = 1{filtro}"
    if q(status):
        sql += " AND status = ?"
        params.append(q(status))
    sql += " ORDER BY ini_n DESC, id DESC"
    return [reserva_dict(r) for r in conn.execute(sql, params)]


@router.get("/{reserva_id:int}", response_model=Reserva)
def obter_reserva(reserva_id: int, conn: sqlite3.Connection = Depends(get_db)):
    row = buscar_reserva(conn, reserva_id)
    if not row:
        raise erro(404, "Reserva não encontrada.")
    return reserva_dict(row)


@router.patch("/{reserva_id:int}/cancelar", response_model=Reserva)
def cancelar_reserva(reserva_id: int, conn: sqlite3.Connection = Depends(get_db)):
    with transaction(conn):
        row = buscar_reserva(conn, reserva_id)
        if not row:
            raise erro(404, "Reserva não encontrada.")
        if row["status"] == "CANCELADA":
            raise erro(409, "Esta reserva já está cancelada.")
        if row["status"] == "REALIZADA":
            raise erro(409, "Reservas realizadas não podem ser canceladas.")
        conn.execute(
            "UPDATE reservas SET status = 'CANCELADA', cancelado_em = ? WHERE id = ?",
            (agora_iso(), reserva_id),
        )
        row = buscar_reserva(conn, reserva_id)
    return reserva_dict(row)


@router.post("", response_model=Reserva, status_code=201)
def criar_reserva(
    body: Any = Body(default=None),
    idempotency_key: Optional[str] = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
):
    body = corpo(body)
    chave = idempotency_key or body.get("idempotency_key")
    with transaction(conn):
        # 1) Repetição de uma chave já usada: devolve a reserva original (200).
        if chave:
            ja = conn.execute(
                "SELECT r.* FROM idempotency i JOIN reservas r ON r.id = i.reserva_id WHERE i.chave = ?",
                (str(chave),),
            ).fetchone()
            if ja:
                return JSONResponse(reserva_dict(ja), status_code=200)

        # 2) Campos obrigatórios
        obrigatorios(body, ["cliente_id", "sala_id", "inicio", "fim", "participantes"])

        # 3-5) Cliente e sala
        cliente_id = inteiro(body["cliente_id"])
        if cliente_id is None or not conn.execute("SELECT 1 FROM clientes WHERE id = ?", (cliente_id,)).fetchone():
            raise erro(404, "Cliente não encontrado.")
        sala_id = inteiro(body["sala_id"])
        sala = conn.execute("SELECT * FROM salas WHERE id = ?", (sala_id,)).fetchone() if sala_id is not None else None
        if not sala:
            raise erro(404, "Sala não encontrada.")
        if sala["situacao"] != "DISPONIVEL":
            raise erro(409, "A sala está temporariamente indisponível.")

        # 6-8) Datas
        ini, fi = parse_dt(body["inicio"]), parse_dt(body["fim"])
        if not ini or not fi:
            raise erro(422, "Datas inválidas. Utilize o formato ISO 8601.")
        if fi <= ini:
            raise erro(422, "O horário final deve ser posterior ao horário inicial.")
        if ini < agora():
            raise erro(422, "Não é possível reservar um horário no passado.")

        # 9-10) Participantes
        participantes = inteiro(body["participantes"])
        if participantes is None or participantes < 1:
            raise erro(422, "Informe ao menos 1 participante.")
        if participantes > sala["capacidade"]:
            raise erro(422, f"A sala comporta no máximo {sala['capacidade']} pessoas.")

        # 11) Conflito com reserva ativa (não cancelada) no mesmo período
        conflito = conn.execute(
            "SELECT 1 FROM reservas WHERE sala_id = ? AND status != 'CANCELADA' AND ini_n < ? AND ? < fim_n",
            (sala["id"], norm(fi), norm(ini)),
        ).fetchone()
        if conflito:
            raise erro(
                409, "Conflito de horário: já existe uma reserva ativa para esta sala no período solicitado."
            )

        cur = conn.execute(
            "INSERT INTO reservas (cliente_id, sala_id, inicio, fim, ini_n, fim_n, participantes, status, criado_em)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'AGENDADA', ?)",
            (cliente_id, sala["id"], body["inicio"], body["fim"], norm(ini), norm(fi), participantes, agora_iso()),
        )
        novo_id = cur.lastrowid
        conn.execute("UPDATE reservas SET codigo = ? WHERE id = ?", (codigo_reserva(novo_id), novo_id))
        if chave:
            conn.execute("INSERT OR REPLACE INTO idempotency (chave, reserva_id) VALUES (?, ?)", (str(chave), novo_id))
        row = buscar_reserva(conn, novo_id)
    return JSONResponse(reserva_dict(row), status_code=201)
