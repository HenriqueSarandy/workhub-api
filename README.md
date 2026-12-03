# WorkHub API

API REST do sistema de reservas de salas de reunião da **WorkHub**. Permite cadastrar unidades, salas e clientes, reservar salas sem conflito de horário, cancelar reservas, consultar salas disponíveis e gerar um relatório de ocupação.

- **Stack:** Python 3.11+, FastAPI e PostgreSQL (hospedado no [Neon](https://neon.com)), acessado com `psycopg` 3 e `psycopg_pool`.
- **Front-end:** [workhub-front](https://github.com/HenriqueSarandy/workhub-front), que também funciona como suíte de testes de integração (`testes.html?api=real`).
- **Idioma do domínio:** português. Rotas, campos, mensagens de erro e status.
- **Documentação interativa:** com a API rodando, abra <http://localhost:8000/docs>.

## Como instalar e rodar (Windows)

Pré-requisito: [Python 3.11 ou superior](https://www.python.org/downloads/) instalado (marque **Add python.exe to PATH** no instalador). Todos os comandos são no **PowerShell**.

**1. Baixe o projeto e entre na pasta**

```powershell
git clone https://github.com/HenriqueSarandy/workhub-api.git
cd workhub-api
```

**2. Crie e ative o ambiente virtual**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Se o PowerShell bloquear o script de ativação, libere uma vez com `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` e repita o comando.

**3. Instale as dependências**

```powershell
pip install -r requirements.txt
```

**4. Configure o banco (arquivo `.env`)**

Copie `.env.example` para `.env` e preencha as connection strings do Neon (o `.env` é ignorado pelo Git, nunca o envie ao GitHub):

```
DATABASE_URL=postgresql://...        # banco usado pela API
TEST_DATABASE_URL=postgresql://...   # banco SEPARADO (branch dev), usado só pelo pytest
```

**5. (Opcional) Popule o banco com dados de exemplo**

```powershell
python seed.py
```

Cria 3 unidades, 6 salas e 6 clientes, os mesmos do mock do front. Pode ser repetido sem duplicar nada. Para **apagar tudo** (inclusive reservas) e recriar os dados de exemplo: `python seed.py --reset`.

**6. Rode a API**

```powershell
uvicorn app.main:app --reload --port 8000
```

A API fica em <http://localhost:8000>. As tabelas, índices e a exclusion constraint são criados automaticamente ao subir (a extensão `btree_gist` também).

**7. Teste se está no ar**

```powershell
Invoke-RestMethod http://localhost:8000/health
```

### Front-end servido pela própria API

Se a pasta do front (`workhub-front`) estiver ao lado da pasta da API, a API já entrega o site. Com ela rodando, abra:

- <http://localhost:8000/> — redireciona para o site já no modo "API real" (`?api=real`, que o navegador guarda);
- <http://localhost:8000/app/testes.html> — os 20 testes de integração;
- `/app/reservar.html` e `/app/admin.html` — reserva e painel.

Não precisa de Live Server nem de CORS, porque o site e a API ficam na mesma origem. Arquivos ocultos da pasta (`.git`, `.env`) nunca são entregues. Para usar outra pasta, defina `WORKHUB_FRONT`. Se a pasta não existir, a API sobe normalmente, sem o site.

### Usando o front com Live Server (alternativa)

1. Abra a pasta `workhub-front` no VS Code e abra `testes.html` com o **Live Server** (porta 5500).
2. Acrescente `?api=real` ao endereço: `http://127.0.0.1:5500/testes.html?api=real`.
3. Clique em **Executar testes**. Os 20 cenários devem passar.

O CORS da API libera apenas as origens `http://127.0.0.1:5500` e `http://localhost:5500`.

## Endpoints

Convenções: JSON em UTF-8; IDs inteiros; criação responde **201**; demais sucessos **200**. Erros sempre no formato `{"detail": "mensagem em português"}` (códigos 404, 409 e 422). Datas em ISO 8601 **sem fuso**, como `2026-12-10T14:00:00`.

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | Verifica se a API está no ar |
| GET | `/unidades` | Lista as unidades |
| POST | `/unidades` | Cria uma unidade |
| GET | `/salas` | Lista as salas |
| POST | `/salas` | Cria uma sala |
| GET | `/salas/disponiveis` | Salas livres em um período (`inicio` e `fim` obrigatórios; `participantes` e `unidade_id` opcionais) |
| GET | `/salas/{id}/reservas` | Reservas de uma sala, por `inicio` crescente (filtros `inicio` e `fim`) |
| GET | `/clientes` | Lista os clientes |
| POST | `/clientes` | Cria um cliente |
| GET | `/clientes/{id}/reservas` | Reservas de um cliente, por `inicio` decrescente |
| GET | `/reservas` | Lista reservas, por `inicio` decrescente (filtros `inicio`, `fim` e `status`) |
| GET | `/reservas/{id}` | Busca uma reserva |
| POST | `/reservas` | Cria uma reserva (header `Idempotency-Key`) |
| PATCH | `/reservas/{id}/cancelar` | Cancela uma reserva `AGENDADA` |
| GET | `/relatorios/reservas` | Uma linha por sala com totais e horas reservadas (filtros `inicio` e `fim`) |

### Exemplos (PowerShell)

```powershell
$api = "http://localhost:8000"
```

> No Windows PowerShell 5.1, o `Invoke-RestMethod` mostra acentos e travessões da resposta com caracteres trocados (por exemplo, `Ã¢â¬â` no lugar de `—`). É só a exibição: a API devolve UTF-8 correto e o banco guarda o texto certo. No PowerShell 7 isso não acontece.

**Criar unidade** (`nome`, `endereco` e `cidade` obrigatórios; nome único):

```powershell
Invoke-RestMethod -Method Post "$api/unidades" -ContentType "application/json; charset=utf-8" `
  -Body '{"nome":"WorkHub Centro","endereco":"Rua A, 100","cidade":"Recife — PE"}'
# { "id": 4, "nome": "WorkHub Centro", "endereco": "Rua A, 100", "cidade": "Recife — PE" }
```

**Criar sala** (`unidade_id`, `nome` e `capacidade` obrigatórios; `situacao` padrão `DISPONIVEL`):

```powershell
Invoke-RestMethod -Method Post "$api/salas" -ContentType "application/json; charset=utf-8" `
  -Body '{"unidade_id":1,"nome":"Sala Azul","capacidade":8,"descricao":"Com projetor"}'
# { "id": 7, "unidade_id": 1, "nome": "Sala Azul", "capacidade": 8, "situacao": "DISPONIVEL", "descricao": "Com projetor" }
```

**Criar cliente** (`nome` e `email` obrigatórios; e-mail único, gravado em minúsculas):

```powershell
Invoke-RestMethod -Method Post "$api/clientes" -ContentType "application/json; charset=utf-8" `
  -Body '{"nome":"Ana Souza","email":"ana@exemplo.com","telefone":"(81) 99999-0000"}'
```

**Salas disponíveis** em um horário, para 6 pessoas, na unidade 1:

```powershell
Invoke-RestMethod "$api/salas/disponiveis?inicio=2026-12-10T14:00:00&fim=2026-12-10T16:00:00&participantes=6&unidade_id=1"
```

**Criar reserva** (todos os campos obrigatórios; a `Idempotency-Key` evita duplicar em caso de reenvio):

```powershell
$chave = [guid]::NewGuid().ToString()
Invoke-RestMethod -Method Post "$api/reservas" -ContentType "application/json; charset=utf-8" `
  -Headers @{ "Idempotency-Key" = $chave } `
  -Body '{"cliente_id":1,"sala_id":2,"inicio":"2026-12-10T14:00:00","fim":"2026-12-10T16:00:00","participantes":6}'
# { "id": 1, "codigo": "CH-107919", "cliente_id": 1, "sala_id": 2, "inicio": "2026-12-10T14:00:00",
#   "fim": "2026-12-10T16:00:00", "participantes": 6, "status": "AGENDADA",
#   "criado_em": "2026-12-01T09:30:00", "cancelado_em": null }
```

**Cancelar reserva:**

```powershell
Invoke-RestMethod -Method Patch "$api/reservas/1/cancelar"
```

**Listar reservas** de um período, só as agendadas:

```powershell
Invoke-RestMethod "$api/reservas?inicio=2026-12-01T00:00:00&fim=2026-12-31T23:59:59&status=AGENDADA"
```

**Relatório de ocupação:**

```powershell
Invoke-RestMethod "$api/relatorios/reservas?inicio=2026-12-01T00:00:00&fim=2026-12-31T23:59:59"
# [ { "sala_id": 2, "sala_nome": "Sala Noir", "unidade_nome": "CINEHUB Paulista", "total_reservas": 3,
#     "agendadas": 2, "realizadas": 1, "canceladas": 1, "horas_reservadas": 5.5 }, ... ]
```

### Erros de `POST /reservas`

Na ordem em que são verificados (a primeira que falhar responde):

| Código | Mensagem |
|---|---|
| 200 | (a `Idempotency-Key` já foi usada: devolve a reserva original, sem validar mais nada) |
| 422 | `Campos obrigatórios ausentes: <lista>.` |
| 404 | `Cliente não encontrado.` |
| 404 | `Sala não encontrada.` |
| 409 | `A sala está temporariamente indisponível.` |
| 422 | `Datas inválidas. Utilize o formato ISO 8601.` |
| 422 | `O horário final deve ser posterior ao horário inicial.` |
| 422 | `Não é possível reservar um horário no passado.` |
| 422 | `Informe ao menos 1 participante.` |
| 422 | `A sala comporta no máximo {capacidade} pessoas.` |
| 409 | `Conflito de horário: já existe uma reserva ativa para esta sala no período solicitado.` |

### Regras de negócio

- Uma reserva ocupa o intervalo `[inicio, fim)`. Horários que apenas encostam (uma termina às 12:00 e outra começa às 12:00) são permitidos.
- Status da reserva: `AGENDADA`, `REALIZADA` ou `CANCELADA`. Toda `AGENDADA` cujo `fim` já passou vira `REALIZADA` automaticamente, antes de cada consulta.
- Só reservas `AGENDADA` podem ser canceladas. Cancelar libera o horário para novas reservas.
- O `codigo` da reserva tem o formato `CH-` mais 6 dígitos.

## Como rodar os testes

Com o ambiente virtual ativo, na pasta do projeto:

```powershell
pytest -v
```

Os testes usam **somente** o `TEST_DATABASE_URL` (branch `dev` do Neon): se ele estiver vazio ou igual ao `DATABASE_URL`, o pytest se recusa a rodar. Antes de cada teste as tabelas são esvaziadas, então o banco de produção nunca é tocado. A suíte cobre:

- as rotas de unidades, salas, clientes, reservas e relatórios, com cada código de erro;
- as regras do banco (CHECKs, UNIQUEs, chaves estrangeiras e exclusion constraint);
- idempotência, cancelamento liberando o horário e status automático;
- **concorrência com a API de verdade:** um processo `uvicorn` é iniciado e 20 threads disparam ao mesmo tempo a mesma reserva. Exatamente uma recebe 201, as outras 19 recebem 409 e o banco fica com uma única reserva. Esses testes levam cerca de 8 segundos.

## Como garantimos a consistência

O risco central de um sistema de reservas é duas pessoas conseguirem a mesma sala no mesmo horário, ou um reenvio de requisição criar reservas duplicadas. Três mecanismos tratam isso, em camadas.

### 1. Transação + `SELECT ... FOR UPDATE`: checar e gravar numa operação só

Um erro clássico é verificar "tem conflito?" e só depois inserir: entre uma coisa e outra, outra requisição pode inserir. O `POST /reservas` roda toda a lógica dentro de uma transação e, antes de validar, executa `SELECT ... FROM sala WHERE id = %s FOR UPDATE`, que **trava a linha da sala**. Com isso:

- só uma requisição por vez, para a mesma sala, executa o trecho "validar, checar conflito, inserir" (salas diferentes não se bloqueiam);
- as outras esperam o `COMMIT` da anterior e só então começam, já enxergando o que ela gravou;
- se algo falhar no meio, a transação inteira sofre `ROLLBACK`.

Cada requisição usa uma conexão do **pool** (`psycopg_pool`).

### 2. Exclusion constraint: a última linha de defesa no banco

A API checa o conflito antes de inserir, para devolver a mensagem certa. Mas a garantia final está no próprio banco:

```sql
EXCLUDE USING gist (sala_id WITH =, tsrange(inicio, fim) WITH &&) WHERE (status <> 'CANCELADA')
```

Ela (extensão `btree_gist`) recusa qualquer reserva não cancelada cujo intervalo `[inicio, fim)` se sobreponha ao de outra da mesma sala. Reservas que apenas encostam (uma termina às 12:00, outra começa às 12:00) são permitidas, e canceladas não contam. Assim, mesmo um acesso que não passe pela API (um script, outra versão do código) não consegue criar sobreposição. Se a constraint disparar (erro `23P01`), a API converte em **409**. Os `CHECK` (`fim > inicio`, capacidade, status) e as chaves estrangeiras completam as regras no banco. As datas são `TIMESTAMP` sem fuso (horário de São Paulo).

### 3. `Idempotency-Key`: reenviar não duplica

Se o cliente perde a resposta (queda de rede, clique duplo) e reenvia o pedido, a mesma reserva não deve ser criada duas vezes. O header `Idempotency-Key` identifica a tentativa:

- na primeira vez, a chave é gravada junto com a reserva, em uma coluna com `UNIQUE`;
- se a chave já existir, a API devolve a reserva original com **200**, sem validar nem inserir nada;
- se duas requisições com a mesma chave chegarem juntas, o `FOR UPDATE` as coloca em fila: uma cria (201) e a outra recebe a reserva criada (200). Se mesmo assim o `UNIQUE` do banco recusar (`UniqueViolation`), a API busca e devolve a reserva existente com 200.

### Resultado

Os três mecanismos são verificados pelos testes de concorrência. Com 20 requisições simultâneas para o mesmo horário, exatamente uma é confirmada e as outras 19 recebem 409. Com 20 requisições simultâneas e a mesma `Idempotency-Key`, o banco fica com uma reserva só.

## Estrutura do projeto

```
app/main.py        Instância FastAPI, CORS, criação das tabelas ao subir
app/database.py    Esquema PostgreSQL, pool de conexões, exclusion constraint e índices
app/routers/       Uma rota por assunto: unidades, salas, clientes, reservas, relatórios, health
app/schemas.py     Modelos de resposta
app/frontend.py    Serve o front (../workhub-front) em /app
app/errors.py      Erros sempre como {"detail": "..."}
app/utils.py       Validação, datas e transação
seed.py            Dados iniciais (unidades, salas e clientes); --reset recria tudo
tests/             Testes com pytest
CLAUDE.md          Regras de negócio e contrato da API
```

## Deploy

Publicada no [Render](https://render.com) (Web Service, região Virginia) com o banco no Neon (AWS US East).

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Variáveis de ambiente:**
  - `DATABASE_URL`: connection string do Neon (produção)
  - `CORS_ORIGINS`: origens permitidas separadas por vírgula (ex.: `https://henriquesarandy.github.io`); `http://localhost:5500` e `http://127.0.0.1:5500` já são permitidas por padrão
  - `PYTHON_VERSION`: `3.12.7`
- As tabelas são criadas automaticamente ao iniciar. Para deixar o banco de produção com os dados de exemplo: `python seed.py --reset` (com `DATABASE_URL` apontando para produção).
- No plano gratuito a API "dorme" após alguns minutos sem uso; abra `/health` antes de uma apresentação para acordá-la.
