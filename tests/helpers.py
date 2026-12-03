"""Funções auxiliares dos testes."""
from app.database import connect


def envelhecer(reserva_id: int) -> None:
    """Move a reserva para o passado (2020), como se já tivesse acontecido."""
    conn = connect()
    try:
        conn.execute(
            "UPDATE reserva SET inicio = '2020-01-01 10:00', fim = '2020-01-01 12:00' WHERE id = %s", (reserva_id,)
        )
    finally:
        conn.close()
