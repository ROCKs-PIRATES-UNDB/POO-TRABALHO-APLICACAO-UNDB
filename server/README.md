# Terminal Portuário — Back-End (`server/`)

Back-end do terminal portuário. Python + FastAPI. Etapas entregues: **B1** (estrutura,
configuração e testes iniciais), **B2** (domínio puro) e **B3** (modelagem PostgreSQL com
SQLAlchemy 2 e migrações Alembic). Repositórios, casos de uso e rotas entram nas etapas B4 em
diante; Docker, na B9.

> O back-end original do Jhonata (`main.py`, `api.py`, `requirements.txt` na raiz da
> branch) **não foi alterado nem movido**. Ele continua sendo a base; o domínio dele foi
> portado, com correções, para `app/domain/` na etapa B2.

## Como rodar

Requer Python 3.10 ou superior. A partir da pasta `server/`:

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate     Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env        # opcional; os padrões funcionam em desenvolvimento

uvicorn app.main:create_app --factory --reload
# http://127.0.0.1:8000/api/v1/health   e   http://127.0.0.1:8000/api/v1/docs
```

## Banco de dados (B3)

PostgreSQL 14 ou superior (testado na 16). O esquema vem só das migrações do Alembic:

```bash
# DATABASE_URL: postgresql+psycopg://USUARIO:SENHA@localhost:5432/NOME_DO_BANCO
alembic upgrade head        # cria tipos, tabelas, restrições e gatilhos
alembic downgrade base      # desfaz tudo (só em desenvolvimento)
alembic upgrade head --sql  # só imprime o SQL, sem conectar
```

O `alembic.ini` não guarda URL: ela vem da variável `DATABASE_URL`. Para um desenvolvimento
sem instalar o PostgreSQL, qualquer servidor serve (por exemplo, um contêiner `postgres:16`).

## Testes e lint

```bash
pytest                      # unitários + API; os testes de banco são PULADOS sem TEST_DATABASE_URL
ruff check .

# com PostgreSQL real (usuário que possa criar bancos; cada execução cria e apaga um banco próprio):
TEST_DATABASE_URL=postgresql+psycopg://postgres:SENHA@127.0.0.1:5432/postgres pytest
pytest -m "not integracao"  # só o que não precisa de banco
```

Os testes de `tests/integration/` rodam contra PostgreSQL de verdade (nunca SQLite nem mocks),
porque o que se testa são índices parciais, gatilhos e enums nativos.

## Estrutura

```
server/
  pyproject.toml          dependências, pytest e ruff
  alembic.ini             aponta para app/infrastructure/db/migrations (sem URL)
  .env.example            variáveis de ambiente (sem segredos)
  app/
    main.py               create_app(): CORS, rotas, relógio e settings injetáveis
    core/                 config (variáveis de ambiente), log, tempo (relógio injetável)
    domain/               regras de negócio puras            (B2: implementado; ver app/domain/__init__.py)
    application/          casos de uso e contratos           (vazio: B4+)
    infrastructure/db/    PostgreSQL                          (B3: modelos e migrações; B4: repositórios, UoW)
      base.py             Base declarativa, nomes de restrições, InstanteUTC, enums nativos
      engine.py           criar_engine / criar_fabrica_de_sessoes (sessão em UTC)
      modelos/            16 modelos ORM (cadastro, recursos, operação e registros, política)
      migrations/         Alembic (0001_esquema_inicial)
    api/v1/               rotas, esquemas, dependências      (hoje: /health)
  tests/
    unit/                 config, tempo, domínio, regra de dependência entre camadas
    api/                  rotas via TestClient
    integration/          PostgreSQL real: migração, restrições, gatilhos, concorrência, ORM
```

Regra de dependência: `api → application → domain`; `infrastructure → application, domain`.
O domínio não importa FastAPI, Pydantic nem SQLAlchemy. O teste
`tests/unit/test_arquitetura.py` verifica isso lendo os `import` de cada camada.

## Variáveis de ambiente

| Variável | Padrão | Uso |
|---|---|---|
| `ENV` | `development` | `development`, `test` ou `production` |
| `LOG_LEVEL` | `INFO` | nível de log (stdout) |
| `TERMINAL_TZ` | `America/Sao_Paulo` | fuso que define "hoje" nos relatórios; os instantes são guardados em UTC |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | origens do Front-End, separadas por vírgula |
| `DATABASE_URL` | *(vazio)* | PostgreSQL (`postgresql+psycopg://...`), usado pelo Alembic (e pela aplicação a partir da B4); sem padrão, de propósito |
| `TEST_DATABASE_URL` | *(vazio)* | só para os testes de banco: servidor onde criar bancos descartáveis; sem ela, são pulados |

## Convenções

- Rotas sob `/api/v1`; OpenAPI em `/api/v1/openapi.json`.
- Instantes sempre com fuso (`datetime` *aware*, UTC). `app/core/tempo.py` traz o relógio
  injetável e `exigir_com_fuso`; a política para datas sem fuso vindas da API será aplicada na B5.
- Datas no banco: `TIMESTAMPTZ`, sempre via `InstanteUTC` (recusa `datetime` sem fuso; devolve UTC).
- Enums do banco: tipos nativos, gravados pelo **nome** do membro (`FRAGIL`); a API continua
  usando os valores do domínio (`"frágil"`).
- `.gitignore`, `.gitattributes` (`eol=lf`) e `.editorconfig` desta pasta valem só para `server/`.
