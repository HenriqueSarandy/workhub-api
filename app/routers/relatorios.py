import math
from typing import Optional

from fastapi import APIRouter, Depends
from psycopg import Connection

from ..database import get_db
from ..schemas import RelatorioLinha
from ..utils import norm, parse_dt, q

router = APIRouter(prefix="/relatorios", tags=["Relatórios"])


@router.get("/reservas", response_model=list[RelatorioLinha])
def relatorio_reservas(
    inicio: Optional[str] = None,
    fim: Optional[str] = None,
    conn: Connection = Depends(get_db),
):
    # O filtro de período fica na condição do LEFT JOIN (e não no WHERE), para que salas
    # sem reservas no período continuem aparecendo, com zeros.
    juncao, params = "", []
    ini, fi = parse_dt(q(inicio)), parse_dt(q(fim))
    if ini:
        juncao += " AND r.fim > %s"
        params.append(norm(ini))
    if fi:
        juncao += " AND r.inicio < %s"
        params.append(norm(fi))

    rows = conn.execute(
        f"""
        SELECT s.id AS sala_id,
               s.nome AS sala_nome,
               COALESCE(u.nome, '—') AS unidade_nome,
               COUNT(CASE WHEN r.status != 'CANCELADA' THEN 1 END) AS total_reservas,
               COUNT(CASE WHEN r.status = 'AGENDADA' THEN 1 END) AS agendadas,
               COUNT(CASE WHEN r.status = 'REALIZADA' THEN 1 END) AS realizadas,
               COUNT(CASE WHEN r.status = 'CANCELADA' THEN 1 END) AS canceladas,
               COALESCE(SUM(CASE WHEN r.status != 'CANCELADA'
                                 THEN EXTRACT(EPOCH FROM (r.fim - r.inicio)) END), 0) AS segundos
        FROM sala s
        LEFT JOIN unidade u ON u.id = s.unidade_id
        LEFT JOIN reserva r ON r.sala_id = s.id{juncao}
        GROUP BY s.id, u.nome
        ORDER BY total_reservas DESC, s.id
        """,
        params,
    )
    return [
        {
            "sala_id": r["sala_id"],
            "sala_nome": r["sala_nome"],
            "unidade_nome": r["unidade_nome"],
            "total_reservas": r["total_reservas"],
            "agendadas": r["agendadas"],
            "realizadas": r["realizadas"],
            "canceladas": r["canceladas"],
            # Mesmo arredondamento do mock: Math.round(horas * 10) / 10.
            "horas_reservadas": math.floor(float(r["segundos"]) / 3600 * 10 + 0.5) / 10,
        }
        for r in rows
    ]
