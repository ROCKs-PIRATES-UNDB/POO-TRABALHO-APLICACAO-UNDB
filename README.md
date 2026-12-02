# Terminal Portuário — Sistema de Gestão Operacional

Sistema web para controlar a operação de um terminal portuário que recebe caminhões para carregar e descarregar mercadorias: da chegada à liberação, com fila por prioridade, controle de vagas, docas e equipamentos, ocorrências e histórico.

Trabalho acadêmico de **Programação Orientada a Objetos** (UNDB, PJBL do professor Rondineli).

| Parte | Pasta | Tecnologia |
|---|---|---|
| Front-end | [`frontend/`](frontend/) | Next.js (App Router), React, TypeScript, Tailwind CSS |
| Back-end / API | [`server/`](server/) | Python, FastAPI, SQLAlchemy, Alembic |
| Banco de dados | — | PostgreSQL |

---

## Problema

O controle do terminal era feito por planilhas e mensagens entre funcionários, o que causava perda de informação, fila injusta (atender só por ordem de chegada não funciona com cargas prioritárias e perigosas), caminhões esperando indefinidamente, recursos limitados sem controle central, status sobrescrito sem histórico e falta de registro quando algo dá errado (equipamento quebrado, documentação irregular).

## Principais funcionalidades

- **Fluxo do caminhão em 8 etapas:** aguardando documentação → aguardando inspeção → aguardando entrada → no pátio → aguardando recurso → em operação → aguardando liberação → finalizado.
- **Chegada, triagem e entrada:** registro da chegada (motorista, caminhão, transportadora, carga, tipo carga/descarga), validação de documentação, inspeção e entrada em uma vaga compatível com a carga. Carga perigosa só entra em área autorizada e carga refrigerada, em área refrigerada; as áreas autorizadas para perigosa são compartilháveis, então a carga comum também pode usá-las, mas as vagas convencionais têm preferência. Na escolha da doca, áreas sem característica especial vêm antes e, no mesmo nível, a doca do tipo da operação (carga ou descarga) vem antes da doca sem tipo.
- **Fila de atendimento por prioridade:** pontuação por característica da carga (prioritária 100, perigosa 50, refrigerada 30, frágil 20, comum 0) mais 0,5 ponto por minuto de espera; empate pela chegada mais antiga.
- **Alocação atômica de recursos:** vaga, doca e equipamento compatíveis com a carga são reservados juntos; sem o conjunto completo, a operação fica aguardando recurso, sem reserva parcial. Há prévia da alocação.
- **Execução:** iniciar/retomar, interromper, cancelar, finalizar e liberar, cada uma registrada no histórico (append-only), com o responsável.
- **Ocorrências:** 8 tipos (equipamento quebrado, documentação irregular, carga divergente, acidente, área interditada, atraso, cancelamento e caminhão com problema), sempre ligadas a uma operação; gestão global de ocorrências.
- **Recursos:** manutenção de vagas, docas e equipamentos e interdição de áreas.
- **Capacidade do terminal (RF10):** o administrador acrescenta vagas, docas, empilhadeiras e guindastes (de 1 a 50 por vez, até 200 ativos por tipo) e reduz a capacidade **desativando** o recurso escolhido, que deve estar livre, fora de manutenção e, no caso de vaga e doca, em área não interditada. Nada é apagado: o histórico continua apontando para o recurso desativado. A tela *Capacidade* mostra, por grupo, o total e quantos estão livres, ocupados, em manutenção ou interditados; a API não reativa recursos nem cria áreas.
- **Painel e relatórios** por período.
- **Autenticação e permissões por função:** `RECEPCAO`, `INSPETOR`, `OPERADOR`, `SUPERVISOR` e `ADMINISTRADOR`. A matriz está em `server/app/domain/permissoes.py`; o back-end é a autoridade, e o front só mostra o que a função permite.
- **Gestão de funcionários** (administrador).

## Arquitetura

```
Front-end (Next.js)  ──HTTP/JSON──►  API (FastAPI, /api/v1)
                                          │
                                  Casos de uso (application)
                                          │
                                  Domínio em POO (domain)
                                          │
                              Repositórios / Unit of Work
                                          │
                                     PostgreSQL
```

No back-end, a dependência vai sempre para dentro: `api → application → domain`, e `infrastructure → application, domain`. O domínio não importa FastAPI, Pydantic nem SQLAlchemy (há teste de arquitetura para isso). Os repositórios e a unidade de trabalho são contratos (`Protocol`) em `application/`, implementados em `infrastructure/db/`. Principais classes de domínio: `Operacao` (ciclo de vida), `Recursos`, `Vaga`/`Doca`/`Equipamento`, `AlocadorDeRecursos`, `PoliticaFila`/`FilaAtendimento` e `ServicoDominioTerminal`. Detalhes em [`server/README.md`](server/README.md).

```
.
├── frontend/   Aplicação Next.js (telas, cliente da API, testes)   → frontend/README.md
├── server/     API FastAPI, domínio, persistência, migrações,
│               Dockerfile e docker-compose.yml                     → server/README.md
└── README.md
```

Documentos de apoio: contrato da API em [`server/docs/contrato-api-v1-frontend.md`](server/docs/contrato-api-v1-frontend.md) (OpenAPI em [`server/docs/openapi-v1.json`](server/docs/openapi-v1.json)) e integração do front em [`frontend/docs/integracao-api.md`](frontend/docs/integracao-api.md).

## Pré-requisitos

- **Git**
- **Node.js** (versão LTS) e npm — front-end
- **Python 3.10 ou superior** — back-end (a imagem Docker usa 3.12)
- **PostgreSQL 14 ou superior** (testado na 16) — local ou em contêiner
- **Docker e Docker Compose** — opcional, para subir banco e API juntos

## Configuração e execução local

### 1. Clonar

```bash
git clone https://github.com/ROCKs-PIRATES-UNDB/POO-TRABALHO-APLICACAO-UNDB.git
cd POO-TRABALHO-APLICACAO-UNDB
```

### 2. Banco de dados PostgreSQL

Crie um banco e um usuário no seu PostgreSQL (ou use um contêiner `postgres:16`). A URL de conexão usa o driver psycopg 3:

```
postgresql+psycopg://USUARIO:SENHA@localhost:5432/NOME_DO_BANCO
```

### 3. Back-end

A partir de `server/`:

```bash
cd server
python -m venv .venv
# Linux/macOS: source .venv/bin/activate      Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env        # Windows: copy .env.example .env
```

Edite o `.env` e defina, no mínimo:

| Variável | Para quê |
|---|---|
| `DATABASE_URL` | conexão com o PostgreSQL (sem ela, as rotas de negócio respondem 503) |
| `AUTH_SECRET_KEY` | chave que assina os tokens, com 32 ou mais caracteres; gere uma com `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `CORS_ORIGINS` | origens do front, separadas por vírgula (padrão: `http://localhost:3000,http://127.0.0.1:3000`) |

As demais variáveis (`ENV`, `LOG_LEVEL`, `TERMINAL_TZ`, validade do token etc.) têm padrão e estão documentadas em `server/.env.example` e `server/README.md`. O `.env` não vai para o Git.

Aplique as migrações, crie o administrador e, se quiser, carregue os recursos de demonstração:

```bash
python -m app.cli migrar
python -m app.cli criar-administrador --nome "Seu Nome" --login admin   # pede a senha (12 a 128 caracteres)
python -m app.cli carregar-recursos-demonstracao                        # opcional
```

`carregar-recursos-demonstracao` cria áreas, vagas, docas e equipamentos de demonstração (idempotente); **não** cria funcionários nem operações. Os demais funcionários são cadastrados pelo administrador na tela *Funcionários*. Não há usuário nem senha padrão.

Suba a API:

```bash
uvicorn app.main:create_app --factory --reload
```

- API: <http://127.0.0.1:8000/api/v1> · saúde: `/api/v1/health` (liveness) e `/api/v1/health/ready` (readiness, consulta o banco) · documentação interativa: <http://127.0.0.1:8000/api/v1/docs> (disponível com `ENV=development` ou `test`; com `ENV=production` responde 404)

### 4. Front-end

Em outro terminal, a partir de `frontend/`:

```bash
cd frontend
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1" > .env.local   # opcional: este já é o padrão
npm run dev
```

Acesse <http://localhost:3000> e entre com o administrador criado no passo anterior. `NEXT_PUBLIC_API_URL` é lida na build do Next.js; se mudar, reinicie ou refaça a build.

### Alternativa: back-end com Docker

A pasta `server/` tem `Dockerfile` e `docker-compose.yml` (serviços `db` com `postgres:16` e `api`). O compose exige `POSTGRES_PASSWORD` e `AUTH_SECRET_KEY` no `.env`; a API sobe na porta 8000 e aplica as migrações ao iniciar:

```bash
cd server
cp .env.example .env     # preencha POSTGRES_PASSWORD (letras, números, - e _) e AUTH_SECRET_KEY
docker compose up --build -d
docker compose exec api python -m app.cli criar-administrador --nome "Seu Nome" --login admin
docker compose exec api python -m app.cli carregar-recursos-demonstracao   # opcional
```

> **Swagger no Compose:** o compose usa `ENV: ${ENV:-production}`. Sem `ENV`, a API sobe como produção e `/api/v1/docs` responde 404 (padrão seguro). O `.env.example` traz `ENV=development`, então o fluxo acima (`cp .env.example .env`) já expõe o Swagger em <http://localhost:8000/api/v1/docs>; para desligá-lo, use `ENV=production`.

> O build da imagem e a subida de `db` + `api` foram **validados em 26/11/2026** (Docker Desktop, Windows): migração, criação do administrador, carga dos recursos, `/health`, login e `/dashboard` no contêiner. O `carregar-demonstracao-completa` foi validado em **01/12/2026** num banco Docker isolado, com `ENV=production` e as confirmações exigidas; execuções repetidas não alteraram registros, ids nem totais, e o banco original do projeto não foi tocado. **Não foi executado em contêiner** o fluxo completo de operações (chegada → liberação) nem o Front contra essa API. Detalhes e roteiro: [`server/README.md`](server/README.md#validar-o-docker-na-sua-máquina).

### Dados de demonstração completos (opcional)

Para apresentar o sistema com funcionários, fila, ocorrências e relatórios já preenchidos, use `python -m app.cli carregar-demonstracao-completa --confirmo-ambiente-de-demonstracao` **somente em um banco dedicado à demonstração** (nunca em dados reais). Passo a passo, entrada segura da senha, flags e roteiro dos cenários: [`server/docs/demonstracao-completa.md`](server/docs/demonstracao-completa.md).

## Testes e comandos úteis

**Back-end** (em `server/`):

```bash
pytest                       # os testes de banco são pulados sem TEST_DATABASE_URL
pytest -m "not integracao"   # só o que não precisa de banco
TEST_DATABASE_URL=postgresql+psycopg://USUARIO:SENHA@127.0.0.1:5432/postgres pytest   # com PostgreSQL real
ruff check . && ruff format --check .
mypy
```

Com `TEST_DATABASE_URL`, cada execução cria e apaga um banco descartável: use um servidor onde isso seja permitido e nunca um banco com dados reais.

**Front-end** (em `frontend/`):

```bash
npm test                 # testes unitários, sem rede
npm run lint
npm run build            # exige NEXT_PUBLIC_API_URL (ver frontend/README.md)
npm run test:integracao  # contra um back-end real (ver frontend/docs/integracao-api.md)
npm run contrato         # regenera os tipos da API a partir de server/docs/openapi-v1.json
```

## Integração contínua

`.github/workflows/ci.yml` (GitHub Actions) valida *push* e *pull request* para `main` e
`feat/integracao-final`: no back-end, `ruff check`, `ruff format --check`, `mypy` e `pytest` (com um
PostgreSQL descartável); no front-end, `npm ci`, ESLint, `tsc --noEmit`, testes unitários, verificação
do contrato da API e build de produção. Não faz deploy nem publica imagens, e os roteiros E2E
(Playwright) ficam fora dele. Detalhes de saúde/readiness e requisitos de implantação em
`server/README.md` ("Saúde, documentação e implantação").

## Desenvolvimento

- A fonte da verdade das regras de negócio é o back-end; o front representa essas regras sem duplicar decisões críticas.
- O esquema do banco vem só das migrações do Alembic (`server/app/infrastructure/db/migrations`).
- Instantes são guardados em UTC; `TERMINAL_TZ` define o que é "hoje" nos relatórios.
- Rotas sob `/api/v1`; erros no formato `{"codigo": "...", "detail": "..."}`.
