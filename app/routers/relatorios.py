import math
import sqlite3
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends

from ..database import get_db
from ..schemas import RelatorioLinha
from ..utils import parse_dt, periodo_sql, q

router = APIRouter(prefix="/relatorios", tags=["Relatórios"])


@router.get("/reservas", response_model=list[RelatorioLinha])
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
