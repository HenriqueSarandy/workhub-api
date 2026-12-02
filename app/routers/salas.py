import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, Body, Depends

from ..database import get_db
from ..errors import erro
from ..schemas import Reserva, Sala
from ..utils import (
    corpo,
    inteiro,
    norm,
    numero,
    obrigatorios,
    parse_dt,
    periodo_sql,
    q,
    reserva_dict,
    sala_dict,
    transaction,
)

router = APIRouter(prefix="/salas", tags=["Salas"])


@router.get("", response_model=list[Sala])
def listar_salas(conn: sqlite3.Connection = Depends(get_db)):
    return [sala_dict(r) for r in conn.execute("SELECT * FROM salas ORDER BY id")]


@router.post("", status_code=201, response_model=Sala)
def criar_sala(body: Any = Body(default=None), conn: sqlite3.Connection = Depends(get_db)):
    body = corpo(body)
    obrigatorios(body, ["unidade_id", "nome", "capacidade"])
    with transaction(conn):
        unidade_id = inteiro(body["unidade_id"])
        if unidade_id is None or not conn.execute("SELECT 1 FROM unidades WHERE id = ?", (unidade_id,)).fetchone():
            raise erro(404, "Unidade não encontrada.")
        capacidade = inteiro(body["capacidade"])
        if capacidade is None or capacidade < 1:
            raise erro(422, "A capacidade deve ser um número inteiro maior que zero.")
        situacao = "INDISPONIVEL" if body.get("situacao") == "INDISPONIVEL" else "DISPONIVEL"
        cur = conn.execute(
            "INSERT INTO salas (unidade_id, nome, capacidade, situacao, descricao) VALUES (?, ?, ?, ?, ?)",
            (unidade_id, str(body["nome"]).strip(), capacidade, situacao, body.get("descricao") or ""),
        )
        row = conn.execute("SELECT * FROM salas WHERE id = ?", (cur.lastrowid,)).fetchone()
    return sala_dict(row)


# Atenção: "/disponiveis" precisa ser declarada antes de rotas com parâmetro de caminho em "/salas".
@router.get("/disponiveis", response_model=list[Sala])
def salas_disponiveis(
    inicio: Optional[str] = None,
    fim: Optional[str] = None,
    participantes: Optional[str] = None,
    unidade_id: Optional[str] = None,
    conn: sqlite3.Connection = Depends(get_db),
):
    ini, fi = parse_dt(q(inicio)), parse_dt(q(fim))
    if not ini or not fi:
        raise erro(422, 'Informe os parâmetros "inicio" e "fim" no formato ISO 8601.')
    if fi <= ini:
        raise erro(422, "O horário final deve ser posterior ao horário inicial.")
    qtd = numero(q(participantes)) or 0
    sql = "SELECT s.* FROM salas s WHERE s.situacao = 'DISPONIVEL'"
    params: list = []
    if q(unidade_id):
        sql += " AND CAST(s.unidade_id AS TEXT) = ?"
        params.append(q(unidade_id))
    if qtd:
        sql += " AND s.capacidade >= ?"
        params.append(qtd)
    sql += (
        " AND NOT EXISTS (SELECT 1 FROM reservas r WHERE r.sala_id = s.id AND r.status != 'CANCELADA'"
        " AND r.ini_n < ? AND ? < r.fim_n) ORDER BY s.id"
    )
    params += [norm(fi), norm(ini)]
    return [sala_dict(r) for r in conn.execute(sql, params)]


@router.get("/{sala_id:int}/reservas", response_model=list[Reserva])
def reservas_da_sala(
    sala_id: int,
    inicio: Optional[str] = None,
    fim: Optional[str] = None,
    conn: sqlite3.Connection = Depends(get_db),
):
    if not conn.execute("SELECT 1 FROM salas WHERE id = ?", (sala_id,)).fetchone():
        raise erro(404, "Sala não encontrada.")
    filtro, params = periodo_sql(parse_dt(q(inicio)), parse_dt(q(fim)))
    rows = conn.execute(
        f"SELECT * FROM reservas WHERE sala_id = ?{filtro} ORDER BY ini_n ASC, id ASC", [sala_id, *params]
    )
    return [reserva_dict(r) for r in rows]
