"""Popula o banco com as mesmas unidades, salas e clientes do mock do front (js/mock-data.js).

Uso (na pasta workhub-api, com o .venv ativo):
    python seed.py

Pode ser executado várias vezes: registros que já existem (mesmo id) são ignorados.
"""
from app.database import connect, db_path, init_db

UNIDADES = [
    (1, "CINEHUB Paulista", "Av. Paulista, 1578", "São Paulo — SP"),
    (2, "CINEHUB Leblon", "Av. Ataulfo de Paiva, 1100", "Rio de Janeiro — RJ"),
    (3, "CINEHUB Savassi", "Rua Pernambuco, 1000", "Belo Horizonte — MG"),
]

SALAS = [
    (1, 1, "Sala Imperial", 20, "DISPONIVEL", 'Mesa em mogno, iluminação de palco e tela 4K de 120".'),
    (2, 1, "Sala Noir", 8, "DISPONIVEL", "Ambiente intimista em couro preto para decisões estratégicas."),
    (3, 2, "Sala Première", 30, "DISPONIVEL", "Auditório com poltronas de cinema e projeção laser."),
    (4, 2, "Sala Oscar", 12, "DISPONIVEL", "Painéis em bordô, acústica premium e vista panorâmica."),
    (5, 3, "Sala Cannes", 16, "DISPONIVEL", "Inspirada na Riviera, com lounge e café exclusivo."),
    (6, 3, "Sala Lumière", 6, "INDISPONIVEL", "Estúdio para pitches e gravações. Em manutenção."),
]

CLIENTES = [
    (1, "Helena Duarte", "helena@aurorafilmes.com.br", "(11) 98877-1020", "12.345.678/0001-90"),
    (2, "Rafael Monteiro", "rafael@monteiroadv.com.br", "(21) 99654-3321", "23.456.789/0001-01"),
    (3, "Marina Castilho", "marina@castilho.design", "(31) 98123-4455", "34.567.890/0001-12"),
    (4, "Bruno Albuquerque", "bruno@vertice.capital", "(11) 97700-8899", "45.678.901/0001-23"),
    (5, "Juliana Prates", "juliana@pratesmedia.com", "(21) 98012-6677", "56.789.012/0001-34"),
    (6, "Eduardo Lacerda", "eduardo@lacerdatech.io", "(31) 99345-1188", "67.890.123/0001-45"),
]


def main() -> None:
    init_db()  # garante que as tabelas existem
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        novos = {}
        for tabela, sql, linhas in (
            ("unidade", "INSERT OR IGNORE INTO unidade (id, nome, endereco, cidade) VALUES (?, ?, ?, ?)", UNIDADES),
            (
                "sala",
                "INSERT OR IGNORE INTO sala (id, unidade_id, nome, capacidade, situacao, descricao)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                SALAS,
            ),
            (
                "cliente",
                "INSERT OR IGNORE INTO cliente (id, nome, email, telefone, documento) VALUES (?, ?, ?, ?, ?)",
                CLIENTES,
            ),
        ):
            novos[tabela] = sum(conn.execute(sql, linha).rowcount for linha in linhas)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    print(f"Banco: {db_path()}")
    for tabela, qtd in novos.items():
        print(f"  {tabela}: {qtd} inserido(s)")


if __name__ == "__main__":
    main()
