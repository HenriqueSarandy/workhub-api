from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, Header
from fastapi.responses import JSONResponse
from psycopg import Connection
from psycopg.errors import ExclusionViolation, UniqueViolation

from ..database import MSG_CONFLITO, agora, get_db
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


def reserva_da_chave(conn: Connection, chave: Optional[str]) -> Optional[dict]:
    if not chave:
        return None
    return conn.execute("SELECT * FROM reserva WHERE idempotency_key = %s", (chave,)).fetchone()


@router.get("", response_model=list[Reserva])
def listar_reservas(
    inicio: Optional[str] = None,
    fim: Optional[str] = None,
    status: Optional[str] = None,
    conn: Connection = Depends(get_db),
):
    filtro, params = periodo_sql(parse_dt(q(inicio)), parse_dt(q(fim)))
    sql = f"SELECT * FROM reserva WHERE 1 = 1{filtro}"
    if q(status):
        sql += " AND status = %s"
        params.append(q(status))
    sql += " ORDER BY inicio DESC, id DESC"
    return [reserva_dict(r) for r in conn.execute(sql, params)]


@router.get("/{reserva_id:int}", response_model=Reserva)
def obter_reserva(reserva_id: int, conn: Connection = Depends(get_db)):
    row = buscar_reserva(conn, reserva_id)
    if not row:
        raise erro(404, "Reserva não encontrada.")
    return reserva_dict(row)


@router.patch("/{reserva_id:int}/cancelar", response_model=Reserva)
def cancelar_reserva(reserva_id: int, conn: Connection = Depends(get_db)):
    with transaction(conn):
        # FOR UPDATE: cancelamentos simultâneos da mesma reserva se enfileiram.
        row = conn.execute("SELECT * FROM reserva WHERE id = %s FOR UPDATE", (reserva_id,)).fetchone()
        if not row:
            raise erro(404, "Reserva não encontrada.")
        if row["status"] == "CANCELADA":
            raise erro(409, "Esta reserva já está cancelada.")
        if row["status"] == "REALIZADA":
            raise erro(409, "Reservas realizadas não podem ser canceladas.")
        conn.execute(
            "UPDATE reserva SET status = 'CANCELADA', cancelado_em = %s WHERE id = %s",
            (agora().replace(microsecond=0), reserva_id),
        )
        row = buscar_reserva(conn, reserva_id)
    return reserva_dict(row)


@router.post("", response_model=Reserva, status_code=201)
def criar_reserva(
    body: Any = Body(default=None),
    idempotency_key: Optional[str] = Header(default=None),
    conn: Connection = Depends(get_db),
):
    body = corpo(body)
    chave = idempotency_key or body.get("idempotency_key")
    chave = str(chave) if chave else None
    try:
        with transaction(conn):
            # 1) Repetição de uma chave já usada: devolve a reserva original (200).
            ja = reserva_da_chave(conn, chave)
            if ja:
                return JSONResponse(reserva_dict(ja), status_code=200)

            # 2) Campos obrigatórios
            obrigatorios(body, ["cliente_id", "sala_id", "inicio", "fim", "participantes"])

            # 3-5) Cliente e sala
            cliente_id = inteiro(body["cliente_id"])
            if cliente_id is None or not conn.execute("SELECT 1 FROM cliente WHERE id = %s", (cliente_id,)).fetchone():
                raise erro(404, "Cliente não encontrado.")
            sala_id = inteiro(body["sala_id"])
            # FOR UPDATE trava a linha da sala: reservas simultâneas da mesma sala passam uma de cada vez
            # por aqui, e cada uma já enxerga o que a anterior gravou.
            sala = (
                conn.execute("SELECT * FROM sala WHERE id = %s FOR UPDATE", (sala_id,)).fetchone()
                if sala_id is not None
                else None
            )
            if not sala:
                raise erro(404, "Sala não encontrada.")
            # Pode ter sido a requisição que acabamos de esperar na fila que gravou esta mesma chave.
            ja = reserva_da_chave(conn, chave)
            if ja:
                return JSONResponse(reserva_dict(ja), status_code=200)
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

            # 11) Conflito com reserva ativa (não cancelada) no mesmo período.
            # A exclusion constraint do banco faz a mesma checagem; esta existe para falhar cedo com a mensagem certa.
            conflito = conn.execute(
                "SELECT 1 FROM reserva WHERE sala_id = %s AND status <> 'CANCELADA' AND inicio < %s AND %s < fim",
                (sala["id"], norm(fi), norm(ini)),
            ).fetchone()
            if conflito:
                raise erro(409, MSG_CONFLITO)

            novo_id = conn.execute(
                "INSERT INTO reserva (cliente_id, sala_id, inicio, fim, participantes, status, idempotency_key, criado_em)"
                " VALUES (%s, %s, %s, %s, %s, 'AGENDADA', %s, %s) RETURNING id",
                (cliente_id, sala["id"], norm(ini), norm(fi), participantes, chave, norm(agora())),
            ).fetchone()["id"]
            conn.execute("UPDATE reserva SET codigo = %s WHERE id = %s", (codigo_reserva(novo_id), novo_id))
            row = buscar_reserva(conn, novo_id)
    except ExclusionViolation:
        # A exclusion constraint (23P01) recusou: sobreposição que escapou da checagem acima.
        raise erro(409, MSG_CONFLITO)
    except UniqueViolation as e:
        # UNIQUE da idempotency_key: a mesma chave foi gravada por outra requisição -> devolve a original (200).
        if "idempotency_key" in (e.diag.constraint_name or ""):
            ja = reserva_da_chave(conn, chave)
            if ja:
                return JSONResponse(reserva_dict(ja), status_code=200)
        raise
    return JSONResponse(reserva_dict(row), status_code=201)
