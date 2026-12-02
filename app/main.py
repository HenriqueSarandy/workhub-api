"""WorkHub API (FastAPI + SQLite).

O comportamento segue o mock do front (../workhub-front/js/mock-api.js):
mesmas rotas, mensagens, códigos HTTP, ordem de validação e ordenação.
"""
import math
import re
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from typing import Any, Optional

from fastapi import Body, Depends, FastAPI, Header, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .db import agora, agora_iso, get_db, init_db

ORIGENS = ["http://127.0.0.1:5500", "http://localhost:5500"]
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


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


# ----------------------------------------------------------------------
# Erros: sempre {"detail": "<texto>"} com detail como string
# ----------------------------------------------------------------------
@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code in (404, 405) and exc.detail in ("Not Found", "Method Not Allowed"):
        return JSONResponse(
            {"detail": f"Rota não encontrada: {request.method} {request.url.path}"}, status_code=404
        )
    return JSONResponse({"detail": str(exc.detail)}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, __: RequestValidationError):
    return JSONResponse({"detail": "Dados inválidos. Verifique os campos informados."}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error_handler(_: Request, __: Exception):
    return JSONResponse({"detail": "Erro interno no servidor."}, status_code=500)


# ----------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------
@contextmanager
def transaction(conn: sqlite3.Connection):
    """BEGIN IMMEDIATE trava a escrita: checagem de conflito + INSERT ficam atômicos."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def erro(status: int, detail: str) -> HTTPException:
    return HTTPException(status_code=status, detail=detail)


def corpo(body: Any) -> dict:
    if not isinstance(body, dict):
        raise erro(422, "Corpo da requisição inválido.")
    return body


def vazio(v: Any) -> bool:
    return v is None or str(v).strip() == ""


def obrigatorios(body: dict, campos: list[str]) -> None:
    faltando = [c for c in campos if vazio(body.get(c))]
    if faltando:
        raise erro(422, f"Campos obrigatórios ausentes: {', '.join(faltando)}.")


def numero(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        x = float(v)
    elif isinstance(v, str):
        try:
            x = float(v.strip())
        except ValueError:
            return None
    else:
        return None
    return x if math.isfinite(x) else None


def inteiro(v: Any) -> Optional[int]:
    x = numero(v)
    return int(x) if x is not None and x.is_integer() else None


def parse_dt(v: Any) -> Optional[datetime]:
    """Aceita ISO 8601; devolve datetime sem fuso (horário local)."""
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        d = datetime.fromisoformat(v.strip())
    except ValueError:
        return None
    if d.tzinfo is not None:
        d = d.astimezone().replace(tzinfo=None)
    return d


def norm(d: datetime) -> str:
    return d.replace(microsecond=0).isoformat()


def q(valor: Optional[str]) -> Optional[str]:
    """Query param vazio é tratado como ausente."""
    return valor if valor not in (None, "") else None


def periodo_sql(inicio: Optional[datetime], fim: Optional[datetime], alias: str = "") -> tuple[str, list]:
    """Reserva entra se fim_reserva > inicio e inicio_reserva < fim (cada limite só se informado)."""
    p = f"{alias}." if alias else ""
    sql, params = "", []
    if inicio:
        sql += f" AND {p}fim_n > ?"
        params.append(norm(inicio))
    if fim:
        sql += f" AND {p}ini_n < ?"
        params.append(norm(fim))
    return sql, params


def unidade_dict(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "nome": r["nome"], "endereco": r["endereco"], "cidade": r["cidade"]}


def sala_dict(r: sqlite3.Row) -> dict:
    return {
        "id": r["id"],
        "unidade_id": r["unidade_id"],
        "nome": r["nome"],
        "capacidade": r["capacidade"],
        "situacao": r["situacao"],
        "descricao": r["descricao"],
    }


def cliente_dict(r: sqlite3.Row) -> dict:
    return {
        "id": r["id"],
        "nome": r["nome"],
        "email": r["email"],
        "telefone": r["telefone"],
        "documento": r["documento"],
    }


def reserva_dict(r: sqlite3.Row) -> dict:
    return {
        "id": r["id"],
        "codigo": r["codigo"],
        "cliente_id": r["cliente_id"],
        "sala_id": r["sala_id"],
        "inicio": r["inicio"],
        "fim": r["fim"],
        "participantes": r["participantes"],
        "status": r["status"],
        "criado_em": r["criado_em"],
        "cancelado_em": r["cancelado_em"],
    }


def codigo_reserva(id_: int) -> str:
    # Mesma fórmula do mock: 'CH-' + String(100000 + id * 7919).slice(-6)
    return "CH-" + str(100000 + id_ * 7919)[-6:]


def buscar_reserva(conn: sqlite3.Connection, id_: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM reservas WHERE id = ?", (id_,)).fetchone()


# ----------------------------------------------------------------------
# Unidades
# ----------------------------------------------------------------------
@app.get("/unidades")
def listar_unidades(conn: sqlite3.Connection = Depends(get_db)):
    return [unidade_dict(r) for r in conn.execute("SELECT * FROM unidades ORDER BY id")]


@app.post("/unidades", status_code=201)
def criar_unidade(body: Any = Body(default=None), conn: sqlite3.Connection = Depends(get_db)):
    body = corpo(body)
    obrigatorios(body, ["nome", "endereco", "cidade"])
    nome = str(body["nome"]).strip()
    with transaction(conn):
        if conn.execute("SELECT 1 FROM unidades WHERE nome_lower = ?", (nome.lower(),)).fetchone():
            raise erro(409, "Já existe uma unidade com este nome.")
        cur = conn.execute(
            "INSERT INTO unidades (nome, nome_lower, endereco, cidade) VALUES (?, ?, ?, ?)",
            (nome, nome.lower(), str(body["endereco"]).strip(), str(body["cidade"]).strip()),
        )
        row = conn.execute("SELECT * FROM unidades WHERE id = ?", (cur.lastrowid,)).fetchone()
    return unidade_dict(row)


# ----------------------------------------------------------------------
# Salas
# ----------------------------------------------------------------------
@app.get("/salas")
def listar_salas(conn: sqlite3.Connection = Depends(get_db)):
    return [sala_dict(r) for r in conn.execute("SELECT * FROM salas ORDER BY id")]


@app.post("/salas", status_code=201)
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


@app.get("/salas/disponiveis")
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


@app.get("/salas/{sala_id:int}/reservas")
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


# ----------------------------------------------------------------------
# Clientes
# ----------------------------------------------------------------------
@app.get("/clientes")
def listar_clientes(conn: sqlite3.Connection = Depends(get_db)):
    return [cliente_dict(r) for r in conn.execute("SELECT * FROM clientes ORDER BY id")]


@app.get("/clientes/{cliente_id:int}/reservas")
def reservas_do_cliente(cliente_id: int, conn: sqlite3.Connection = Depends(get_db)):
    if not conn.execute("SELECT 1 FROM clientes WHERE id = ?", (cliente_id,)).fetchone():
        raise erro(404, "Cliente não encontrado.")
    rows = conn.execute(
        "SELECT * FROM reservas WHERE cliente_id = ? ORDER BY ini_n DESC, id DESC", (cliente_id,)
    )
    return [reserva_dict(r) for r in rows]


@app.post("/clientes", status_code=201)
def criar_cliente(body: Any = Body(default=None), conn: sqlite3.Connection = Depends(get_db)):
    body = corpo(body)
    obrigatorios(body, ["nome", "email"])
    email = str(body["email"]).strip().lower()
    if not EMAIL_RE.match(email):
        raise erro(422, "E-mail inválido.")
    with transaction(conn):
        if conn.execute("SELECT 1 FROM clientes WHERE email = ?", (email,)).fetchone():
            raise erro(409, "Já existe um cliente com este e-mail.")
        cur = conn.execute(
            "INSERT INTO clientes (nome, email, telefone, documento) VALUES (?, ?, ?, ?)",
            (str(body["nome"]).strip(), email, body.get("telefone") or "", body.get("documento") or ""),
        )
        row = conn.execute("SELECT * FROM clientes WHERE id = ?", (cur.lastrowid,)).fetchone()
    return cliente_dict(row)


# ----------------------------------------------------------------------
# Reservas
# ----------------------------------------------------------------------
@app.get("/reservas")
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


@app.get("/reservas/{reserva_id:int}")
def obter_reserva(reserva_id: int, conn: sqlite3.Connection = Depends(get_db)):
    row = buscar_reserva(conn, reserva_id)
    if not row:
        raise erro(404, "Reserva não encontrada.")
    return reserva_dict(row)


@app.patch("/reservas/{reserva_id:int}/cancelar")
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


@app.post("/reservas")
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


# ----------------------------------------------------------------------
# Relatórios
# ----------------------------------------------------------------------
@app.get("/relatorios/reservas")
def relatorio_reservas(
    inicio: Optional[str] = None,
    fim: Optional[str] = None,
    conn: sqlite3.Connection = Depends(get_db),
):
    filtro, params = periodo_sql(parse_dt(q(inicio)), parse_dt(q(fim)))
    reservas = conn.execute(f"SELECT * FROM reservas WHERE 1 = 1{filtro}", params).fetchall()
    salas = conn.execute(
        "SELECT s.id, s.nome, u.nome AS unidade_nome FROM salas s LEFT JOIN unidades u ON u.id = s.unidade_id"
        " ORDER BY s.id"
    ).fetchall()
    linhas = []
    for s in salas:
        rs = [r for r in reservas if r["sala_id"] == s["id"]]
        ativas = [r for r in rs if r["status"] != "CANCELADA"]
        horas = sum(
            (datetime.fromisoformat(r["fim_n"]) - datetime.fromisoformat(r["ini_n"])).total_seconds() / 3600
            for r in ativas
        )
        linhas.append(
            {
                "sala_id": s["id"],
                "sala_nome": s["nome"],
                "unidade_nome": s["unidade_nome"] or "—",
                "total_reservas": len(ativas),
                "agendadas": sum(1 for r in rs if r["status"] == "AGENDADA"),
                "realizadas": sum(1 for r in rs if r["status"] == "REALIZADA"),
                "canceladas": sum(1 for r in rs if r["status"] == "CANCELADA"),
                "horas_reservadas": math.floor(horas * 10 + 0.5) / 10,
            }
        )
    linhas.sort(key=lambda l: -l["total_reservas"])
    return linhas
