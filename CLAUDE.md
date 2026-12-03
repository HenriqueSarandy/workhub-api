# WorkHub API

Back-end do sistema de reservas de salas da WorkHub (front-end: pasta irmã `../workhub-front`, projeto "CINEHUB").

## Stack

- Python 3.11+ · FastAPI · PostgreSQL (Neon) via psycopg 3 + psycopg_pool
- Roda em `http://localhost:8000`
- Idioma do domínio: português (rotas, campos, mensagens de erro e status ficam em português, exatamente como abaixo).

## Regra principal

**O arquivo `../workhub-front/js/mock-api.js` é a referência de comportamento. A API real deve se comportar igual** (mesmas rotas, campos, códigos HTTP, mensagens, ordem de validação e ordenação das listas). Em caso de dúvida, leia o mock. Nunca altere o `workhub-front` a partir deste projeto; se o contrato precisar mudar, avise o usuário.

Os testes de integração do front (`../workhub-front/js/tests.js`, página `testes.html`, 20 cenários) também rodam contra esta API com `?api=real`.

## Regras de negócio da atividade

> Deduzidas do `mock-api.js` e do README do front. O texto original das regras ainda não foi colado aqui: quando for, ele prevalece sobre esta seção.

- **Unidade**: nome, endereço e cidade obrigatórios. Nome único (sem diferenciar maiúsculas/minúsculas).
- **Sala**: pertence a uma unidade; tem nome, capacidade (inteiro ≥ 1) e situação `DISPONIVEL` ou `INDISPONIVEL`.
- **Cliente**: nome e e-mail obrigatórios. E-mail válido e único (sem diferenciar maiúsculas/minúsculas, gravado em minúsculas).
- **Reserva**: liga cliente + sala + intervalo `[inicio, fim)` + número de participantes. Status: `AGENDADA`, `REALIZADA` ou `CANCELADA`.
  - `fim` deve ser posterior a `inicio`.
  - Não pode começar no passado.
  - Participantes ≥ 1 e ≤ capacidade da sala.
  - Sala `INDISPONIVEL` não aceita reservas.
  - **Sem sobreposição**: duas reservas não canceladas na mesma sala não podem se sobrepor. Sobreposição é `inicio_a < fim_b E inicio_b < fim_a`, então horários que apenas encostam (uma termina às 12:00, outra começa às 12:00) são permitidos.
  - Reserva `CANCELADA` libera o horário para novas reservas.
- **Cancelamento**: só reservas `AGENDADA`. `CANCELADA` e `REALIZADA` retornam 409.
- **Status automático**: toda `AGENDADA` cujo `fim` já passou vira `REALIZADA` (o mock faz isso a cada requisição; a API pode fazer o mesmo ao ler/gravar ou calcular na consulta, desde que o resultado seja igual).
- **Idempotência**: `POST /reservas` com a mesma `Idempotency-Key` não duplica a reserva.
- **Concorrência**: duas requisições simultâneas para o mesmo horário → só uma é confirmada, a outra recebe 409. A checagem de conflito e o INSERT devem ser atômicos (transação + `SELECT ... FOR UPDATE` na sala, com a exclusion constraint `btree_gist` como garantia final).
- **Horário de funcionamento** (08:00–22:00, blocos de 30 min) existe só no front (`config.js`). O mock **não** valida isso, então a API também não deve validar, a menos que o usuário decida o contrário.

## Contrato da API

### Convenções gerais

- JSON em UTF-8. IDs são inteiros. Respostas de criação: **201** com o objeto criado. Demais sucessos: **200**.
- **Erros**: sempre `{"detail": "mensagem em português"}` com `detail` como **string**. O FastAPI devolve por padrão uma lista em erros de validação do Pydantic, então é preciso registrar handlers (`RequestValidationError`, `HTTPException`) para converter tudo para string. Códigos usados: 404, 409, 422.
- Rota inexistente: 404 `{"detail": "Rota não encontrada: <MÉTODO> <caminho>"}`.
- **Datas**: `2026-12-10T14:00:00` (ISO 8601, **sem fuso e sem `Z`**, sem milissegundos). Trate como horário local "ingênuo" (naive) em tudo: entrada, saída, comparação com "agora" e `criado_em`/`cancelado_em`. Não converta para UTC.
- **CORS**: permitir as origens `http://127.0.0.1:5500` e `http://localhost:5500` (mais as de `CORS_ORIGINS`), todos os métodos e todos os headers (inclui `Idempotency-Key`).
- Listagens retornam um array JSON puro (o front também aceita `{items: []}`, mas use array).
- Query params vazios devem ser tratados como ausentes.

### Objetos

```json
// Unidade
{ "id": 1, "nome": "...", "endereco": "...", "cidade": "..." }

// Sala
{ "id": 1, "unidade_id": 1, "nome": "...", "capacidade": 8,
  "situacao": "DISPONIVEL", "descricao": "" }

// Cliente
{ "id": 1, "nome": "...", "email": "a@b.com", "telefone": "", "documento": "" }

// Reserva
{ "id": 10, "codigo": "CH-079190", "cliente_id": 1, "sala_id": 2,
  "inicio": "2026-12-10T14:00:00", "fim": "2026-12-10T16:00:00",
  "participantes": 6, "status": "AGENDADA",
  "criado_em": "2026-12-01T09:30:00", "cancelado_em": null }

// Linha do relatório
{ "sala_id": 2, "sala_nome": "...", "unidade_nome": "...",
  "total_reservas": 3, "agendadas": 2, "realizadas": 1, "canceladas": 1,
  "horas_reservadas": 5.5 }
```

- `codigo` da reserva: formato `CH-` + 6 dígitos. O mock usa `'CH-' + String(100000 + id * 7919).slice(-6)`; use a mesma fórmula.
- `situacao` da sala: `DISPONIVEL` ou `INDISPONIVEL` (maiúsculas, sem acento).
- `status` da reserva: `AGENDADA`, `REALIZADA`, `CANCELADA`.

### Rotas

| Método | Rota | Entrada | Sucesso | Erros |
|---|---|---|---|---|
| GET | `/unidades` | n/d | 200 lista | n/d |
| POST | `/unidades` | `nome`, `endereco`, `cidade` (todos obrigatórios) | 201 unidade | 422 `Campos obrigatórios ausentes: <lista separada por vírgula>.` · 409 `Já existe uma unidade com este nome.` |
| GET | `/salas` | n/d | 200 lista | n/d |
| POST | `/salas` | `unidade_id`, `nome`, `capacidade` obrigatórios; `situacao` (padrão `DISPONIVEL`; qualquer valor diferente de `INDISPONIVEL` vira `DISPONIVEL`); `descricao` (padrão `""`) | 201 sala | 422 campos obrigatórios · 404 `Unidade não encontrada.` · 422 `A capacidade deve ser um número inteiro maior que zero.` |
| GET | `/salas/disponiveis` | query `inicio`, `fim` (obrigatórios), `participantes`, `unidade_id` (opcionais) | 200 lista de salas | 422 `Informe os parâmetros "inicio" e "fim" no formato ISO 8601.` · 422 `O horário final deve ser posterior ao horário inicial.` |
| GET | `/salas/{id}/reservas` | query `inicio`, `fim` (opcionais) | 200 reservas da sala, **ordenadas por `inicio` crescente** | 404 `Sala não encontrada.` |
| GET | `/clientes` | n/d | 200 lista | n/d |
| POST | `/clientes` | `nome`, `email` obrigatórios; `telefone`, `documento` (padrão `""`) | 201 cliente | 422 campos obrigatórios · 422 `E-mail inválido.` · 409 `Já existe um cliente com este e-mail.` |
| GET | `/clientes/{id}/reservas` | n/d | 200 reservas do cliente, **`inicio` decrescente** | 404 `Cliente não encontrado.` |
| GET | `/reservas` | query `inicio`, `fim`, `status` (todos opcionais) | 200 lista, **`inicio` decrescente** | n/d |
| GET | `/reservas/{id}` | n/d | 200 reserva | 404 `Reserva não encontrada.` |
| POST | `/reservas` | header `Idempotency-Key`; corpo `cliente_id`, `sala_id`, `inicio`, `fim`, `participantes` (todos obrigatórios) | 201 reserva (200 se for repetição de uma chave já usada) | ver ordem abaixo |
| PATCH | `/reservas/{id}/cancelar` | n/d | 200 reserva com `status: CANCELADA` e `cancelado_em` preenchido | 404 `Reserva não encontrada.` · 409 `Esta reserva já está cancelada.` · 409 `Reservas realizadas não podem ser canceladas.` |
| GET | `/relatorios/reservas` | query `inicio`, `fim` (opcionais) | 200 uma linha por sala (inclusive sem reservas), **`total_reservas` decrescente** | n/d |

### Detalhes que o mock define e a API deve repetir

- **Filtro por período** (`inicio`/`fim`) em `/reservas`, `/salas/{id}/reservas` e relatório: a reserva entra se `fim_reserva > inicio` e `inicio_reserva < fim`. Cada limite só vale se informado. Reservas canceladas **entram** nas listagens (o front filtra por status); só não contam como conflito.
- **`/salas/disponiveis`**: exclui salas `INDISPONIVEL`, salas com capacidade menor que `participantes` (se informado), salas de outra unidade (se `unidade_id` informado) e salas com reserva ativa (não cancelada) sobreposta ao intervalo.
- **Relatório**: `total_reservas` = reservas não canceladas; `agendadas`/`realizadas`/`canceladas` = contagem de cada status; `horas_reservadas` = soma das horas das reservas não canceladas, arredondada a 1 casa decimal; `unidade_nome` = `"—"` se a unidade não existir.
- **`POST /reservas`, ordem das validações** (a primeira que falhar responde):
  1. Se a `Idempotency-Key` (ou `idempotency_key` no corpo, como alternativa) já gerou uma reserva → **200** com essa reserva, sem validar mais nada.
  2. 422 `Campos obrigatórios ausentes: <lista>.` (`cliente_id`, `sala_id`, `inicio`, `fim`, `participantes`; valor vazio ou só espaços conta como ausente).
  3. 404 `Cliente não encontrado.`
  4. 404 `Sala não encontrada.`
  5. 409 `A sala está temporariamente indisponível.`
  6. 422 `Datas inválidas. Utilize o formato ISO 8601.`
  7. 422 `O horário final deve ser posterior ao horário inicial.`
  8. 422 `Não é possível reservar um horário no passado.`
  9. 422 `Informe ao menos 1 participante.` (não inteiro ou < 1)
  10. 422 `A sala comporta no máximo {capacidade} pessoas.`
  11. 409 `Conflito de horário: já existe uma reserva ativa para esta sala no período solicitado.`
  - Em caso de sucesso: `status: AGENDADA`, `criado_em` = agora, `cancelado_em: null`; guarde a chave de idempotência apontando para a reserva criada.
  - `inicio` e `fim` são gravados normalizados (`YYYY-MM-DDTHH:MM:SS`, sem fuso), (as colunas são `TIMESTAMP` sem fuso; a API devolve texto ISO). O front já envia esse formato, então a resposta é idêntica ao que ele mandou.
- IDs do caminho que não são números (ex.: `/reservas/abc`) caem em "rota não encontrada" (404) no mock, não em 422.

## Comandos

> Estrutura: `app/main.py` (instância `app`, CORS, registro dos routers), `app/database.py` (PostgreSQL: tabelas `unidade`, `sala`, `cliente`, `reserva` com CHECKs, UNIQUEs, chaves estrangeiras, índices e EXCLUSION CONSTRAINT anti-sobreposição; pool `psycopg_pool`, uma conexão por requisição; as tabelas são criadas ao subir a API), `seed.py --reset` apaga e recria os dados, `seed.py` (unidades, salas e clientes do `mock-data.js`), `app/schemas.py` (modelos de resposta), `app/errors.py` (tratador de erros `{"detail": "..."}`), `app/utils.py` (validação, datas, transação), `app/routers/` (um arquivo por assunto, incluindo `GET /health`), `tests/` (pytest), `requirements.txt`. O banco é o Postgres do Neon: `DATABASE_URL` (produção) e `TEST_DATABASE_URL` (branch dev, só para o pytest) ficam no `.env` (ignorado pelo Git; modelo em `.env.example`). Os testes recusam rodar se `TEST_DATABASE_URL` estiver vazio ou igual à `DATABASE_URL`.

Todos a partir da pasta `workhub-api`, no PowerShell:

```powershell
# 1) Ativar o ambiente virtual (uma vez por terminal)
.\.venv\Scripts\Activate.ps1

# 2) Instalar dependências
pip install -r requirements.txt

# 3a) Popular o banco com os dados do mock (opcional; pode repetir sem duplicar)
python seed.py

# 3b) Rodar a API em http://localhost:8000 (docs em /docs)
uvicorn app.main:app --reload --port 8000

# 4) Rodar os testes automatizados
pytest -v
```

Teste de integração pelo front: com a API rodando, sirva o front na porta 5500 (`python -m http.server 5500` dentro de `workhub-front`, ou Live Server) e abra `http://127.0.0.1:5500/testes.html?api=real`; clique em **Executar testes**. Os 20 cenários devem passar.

## Convenções do repositório

- `.venv`, `__pycache__`, `*.db` e `.env` são ignorados pelo Git. Nunca versionar o `.env` nem connection strings.
- Commits em português, curtos e no imperativo/presente (ex.: "Adiciona rota de reservas").
