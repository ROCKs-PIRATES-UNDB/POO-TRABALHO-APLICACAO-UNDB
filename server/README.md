# Terminal Portuário — Back-End (`server/`)

Back-end do terminal portuário. Python + FastAPI. Etapas entregues: **B1** (estrutura,
configuração e testes iniciais), **B2** (domínio puro), **B3** (modelagem PostgreSQL com
SQLAlchemy 2 e migrações Alembic), **B4** (repositórios, transações, Unit of Work e controle de
concorrência) e **B5** (chegada, documentação, inspeção e entrada no pátio: primeiros casos de uso
e rotas de negócio) e **B6–B9** (alocação e execução, ocorrências e manutenção, fila/painel/
relatórios, dados de demonstração e Docker), mais **autenticação e autorização** (D5-R/D4-P) e a
**gestão de capacidade do terminal** (RF10).
Contrato para o Front-End: `docs/contrato-api-v1-frontend.md` e `docs/openapi-v1.json`.

> O domínio deste back-end foi portado, com correções, do primeiro back-end do projeto (uma API
> em memória, já removida do repositório) para `app/domain/` na etapa B2. Os documentos em
> `docs/` citam esse back-end original por contexto histórico.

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

## Chegada, triagem e entrada no pátio (B5)

Quatro casos de uso em `app/application/casos_de_uso/`, cada um em **uma unidade de trabalho**
(uma transação): `RegistrarChegada`, `ValidarDocumentacao`, `RegistrarInspecao`,
`AutorizarEntrada` (mais `ConsultarOperacao`, só leitura). Todos chamam as ações do domínio pela
porta única (`ServicoDeTriagem`; `ServicoDominioTerminal` atrás de `ServicoComControleDeFuncao`) e,
**antes do commit**, `confirmar_se_consistente` (`application/invariantes.py`): se o domínio deixou
operação e recursos em desacordo, a transação é desfeita e a API responde 500 genérico.

| Método e rota (`/api/v1`) | Caso de uso | Sucesso |
|---|---|---|
| `POST /operations` | `RegistrarChegada` | 201 |
| `GET /operations/{id}` | `ConsultarOperacao` | 200 |
| `POST /operations/{id}/documentation` | `ValidarDocumentacao` | 200 |
| `POST /operations/{id}/inspections` | `RegistrarInspecao` | 200 |
| `POST /operations/{id}/yard-entry` | `AutorizarEntrada` | 200 |

Erros: `{"codigo": "...", "detail": "..."}`. 422 dado inválido, 404 não encontrado, 403 função
não autorizada, 409 regra recusada ou conflito (inclui "já possui operação ativa"), 500 defeito
(sem SQL nem restrição na resposta, detalhe só no log), 503 sem `DATABASE_URL` ou com o banco
inacessível (`BANCO_INDISPONIVEL`, sem host nem driver na resposta). A tabela completa
está em `app/api/v1/erros.py`. Os caminhos e campos fazem parte do **contrato v1 vigente**
(`docs/contrato-api-v1-frontend.md` e `docs/openapi-v1.json`; `tests/api/test_openapi_contrato.py`
confere o OpenAPI versionado). **Desde a autenticação, `responsavel_id` não é mais
enviado**: o responsável vem do token (`Authorization: Bearer ...`).

Entrada no pátio **não** inicia a operação nem reserva doca ou equipamento (B6): ocupa só a vaga
escolhida por quem autoriza (`vaga_id`).

`DATABASE_URL` agora também é lida pela aplicação: `create_app()` abre o engine ao subir
(`lifespan`) e o descarta ao parar; cada requisição usa a própria unidade de trabalho. Sem
`DATABASE_URL` a API sobe, `/health` responde e as rotas de negócio respondem 503.
Relatório da etapa: `docs/etapa-5-chegada-triagem-entrada.md`.

## Autenticação, autorização e demais rotas (B6–B9 e RF10)

- **Login:** `POST /api/v1/auth/login` (`login` + `senha`) devolve JWT; `GET /auth/me`,
  `POST /auth/change-password`. Senhas com Argon2id; token HS256 conferido a cada requisição no
  banco (funcionário ativo, credencial e versão da senha). 5 falhas bloqueiam por 15 min. Todas
  as rotas de negócio exigem token (401) e função autorizada (403); a matriz fica em
  `app/domain/permissoes.py`. Iniciar/retomar operação (e a prévia de alocação) é **só do
  OPERADOR** (RF03): supervisão e administração recebem 403, e o 409 fica para conflito de regra. `AUTH_SECRET_KEY` (≥ 32 caracteres) é obrigatória; sem ela, 503.
- **Funcionários:** `/employees` (somente ADMINISTRADOR); não é possível desativar/rebaixar o
  último administrador nem a si mesmo.
- **Execução:** `/operations/{id}/start`, `/allocation-preview`, `/interrupt`, `/cancel`,
  `/finish`, `/release`. **Ocorrências/manutenção:** `/operations/{id}/occurrences`,
  `/resources`, `PUT /resources/{tipo}/{id}/maintenance`, `PUT /areas/{id}/interdiction`.
  **Consultas:** `/operations`, `/queue`, `/dashboard`, `/reports/summary`.
- **Capacidade do terminal (RF10):** `GET /capacity` (qualquer funcionário autenticado) devolve a
  capacidade **ativa** de vagas, docas, empilhadeiras, guindastes e outros equipamentos, cada grupo
  com `total`, `livres`, `ocupados`, `em_manutencao` e `interditados`, mais os `limites`
  (50 por pedido, 200 ativos por tipo). Só o **ADMINISTRADOR** altera: `POST /capacity/slots`,
  `/capacity/docks` e `/capacity/equipment` acrescentam de 1 a 50 recursos (códigos e nomes
  gerados pelo servidor, a partir do maior já usado, inclusive desativado) e
  `POST /capacity/{tipo}/{recurso_id}/deactivate` (`vaga`, `doca` ou `equipment`) **desativa** um
  recurso escolhido. Reduzir é desativar, nunca apagar: alocações, ocorrências e eventos que citam o
  recurso continuam válidos. Só é aceito recurso livre, fora de manutenção e, para vaga e doca, em
  área não interditada; não há reativação nem criação de áreas por esta API. A mudança carrega os
  recursos com a mesma trava em ordem fixa das demais ações (ver "Persistência (B4)"). Esquema:
  migração `0003_capacidade_do_terminal` (`ativo` em vaga, doca e equipamento; `categoria` do
  equipamento; gatilhos que impedem alocar recurso desativado e desativar recurso ocupado ou em
  manutenção). Os seeds de recursos não recriam nem reativam recurso desativado; `carregar-demonstracao-completa` repetido sobre uma carga já feita não altera nada, e, se um código da demonstração tiver sido desativado antes da primeira carga, o comando recusa sem gravar. Regras, erros e formato:
  `docs/contrato-api-v1-frontend.md`, seção 5.2.
- **CLI** (`python -m app.cli`): `migrar`, `criar-administrador` (senha por prompt ou
  `--senha-stdin`, nunca por argumento), `redefinir-senha`, `carregar-recursos-demonstracao`
  (idempotente; não cria funcionários nem credenciais) e `carregar-demonstracao-completa`
  (funcionários de demonstração, cadastros, 15 operações ativas e 70 finalizadas, em **banco
  dedicado**, tudo ou nada e idempotente; exige `--confirmo-ambiente-de-demonstracao`). Guia
  completo, com os cenários C1–C17: [`docs/demonstracao-completa.md`](docs/demonstracao-completa.md).
- **Docker:** `docker compose up` (exige `POSTGRES_PASSWORD` e `AUTH_SECRET_KEY` no `.env`; ver
  `.env.example`). **Validado em 26/11/2026** no computador da autora (Docker Desktop, Windows): a
  imagem foi construída de verdade, `db` e `api` subiram saudáveis, a migração foi aplicada na
  subida e `criar-administrador`, `carregar-recursos-demonstracao`, `/health`, login e
  `/dashboard` funcionaram dentro do contêiner (relato em
  `../frontend/docs/validacao-e2e-etapa-6-1.md`). O `carregar-demonstracao-completa` foi
  validado em 01/12/2026 num banco Docker isolado, com `ENV=production` e as confirmações exigidas;
  execuções repetidas não alteraram registros, ids nem totais, e o banco original do projeto não
  foi tocado. **Não executado em contêiner:** o fluxo completo de operações (chegada → liberação) e
  o Front contra essa API; também não foram medidos o build em máquina limpa nem `down`/`up` com
  persistência do volume. O roteiro abaixo reproduz a validação.

### Validar o Docker na sua máquina

```bash
cd server
cp .env.example .env     # preencha POSTGRES_PASSWORD (letras/números/-/_) e AUTH_SECRET_KEY (32+)
docker compose config -q                      # valida o compose e as variáveis obrigatórias
docker build --check .                        # lint do Dockerfile (BuildKit)
docker compose up --build -d
docker compose ps                             # db e api devem ficar "healthy"
curl -s http://localhost:8000/api/v1/health   # {"status":"ok",...}
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/api/v1/operations   # 401
docker compose exec api python -m app.cli criar-administrador --nome "Seu Nome" --login admin
# Linux/macOS (shell): primeiro login
curl -s -X POST http://localhost:8000/api/v1/auth/login -H 'content-type: application/json' \
     -d '{"login":"admin","senha":"<a senha digitada>"}'
docker compose exec api python -m app.cli carregar-recursos-demonstracao   # opcional
docker compose down            # (acrescente -v para apagar o volume do banco)
```

Verificado sem Docker (instalação do pacote em ambiente limpo, fora da pasta do código): `pip install .`
inclui as migrações; `python -m app.cli migrar` (duas vezes), `criar-administrador --senha-stdin`,
`uvicorn app.main:create_app --factory`, `/health` 200, rota protegida sem token 401 e login 200.
`docker compose config` com variáveis válidas gera a configuração; sem elas, falha pedindo
`POSTGRES_PASSWORD` e `AUTH_SECRET_KEY`. O `docker build` e o `docker compose up` (incluindo o
`HEALTHCHECK` e a imagem `postgres:16`) foram validados na máquina da autora em 26/11/2026; o que
continua sem validação em contêiner está descrito no item **Docker** acima.

## Saúde, documentação e implantação

**Liveness × readiness.** São duas verificações diferentes, de propósito:

| Rota | Pergunta | Toca no banco? | Resposta |
|---|---|---|---|
| `GET /api/v1/health` | O processo está de pé? | Não | `200` `{"status":"ok",...}` sempre que a API responde |
| `GET /api/v1/health/ready` | A API consegue atender agora? | Sim: um `SELECT 1` somente leitura, com limite de tempo | `200` `{"status":"ready","verificacoes":{"banco":"ok"}}`; `503` `{"status":"unavailable","verificacoes":{"banco":"indisponivel"}}` (ou `"nao_configurado"` sem `DATABASE_URL`) |

A resposta de readiness nunca traz URL, usuário, senha nem a mensagem do driver (o log registra só o
tipo do erro). Use `/health` para "reiniciar se travar" e `/health/ready` para "só mandar tráfego se
o banco responder". O `HEALTHCHECK` do Dockerfile usa o liveness.

A sondagem do banco usa uma **conexão própria, fora do pool das requisições** (abre, executa o
`SELECT 1` e fecha), então um pool operacional saturado não atrasa nem derruba a readiness. Os dois
limites são o `connect_timeout` (2 s, abrir a conexão) e o `statement_timeout` (2 s, só a consulta).
Em condições normais a verificação leva, no máximo, cerca da soma dos dois (~4 s), mas **não é um
teto absoluto**: a resolução de nomes (DNS) não é coberta pelo `connect_timeout`, e vários endereços
para o mesmo host multiplicariam a espera. O `statement_timeout` é só uma salvaguarda da consulta (um
`SELECT 1` não demora); quem protege contra banco inalcançável ou mudo é o `connect_timeout`. Cada
chamada abre uma conexão curta: use um intervalo de checagem razoável (dezenas de segundos), não
poucos segundos. A rota de readiness é operacional e fica **fora do OpenAPI** (não faz parte do
contrato do Front-End).

**Documentação interativa por ambiente.** Com `ENV=development` ou `test`, `/api/v1/docs` (Swagger) e
`/api/v1/openapi.json` ficam disponíveis; o ReDoc nunca foi habilitado. Com `ENV=production`,
as três rotas respondem `404`. O arquivo versionado `docs/openapi-v1.json` e a geração do contrato do
Front-End não mudam (usam `app.openapi()`, que funciona em qualquer ambiente).

**Swagger no Docker Compose.** O `docker-compose.yml` usa `ENV: ${ENV:-production}`: se `ENV` não
estiver definida, a API sobe como `production` e `/api/v1/docs`, `/api/v1/openapi.json` e
`/api/v1/redoc` respondem 404 (padrão seguro, mantido de propósito). O `.env.example` traz
`ENV=development`; portanto, quem faz `cp .env.example .env` e sobe o compose tem a documentação
interativa em <http://localhost:8000/api/v1/docs>. Para uma execução local com Swagger, deixe
`ENV=development` no `.env` usado pelo Compose; para simular produção, use `ENV=production` (ou
remova a linha). Mudar `ENV` exige recriar o contêiner da API (`docker compose up -d`).

**Requisitos para uma futura implantação** (nada disto é feito pelo projeto; é a lista do que a
pessoa que implantar precisa definir):

- `ENV=production`, `DATABASE_URL` e `AUTH_SECRET_KEY` (≥ 32 caracteres, aleatória) vindos do
  ambiente, nunca do repositório.
- `CORS_ORIGINS` com a origem **real** do Front-End. Sem ela vale o padrão local
  (`localhost:3000`), que não serve em produção.
- Aplicar as migrações (`python -m app.cli migrar`, idempotente; o `CMD` do Dockerfile já faz isso)
  e criar o primeiro administrador (`criar-administrador`).
- Servir a API atrás de HTTPS (o token viaja no cabeçalho `Authorization`). Os cabeçalhos de
  segurança e o TLS ficam a cargo do proxy/hospedagem.
- Compilar o Front-End com `NEXT_PUBLIC_API_URL` apontando para essa API (ver `frontend/README.md`).

**Integração contínua.** `.github/workflows/ci.yml` roda em *push* e *pull request* para `main` e
`feat/integracao-final` (e manualmente, por `workflow_dispatch`). O job do back-end instala o pacote
(`pip install ".[dev]"`, Python 3.12), roda `ruff check`, `ruff format --check`, `mypy app` e a suíte
completa do `pytest` contra um PostgreSQL 16 descartável (serviço do próprio job, via
`TEST_DATABASE_URL`). Não usa segredos, não faz deploy nem publica imagem. As dependências não têm
*lockfile*: as versões podem variar entre execuções (ver pendências no relatório da Fase 3.4).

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
B4 e da B5 (`test_b4_*.py`, `test_b5_*.py`) incluem concorrência com várias conexões e threads: a
segunda unidade de trabalho é vista parada numa trava (`pg_stat_activity`) antes de a primeira
confirmar.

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
    application/          contratos, erros e casos de uso     (B4: contratos; B5: casos de uso)
      casos_de_uso/       chegada, documentação, inspeção, entrada, execução, ocorrências, recursos, capacidade, consultas
      invariantes.py      confirmar_se_consistente: confere e só então confirma a transação
      repositorios.py     Protocols dos repositórios (sem SQLAlchemy)
      unidade_de_trabalho.py  Protocol da UnidadeDeTrabalho e da fábrica
      erros.py            ErroDePersistencia e derivados, ErroDeUso
    infrastructure/db/    PostgreSQL                          (B3: modelos e migrações; B4: repositórios, UoW)
      base.py             Base declarativa, nomes de restrições, InstanteUTC, enums nativos
      engine.py           criar_engine / criar_fabrica_de_sessoes (sessão em UTC)
      modelos/            17 modelos ORM (cadastro, recursos, operação e registros, política)
      mapeadores/         funções puras domínio ↔ ORM
      repositorios/       implementações SQLAlchemy dos contratos
      uow.py              UnidadeDeTrabalhoSqlAlchemy e criar_fabrica_de_uow
      traducao_de_erros.py  restrição do PostgreSQL → erro de persistência
      migrations/         Alembic (0001_esquema_inicial, 0002_identidade_triagem_e_acesso,
                          0003_capacidade_do_terminal)
    api/v1/               rotas, esquemas, dependências      (saúde, auth, operações, motoristas, funcionários e gestão, que inclui a capacidade)
      erros.py            erro de domínio/persistência → HTTP
      esquemas_operacao.py  corpos de entrada e resposta (separados do domínio e do ORM)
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
| `ENV` | `development` | `development`, `test` ou `production`; em `production` o Swagger e o `openapi.json` não são servidos |
| `LOG_LEVEL` | `INFO` | nível de log (stdout) |
| `TERMINAL_TZ` | `America/Sao_Paulo` | fuso que define "hoje" nos relatórios; os instantes são guardados em UTC |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | origens do Front-End, separadas por vírgula |
| `DATABASE_URL` | *(vazio)* | PostgreSQL (`postgresql+psycopg://...`), usada pelo Alembic e, desde a B5, pela aplicação (`lifespan` de `create_app`); sem padrão, de propósito |
| `AUTH_SECRET_KEY` | *(vazio)* | chave de assinatura dos tokens (≥ 32 caracteres); sem ela as rotas protegidas respondem 503 |
| `TEST_DATABASE_URL` | *(vazio)* | só para os testes de banco: servidor onde criar bancos descartáveis; sem ela, são pulados |

## Convenções

- Rotas sob `/api/v1`; OpenAPI em `/api/v1/openapi.json` (somente fora de `ENV=production`).
- Instantes sempre com fuso (`datetime` *aware*, UTC). `app/core/tempo.py` traz o relógio
  injetável e `exigir_com_fuso`; a API não aceita instante vindo do cliente na B5 (quem decide a hora é o relógio do servidor).
- Datas no banco: `TIMESTAMPTZ`, sempre via `InstanteUTC` (recusa `datetime` sem fuso; devolve UTC).
- Enums do banco: tipos nativos, gravados pelo **nome** do membro (`FRAGIL`); a API continua
  usando os valores do domínio (`"frágil"`).
- `.gitignore`, `.gitattributes` (`eol=lf`) e `.editorconfig` desta pasta valem só para `server/`.
