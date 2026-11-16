# Terminal Portuário — Back-End (`server/`)

Back-end do terminal portuário. Python + FastAPI. Etapas entregues: **B1** (estrutura,
configuração e testes iniciais), **B2** (domínio puro), **B3** (modelagem PostgreSQL com
SQLAlchemy 2 e migrações Alembic) e **B4** (repositórios, transações, Unit of Work e controle de
concorrência). Casos de uso e rotas entram nas etapas B5 em diante; Docker, na B9.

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

## Persistência (B4): repositórios e Unit of Work

Os casos de uso falam com o banco só pelos contratos de `app/application/` (repositórios e
`UnidadeDeTrabalho`, ambos `Protocol`, sem SQLAlchemy). A implementação fica em
`app/infrastructure/db/`. Uma unidade de trabalho é **uma transação e um uso**: quem escreve o caso
de uso chama `commit()`; sair do bloco sem confirmar (ou com exceção) desfaz tudo.

```python
from app.infrastructure.db.engine import criar_engine
from app.infrastructure.db.uow import criar_fabrica_de_uow

fabrica = criar_fabrica_de_uow(criar_engine(DATABASE_URL))  # uma vez, na inicialização

with fabrica() as uow:
    op = uow.operacoes.obter(op_id, bloquear=True)  # 1º: a operação
    recursos = uow.recursos.carregar(bloquear=True)  # 2º: os recursos (ordem fixa)
    ...  # decisão no domínio
    uow.operacoes.salvar(op)
    uow.recursos.salvar(recursos, agora)  # `agora` vem do chamador (relógio)
    uow.commit()
```

- **Repositórios por agregado**: `operacoes` (com histórico, inspeções, ocorrências e interrupções),
  `recursos` (áreas, vagas, docas, equipamentos e alocações), `transportadoras`, `motoristas`,
  `caminhoes`, `funcionarios` e `politica_fila`. Só existem os métodos que a aplicação precisa.
- **Ocupação de recurso** não é gravada nas tabelas de recursos: é reconstruída a partir das
  alocações abertas (a alocação é a única fonte da verdade).
- **Concorrência** em duas camadas. Otimista: `operacao.versao` sobe a cada gravação e uma segunda
  gravação sobre a mesma versão falha com `ConflitoDeVersao`. Pessimista, quando o caso de uso
  precisa decidir sobre estado compartilhado: `bloquear=True` faz `SELECT … FOR UPDATE`, sempre
  na ordem *operação → áreas → vagas → docas → equipamentos* (evita deadlock). O bloqueio deve
  ser pedido na primeira leitura; pedir depois é `ErroDeUso`. A espera por trava tem limite
  (`tempo_maximo_de_espera_por_trava_ms`, padrão 5000) e acaba em `ConflitoDeConcorrencia`.
  Os índices únicos parciais e os gatilhos da B3 continuam sendo a defesa final.
- **Erros**: o que o PostgreSQL recusa vira um `ErroDePersistencia` específico
  (`RecursoJaAlocado`, `OperacaoAtivaJaExiste`, `PlacaJaCadastrada`, …), traduzido pelo **nome da
  restrição**. A mensagem é para pessoas: não traz SQL nem nomes de tabelas; o nome técnico fica só
  em `erro.restricao`, para log. Erro inesperado sobe sem tradução.
- Depois de uma falha de escrita a transação fica interrompida: só resta desfazer.

## Testes e lint

```bash
pytest                      # unitários + API; os testes de banco são PULADOS sem TEST_DATABASE_URL
ruff check . && ruff format --check .
mypy                        # configurado em pyproject.toml (só `app/`)

# com PostgreSQL real (usuário que possa criar bancos; cada execução cria e apaga um banco próprio):
TEST_DATABASE_URL=postgresql+psycopg://postgres:SENHA@127.0.0.1:5432/postgres pytest
pytest -m "not integracao"  # só o que não precisa de banco
```

Os testes de `tests/integration/` rodam contra PostgreSQL de verdade (nunca SQLite nem mocks),
porque o que se testa são índices parciais, gatilhos, enums nativos, travas e transações. Os da
B4 (`test_b4_*.py`) incluem concorrência com várias conexões e threads: a segunda unidade de
trabalho é vista parada numa trava (`pg_stat_activity`) antes de a primeira confirmar.

## Estrutura

```
server/
  pyproject.toml          dependências, pytest, ruff e mypy
  alembic.ini             aponta para app/infrastructure/db/migrations (sem URL)
  .env.example            variáveis de ambiente (sem segredos)
  app/
    main.py               create_app(): CORS, rotas, relógio e settings injetáveis
    core/                 config (variáveis de ambiente), log, tempo (relógio injetável)
    domain/               regras de negócio puras            (B2: implementado; ver app/domain/__init__.py)
    application/          contratos e erros de persistência   (B4; casos de uso entram na B5+)
      repositorios.py     Protocols dos repositórios (sem SQLAlchemy)
      unidade_de_trabalho.py  Protocol da UnidadeDeTrabalho e da fábrica
      erros.py            ErroDePersistencia e derivados, ErroDeUso
    infrastructure/db/    PostgreSQL                          (B3: modelos e migrações; B4: repositórios, UoW)
      base.py             Base declarativa, nomes de restrições, InstanteUTC, enums nativos
      engine.py           criar_engine / criar_fabrica_de_sessoes (sessão em UTC)
      modelos/            16 modelos ORM (cadastro, recursos, operação e registros, política)
      mapeadores/         funções puras domínio ↔ ORM
      repositorios/       implementações SQLAlchemy dos contratos
      uow.py              UnidadeDeTrabalhoSqlAlchemy e criar_fabrica_de_uow
      traducao_de_erros.py  restrição do PostgreSQL → erro de persistência
      migrations/         Alembic (0001_esquema_inicial)
    api/v1/               rotas, esquemas, dependências      (hoje: /health)
  tests/
    unit/                 config, tempo, domínio, regra de dependência entre camadas
    api/                  rotas via TestClient
    integration/          PostgreSQL real: migração, restrições, gatilhos, ORM (B3);
                          repositórios, UoW, tradução de erros e concorrência (B4)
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
| `DATABASE_URL` | *(vazio)* | PostgreSQL (`postgresql+psycopg://...`), usado pelo Alembic; a B4 só recebe a URL como argumento de `criar_engine` (a leitura pela aplicação entra com a API, B5+); sem padrão, de propósito |
| `TEST_DATABASE_URL` | *(vazio)* | só para os testes de banco: servidor onde criar bancos descartáveis; sem ela, são pulados |

## Convenções

- Rotas sob `/api/v1`; OpenAPI em `/api/v1/openapi.json`.
- Instantes sempre com fuso (`datetime` *aware*, UTC). `app/core/tempo.py` traz o relógio
  injetável e `exigir_com_fuso`; a política para datas sem fuso vindas da API será aplicada na B5.
- Datas no banco: `TIMESTAMPTZ`, sempre via `InstanteUTC` (recusa `datetime` sem fuso; devolve UTC).
- Enums do banco: tipos nativos, gravados pelo **nome** do membro (`FRAGIL`); a API continua
  usando os valores do domínio (`"frágil"`).
- `.gitignore`, `.gitattributes` (`eol=lf`) e `.editorconfig` desta pasta valem só para `server/`.
