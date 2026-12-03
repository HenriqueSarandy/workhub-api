"""Funções auxiliares compartilhadas pelos routers."""
import math
from datetime import datetime
from typing import Any, Optional

from psycopg import Connection

from .errors import erro


def transaction(conn: Connection):
    """Abre uma transação (COMMIT ao sair, ROLLBACK se der erro). Combine com SELECT ... FOR UPDATE
    para que checagem de conflito + INSERT fiquem atômicos."""
    return conn.transaction()


# ---------------- Validação de entrada ----------------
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


def q(valor: Optional[str]) -> Optional[str]:
    """Query param vazio é tratado como ausente."""
    return valor if valor not in (None, "") else None


# ---------------- Datas (sempre sem fuso, horário local) ----------------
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


def norm(d: datetime) -> datetime:
    """Datas vão para o banco (TIMESTAMP sem fuso) sem microssegundos."""
    return d.replace(microsecond=0)


def iso(d: Optional[datetime]) -> Optional[str]:
    """TIMESTAMP do banco -> texto ISO da API (YYYY-MM-DDTHH:MM:SS)."""
    return d.replace(microsecond=0).isoformat() if d else None


def periodo_sql(inicio: Optional[datetime], fim: Optional[datetime]) -> tuple[str, list]:
    """Reserva entra se fim_reserva > inicio e inicio_reserva < fim (cada limite só se informado)."""
    sql, params = "", []
    if inicio:
        sql += " AND fim > %s"
        params.append(norm(inicio))
    if fim:
        sql += " AND inicio < %s"
        params.append(norm(fim))
    return sql, params


# ---------------- Linhas do banco -> dicionários da API ----------------
def unidade_dict(r: dict) -> dict:
    return {"id": r["id"], "nome": r["nome"], "endereco": r["endereco"], "cidade": r["cidade"]}


def sala_dict(r: dict) -> dict:
    return {
        "id": r["id"],
        "unidade_id": r["unidade_id"],
        "nome": r["nome"],
        "capacidade": r["capacidade"],
        "situacao": r["situacao"],
        "descricao": r["descricao"],
    }


def cliente_dict(r: dict) -> dict:
    return {
        "id": r["id"],
        "nome": r["nome"],
        "email": r["email"],
        "telefone": r["telefone"],
        "documento": r["documento"],
    }


def reserva_dict(r: dict) -> dict:
    return {
        "id": r["id"],
        "codigo": r["codigo"],
        "cliente_id": r["cliente_id"],
        "sala_id": r["sala_id"],
        "inicio": iso(r["inicio"]),
        "fim": iso(r["fim"]),
        "participantes": r["participantes"],
        "status": r["status"],
        "criado_em": iso(r["criado_em"]),
        "cancelado_em": iso(r["cancelado_em"]),
    }


def codigo_reserva(id_: int) -> str:
    # Mesma fórmula do mock: 'CH-' + String(100000 + id * 7919).slice(-6)
    return "CH-" + str(100000 + id_ * 7919)[-6:]


def buscar_reserva(conn: Connection, id_: int) -> Optional[dict]:
    return conn.execute("SELECT * FROM reserva WHERE id = %s", (id_,)).fetchone()
