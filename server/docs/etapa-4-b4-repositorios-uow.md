# Etapa 4 · B4 — Repositórios, transações e Unit of Work

Branch de trabalho: `feat/mvp-backend` · Pasta: `server/` · Base: commit `b5f3d50` (B1–B3).

## Resumo

| | |
|---|---|
| **Implementado** | Contratos de persistência (`application/`), 7 repositórios SQLAlchemy, mapeadores domínio↔ORM, Unit of Work, tradução de erros do PostgreSQL por nome de restrição, bloqueio pessimista ordenado, controle otimista de versão. |
| **Testado em PostgreSQL 16.15 real** | **812 testes aprovados** (635 de B1–B3, todos preservados, mais **177 novos** da B4), incluindo concorrência com várias conexões e threads. |
| **Apenas preparado** | Nada além do escopo foi construído. Preparado para a B5+: o contrato `UnidadeDeTrabalho`, `bloquear=True` e `ConflitoDeConcorrencia`/`ConflitoDeVersao` (que a API ainda terá de mapear para respostas HTTP). |
| **Fora de escopo (não feito)** | Casos de uso (B5–B7), fila/dashboard/relatórios (B8), seeds, Docker Compose (B9), rotas, autenticação, qualquer alteração no Front. |
| **Qualidade** | `ruff check` limpo; `mypy` limpo (55 arquivos, configuração própria, **não** `--strict`); ver pendências. |

---

## 1. Arquitetura implementada

Regra de dependência preservada (verificada por `tests/unit/test_arquitetura.py`, que lê os `import` de cada camada):

```
api → application → domain
infrastructure → application, domain
```

- **`application/`** só tem contratos (`Protocol`) e erros: nada de SQLAlchemy, psycopg ou FastAPI.
- **`infrastructure/db/`** implementa os contratos sobre SQLAlchemy 2.0 síncrono + psycopg 3.
- **`domain/`** continua puro. Foram feitos 3 ajustes de **anotação de tipo** (sem mudar comportamento) para o mypy ficar limpo; ver seção 14.

Fluxo típico de um caso de uso (que será escrito na B5+):

```python
with fabrica() as uow:  # abre sessão e transação
    op = uow.operacoes.obter(id, bloquear=True)  # 1º a operação
    recursos = uow.recursos.carregar(bloquear=True)  # 2º os recursos
    ...  # decisão no domínio
    uow.operacoes.salvar(op)
    uow.recursos.salvar(recursos, agora)
    uow.commit()  # quem decide confirmar é o caso de uso
```

## 2. Repositórios criados e suas responsabilidades

Escolha de projeto: **repositórios por agregado**, não por tabela. Só existem os métodos que a aplicação precisa.

| Repositório | Métodos | Responsabilidade |
|---|---|---|
| `operacoes` | `obter(id, *, bloquear)`, `buscar_ativa_do_caminhao`, `listar_por_estados`, `adicionar`, `salvar` | A operação **com** histórico, inspeções, ocorrências e interrupções (agregado). Grava só o que mudou. |
| `recursos` | `carregar(*, bloquear)`, `salvar(recursos, instante)` | Áreas, vagas, docas, equipamentos e alocações como um conjunto (`Recursos` do domínio). |
| `transportadoras` | `obter`, `adicionar` | Cadastro. |
| `motoristas` | `obter`, `adicionar` | Cadastro (motorista é da operação, D7.1). |
| `caminhoes` | `obter`, `buscar_por_placa`, `adicionar` | Cadastro; placa normalizada pelo domínio (D7.2). |
| `funcionarios` | `obter`, `adicionar` | Cadastro. |
| `politica_fila` | `vigente()`, `definir(politica, definida_em, definida_por=None)` | Política de fila versionada, só de inserção. |

Não há repositórios separados para histórico, inspeções, ocorrências, interrupções ou alocações: são partes dos agregados acima, e uma gravação isolada delas permitiria quebrar invariantes.

## 3. Estratégia de mapeamento entre domínio e ORM

- Funções **puras** em `infrastructure/db/mapeadores/` (`cadastro`, `politica`, `operacao`, `recursos`): `X_para_dominio(modelo, ...)` e `X_para_modelo(dominio)` (mais `campos_da_operacao`, `assinatura_*` e `estado_reconstruido`). Nada de lógica de negócio.
- O domínio nunca enxerga o ORM; o ORM nunca vira entidade de domínio.
- **Identity map por unidade de trabalho**: ler a mesma operação duas vezes na mesma UoW devolve o **mesmo objeto**.
- **Fotografia e diferença**: ao ler, cada repositório guarda uma fotografia do que leu; ao `salvar`, compara e grava apenas o que mudou (eventos novos, inspeções novas, ocorrências resolvidas, interrupções encerradas, alocações abertas/encerradas). Sem mudança, **não há escrita nem sobe a versão**.
- **Histórico não se reescreve**: remover ou alterar evento/inspeção já gravado é `HistoricoImutavel` (e o gatilho do banco é a segunda linha de defesa).
- Ocorrência: o recurso afetado (tipo + id) ↔ 4 colunas; `operacao_id` ausente no domínio assume a operação que a contém; outro valor é `ErroDeUso`.
- Ordem estável: eventos pela coluna `ordem`; interrupções pela `ordem` da ocorrência; listas de recursos por `collate "C"` do código/nome e depois id.
- Testado por **ida e volta** (grava → relê em outra UoW → compara igualdade e invariantes) para **cada estado** do fluxo de operação.

## 4. Reconstrução dos recursos a partir das alocações

**A alocação é a única fonte da ocupação.** As tabelas `vaga`, `doca` e `equipamento` guardam só cadastro e `em_manutencao`; o estado do recurso é **calculado** ao ler:

| Situação no banco | Estado devolvido ao domínio |
|---|---|
| alocação aberta (`liberada_em IS NULL`) | `OCUPADO`, com `operacao_id` da alocação |
| `em_manutencao = true` e sem alocação aberta | `EM_MANUTENCAO` |
| sem alocação, em serviço — vaga e doca | `LIVRE` |
| sem alocação, em serviço — equipamento | `DISPONIVEL` (equipamento nunca é “livre”) |
| alocação aberta **e** manutenção | `DadosInconsistentes` (não deveria existir: gatilho da B3 impede) |
| alocação encerrada | não ocupa; fica só como histórico |
| operação em `AGUARDANDO_RECURSO` | não tem doca nem equipamento alocados (só a vaga do pátio, se já entrou) |

Ao **gravar**, `salvar` faz, nesta ordem: áreas → inserir recursos novos (ou conferir assinatura) → encerrar alocações (UPDATE condicional por `rowcount`) → manutenção (condicional) → abrir alocações com o `instante` do chamador. Nada de ocupação é escrito nas tabelas de recurso.

Interdição de área segue o domínio (área interditada não serve a nenhuma alocação nova).

## 5. Funcionamento do Unit of Work

Contrato (`application/unidade_de_trabalho.py`): propriedades `operacoes`, `recursos`, `transportadoras`, `motoristas`, `caminhoes`, `funcionarios`, `politica_fila`, mais `commit()`, `rollback()` e uso como *context manager*.

Implementação (`infrastructure/db/uow.py`): **uma transação, um uso**.

```
nova ─__enter__→ aberta ─commit()→ confirmada
                  │ └─ rollback / erro / sair sem commit → desfeita
                  └─ sair do bloco → fechada
```

- **Quem abre**: o `with fabrica() as uow`. **Quem confirma**: o caso de uso, chamando `commit()`. **Quem encerra**: o `UoW` (sempre fecha a sessão no `__exit__`).
- Depois de confirmada, desfeita ou fechada, **qualquer uso** (repositório, `commit`, novo `__enter__`) levanta `UnidadeDeTrabalhoEncerrada`. Sessão nunca é reaproveitada.
- Cada chamada à fábrica devolve uma UoW e uma sessão **novas**; a conexão volta ao *pool* em todos os desfechos (testado).
- Isolamento: `READ COMMITTED` (padrão do PostgreSQL). A proteção contra corrida não depende de isolamento mais alto, e sim de travas, índices únicos, gatilhos e versão (seções 6 e 7).

## 6. Estratégia de transações e rollback

- Sair do `with` sem `commit()`, ou com qualquer exceção, **desfaz tudo**; a exceção original **não é engolida**.
- `rollback()` explícito é idempotente, exceto depois de `commit()` (não finge desfazer o que foi confirmado).
- **Transação interrompida**: depois de uma falha de escrita (restrição, versão, trava), a UoW fica marcada como `falhou` e **recusa `commit()`**; só resta desfazer. Isso impede confirmar, por engano, uma transação que ficou pela metade (a sessão do SQLAlchemy poderia seguir “viva” após capturar o erro).
- **Atomicidade** testada: erro no meio de várias gravações desfaz todas as anteriores, e uma segunda conexão confirma que nada ficou no banco.
- Recusa de **domínio** (regra de negócio) não inutiliza a UoW: só falhas de escrita no banco.
- `lock_timeout` por transação: `set_config('lock_timeout', ms, true)` (vale **só dentro** da transação). Padrão 5000 ms; pode ser desligado (`None`) ou ajustado em `criar_fabrica_de_uow(engine, tempo_maximo_de_espera_por_trava_ms=...)`.

## 7. Tratamento de concorrência e constraints

### 7.1 Tradução de erros (`traducao_de_erros.py`)

Decisão por **`diag.constraint_name`**, nunca por texto de mensagem. 19 restrições têm tradução explícita; o resto cai em *fallback* por SQLSTATE:

| Origem | Erro da aplicação |
|---|---|
| `uq_caminhao_placa` | `PlacaJaCadastrada` |
| `uq_operacao_ativa_por_caminhao` | `OperacaoAtivaJaExiste` |
| `uq_interrupcao_aberta_por_operacao` | `InterrupcaoJaAberta` |
| `uq_alocacao_{vaga,doca}_aberta`, `uq_alocacao_equipamento_aberto` | `RecursoJaAlocado` |
| `uq_alocacao_operacao_{vaga,doca}_aberta`, `..._equipamento_aberto` | `OperacaoJaPossuiRecurso` |
| `trg_alocacao_recurso_em_servico` | `RecursoEmManutencao` |
| `trg_{vaga,doca,equipamento}_manutencao` | `RecursoOcupado` |
| `trg_historico_evento_imutavel`, `trg_inspecao_imutavel`, `trg_politica_fila*_imutavel`, `trg_alocacao_historico`, `trg_interrupcao_historico` | `HistoricoImutavel` |
| FK (`fk_*`, 23503) | `ReferenciaInexistente` (rótulo pelo registro apontado) |
| CHECK (`ck_*`, 23514) | `ViolacaoDeIntegridade` |
| PK (`pk_*`) | `RegistroDuplicado` |
| 40001, 40P01, 55P03 (serialização, deadlock, `lock_timeout`) | `ConflitoDeConcorrencia` |
| `StaleDataError` (versão) | `ConflitoDeVersao` (subclasse de `ConflitoDeConcorrencia`) |
| qualquer outra coisa (NOT NULL, SQL inválido, erro de driver…) | **sobe intacta, sem tradução** |

- A **mensagem** é para pessoas e **não** traz SQL, nome de tabela, coluna ou restrição (testado contra uma lista de termos proibidos). O nome técnico fica em `erro.restricao`, só para log; a causa original fica encadeada (`__cause__`).
- Um **teste de cobertura** lê o catálogo do PostgreSQL migrado e falha se surgir índice único, gatilho ou chave estrangeira sem tradução: uma migração futura não passa em silêncio.

### 7.2 Bloqueio pessimista (`SELECT … FOR UPDATE`)

- `obter(id, bloquear=True)` trava a linha da operação. `carregar(bloquear=True)` trava **áreas → vagas → docas → equipamentos**, cada tipo por id.
- **Ordem global fixa: operação antes de recursos; recursos sempre nessa ordem.** Duas transações nunca esperam em ordens opostas, então não há deadlock pelo caminho normal.
- **Critério**: use `bloquear=True` quando o caso de uso decide a partir de estado compartilhado e depois grava (iniciar/retomar operação, autorizar entrada, alterar manutenção). Leitura simples (consulta, fila exibida) não bloqueia.
- O bloqueio tem de ser pedido **na primeira leitura**; pedir depois, ou bloquear a operação depois dos recursos, é `ErroDeUso` (falha cedo em vez de arriscar deadlock).
- Custo assumido: o bloqueio de recursos é do **terminal inteiro**; inícios simultâneos se serializam. Para o volume do MVP é a escolha mais simples e segura (ver seção 13).

### 7.3 Defesa final no banco

Os índices únicos parciais e os gatilhos da B3 continuam valendo: se um caso de uso **esquecer** de bloquear, o banco ainda recusa a segunda alocação do mesmo recurso, a segunda operação ativa do mesmo caminhão etc. (testado sem bloqueio, de propósito).

## 8. Controle otimista de versão

Implementado e testado com **duas sessões reais**.

- `operacao.versao` (via `version_id_col` do SQLAlchemy, já na B3) sobe a cada gravação. Aqui o controle é **do agregado**: mudar só um filho (um evento novo, uma interrupção encerrada) também sobe a versão (`flag_modified` no pai).
- Duas unidades leem a versão 1; a primeira confirma (versão 2); a segunda tenta gravar sobre a 1 → `UPDATE … WHERE versao = 1` não acha linha → `ConflitoDeVersao`. Nada da segunda fica gravado.
- Depois do conflito, reler e tentar de novo funciona (versão 3, os dois eventos presentes).
- **Sem mudança, não há UPDATE e a versão não sobe.**
- Combinação com o bloqueio: com `bloquear=True` a segunda espera, **relê já com o que a primeira gravou** e nenhuma atualização se perde.

## 9. Testes criados e resultados

**812 aprovados, 0 falhas**: 635 anteriores (407 unitários/API + 228 de banco, B1–B3, todos preservados) + **177 novos**.

| Arquivo | Testes | Cobre |
|---|---:|---|
| `test_b4_cadastro.py` | 14 | transportadora, motorista, caminhão (placa D7.2), funcionário: gravar/ler, duplicidades, referências |
| `test_b4_recursos.py` | 30 | reconstrução da ocupação (aberta/encerrada, manutenção, interdição, LIVRE×DISPONIVEL, aguardando recurso), gravação por diferença, erros de uso |
| `test_b4_operacoes.py` | 50 | ida e volta por estado, consultas, `adicionar`, `salvar`, histórico imutável, ciclo completo com `verificar_invariantes`, política de fila na ordenação |
| `test_b4_politica.py` | 8 | política vigente, imutabilidade, ordem |
| `test_b4_uow.py` | 23 | commit, rollback, atomicidade, sessão encerrada, conexão devolvida ao pool, erros do banco, tempo de espera |
| `test_b4_traducao_de_erros.py` | 36 | **uma violação real do PostgreSQL por restrição traduzida**, cobertura do catálogo, FK/CHECK/PK, o que **não** é traduzido, versão, `lock_timeout`, serialização e **deadlock real** |
| `test_b4_concorrencia.py` | 16 | cenários abaixo |
| `apoio_b4.py` | — | utilitários (consulta em conexão própria, `Paralela`, espera por trava via `pg_stat_activity`) |
| Camadas | 4 (já existentes) | `test_arquitetura.py` passa com os módulos novos |

**Concorrência** (cada cenário prova que a segunda unidade **ficou parada numa trava**, vista em `pg_stat_activity`, e confere o estado confirmado no banco):

1. Dois iniciando operações que disputam a única doca elegível, **com bloqueio**: a segunda espera, relê e vai para `AGUARDANDO_RECURSO` sem doca/equipamento.
2. Mesma disputa **sem bloqueio**: o índice único barra (`RecursoJaAlocado`) e nada da perdedora fica gravado.
3. Perdedora tenta de novo e segue para a fila.
4. Mesma operação iniciada duas vezes (duplo clique): a segunda espera e é recusada pelo domínio; um início só.
5. Duas chegadas para o mesmo caminhão: a segunda espera o índice único e recebe `OperacaoAtivaJaExiste` (inclusive com a conferência `buscar_ativa` da aplicação retornando vazio no momento da corrida); se a primeira desiste, a segunda segue.
6. Mesma placa cadastrada ao mesmo tempo (com espaços/minúsculas): `PlacaJaCadastrada`.
7. Duas atualizando a mesma operação: otimista (a segunda perde por versão, recuperável) e pessimista (a segunda espera e parte do que a primeira gravou).
8. Manutenção × alocação nos dois sentidos (gatilhos com `FOR SHARE`).
9. `lock_timeout` curto: `ConflitoDeConcorrencia` no prazo, sem rastro, e a primeira confirma normalmente; quem falha solta as travas.
10. **Seis inícios simultâneos** (barreira): nenhuma falha, exatamente 1 `EM_OPERACAO` e 5 `AGUARDANDO_RECURSO`, nenhum recurso com 2 alocações abertas, invariantes do domínio verificados na releitura.
11. Leitor sem bloqueio não espera e não enxerga o que ainda não foi confirmado.

**Estabilidade e sensibilidade:** os 16 testes de concorrência foram repetidos **10 vezes seguidas sem falha**. Fiz também **mutações** no código para confirmar que os testes não passam por acaso: sem `FOR UPDATE` → 2 testes falham; sem `version_id_col` → 10 falham; sem a tradução de uma restrição → 4 falham. Os arquivos foram restaurados e conferidos (`diff`) em seguida.

## 10. Matriz de versões Python e dependências testadas

Cada linha é um ambiente virtual **novo**, instalado com `pip install -e ".[dev]"` a partir desta pasta (não reaproveita os da B3), contra o mesmo PostgreSQL 16.15. Resultado de `pytest` (suíte completa, 812 testes) e de `mypy`:

| Ambiente | Python | SQLAlchemy | Alembic | psycopg | pytest | mypy |
|---|---|---|---|---|---|---|
| v3.10 | 3.10.20 | 2.0.57 | 1.20.1 | 3.3.9 | 812 aprovados (50 s) | limpo |
| v3.11 | 3.11.18 | 2.0.57 | 1.20.1 | 3.3.9 | 812 aprovados (46 s) | limpo |
| v3.12 | 3.12.3 | 2.0.57 | 1.20.1 | 3.3.9 | 812 aprovados (52 s) | limpo |
| v3.13 | 3.13.18 | 2.0.57 | 1.20.1 | 3.3.9 | 812 aprovados (48 s) | limpo |
| **piso** | 3.10.20 | **2.0.50** | **1.18.0** | **3.2.1** | 812 aprovados (53 s) | limpo |

- “Piso” = as versões mínimas declaradas em `pyproject.toml` (`sqlalchemy>=2.0.50`, `alembic>=1.18`, `psycopg>=3.2.1`) sobre o Python mínimo (3.10). As demais dependências (FastAPI etc.) ficaram na versão mais nova resolvida na instalação.
- As faixas declaradas continuam as da B3: `sqlalchemy>=2.0.50,<2.1` (a 2.1 exige Python 3.11+ e o projeto declara 3.10+), `alembic>=1.18,<2.0`, `psycopg[binary]>=3.2.1,<4.0`. A B4 **não adicionou dependência de execução**; só `mypy>=1.10` em desenvolvimento.
- O `mypy` rodou com `python_version = "3.10"` (do `pyproject.toml`) em todos os ambientes; a análise de tipos não muda por interpretador. Ruff (`check`) foi executado uma vez, no ambiente principal (Python 3.12).
- Os testes de concorrência dependem de temporização das travas do PostgreSQL; passaram em **todas** as cinco passadas, além das 10 repetições isoladas descritas na seção 9.

## 11. O que foi executado contra PostgreSQL 16 real

- Servidor: **PostgreSQL 16.15** (Ubuntu), `READ COMMITTED`, fuso do servidor UTC. Cada execução cria um banco descartável, aplica a migração do Alembic e o apaga ao final.
- **Tudo da B4 roda no banco real**: repositórios, UoW, tradução de erros, versão, bloqueios, gatilhos e concorrência. Nenhum mock de banco nem SQLite.
- Os eventos de trava, deadlock, `lock_timeout` e falha de serialização são **provocados de verdade** no servidor (não simulados por exceção fabricada).
- Verificação de resultado por consulta SQL em **conexão separada** (o que ficou confirmado), não pelo objeto em memória.

## 12. O que não foi executado ou permanece pendente

- **Só PostgreSQL 16.15 foi testado.** O README (desde a B3) diz “14 ou superior”, mas 14, 15 e 17 **não** foram executados.
- **Concorrência por threads no mesmo processo**, com conexões distintas. Não testei vários processos/workers do Uvicorn nem *pooler* externo (PgBouncer) em modo transação (que afeta `set_config` por transação e travas; a conferir na B9).
- `READ COMMITTED` apenas. Falha de serialização (40001) é testada com SQL direto em `REPEATABLE READ`; a UoW não usa esse isolamento.
- `mypy` **não está em `--strict`**: 18 erros em `--strict`, sendo 7 por falta de anotação (migração e `env.py` do Alembic, herdados da B3, que não alterei) e 6 de `warn_return_any`. A configuração em `pyproject.toml` ativa `check_untyped_defs`, `warn_unused_ignores`, `warn_redundant_casts`, `warn_unreachable`, `strict_equality` e `no_implicit_reexport`.
- `ruff format --check` acusa `tests/unit/test_arquitetura.py` (listas em linha desde a B3). **Não toquei** (fora de escopo); `ruff check` está limpo.
- A aplicação **ainda não lê `DATABASE_URL`**: `criar_engine` recebe a URL como argumento. A ligação com `Settings` entra na B5 junto com a API.
- Sem repositórios para consultas de relatório/dashboard (B8).
- Edição cadastral de recurso **já existente** (renomear vaga, trocar de área) não é suportada: `salvar` recusa com `ErroDeUso`. Recursos novos podem ser adicionados; nunca se apagam.
- Mapeamento HTTP dos erros (`ConflitoDeVersao` → 409? mensagens) é da B5+.
- Não foi feito *push*; o trabalho está só no repositório local (ver seção 14 e o resumo de Git).

## 13. Decisões e hipóteses que ainda precisam de validação

Mantidas como estão e **registradas como pendência**: D3, D4, D8, D9, B-13, B-14 e o estado `AGUARDANDO_LIBERACAO` (nada foi inventado). Preservadas: D5, D6, D7.1, D7.2, D7.3 e “a alocação é a única fonte da ocupação”.

Hipóteses de design desta etapa (a validar com Elcio/Jhonata):

1. **Bloqueio do terminal inteiro** (todas as áreas/vagas/docas/equipamentos) a cada decisão que usa `bloquear=True`. Simples e sem deadlock, mas serializa inícios. Se o volume crescer, refinar para travar só os recursos candidatos (exigirá definir a ordem de novo).
2. **Versão do agregado sobe até com mudança só em filhos.** Evita perder atualização de evento/interrupção; aumenta a chance de `ConflitoDeVersao` em operações com muito movimento.
3. **Ordem dos recursos candidatos** = código/nome em collation `"C"` (maiúsculas antes de minúsculas, ordem binária) e depois id. A ordem de cadastro não é guardada, e isso **decide qual doca/equipamento o alocador escolhe** primeiro. Se a operação quiser outra regra (menor ocupação, proximidade), precisa de um critério explícito no domínio.
4. **Tempo máximo de espera por trava de 5 s** é palpite razoável, não requisito.
5. **`alocada_em` / `liberada_em`** vêm do `instante` informado pelo chamador (relógio injetável), não do banco; pressupõe o relógio do caso de uso como referência.
6. **`Ocorrencia.operacao_id` ausente** no domínio assume a operação que a contém.
7. **`PoliticaFila` do domínio não tem `definida_em`/`definida_por`**; o repositório recebe esses valores como parâmetros ao `definir`.
8. Leituras fora de `operando()` (consultas simples) não marcam a UoW como falha; só escritas/bloqueios marcam.
9. Carga comum serve a qualquer área **não interditada** (inclusive câmara fria e área de perigosos) pela regra atual de compatibilidade. Achado do teste de concorrência: para criar disputa real foi preciso pôr as outras docas em manutenção. **Não alterei a regra**, mas vale confirmar se é isso mesmo que a operação quer. *Resolvido em 01/12/2026: áreas autorizadas para perigosa são compartilháveis com carga comum (Alternativa B), com preferência pelas vagas convencionais (M8.2).*

## 14. Arquivos criados e modificados

Comparação feita por *hash* de cada arquivo contra a lista de blobs do commit `b5f3d50` (81 arquivos): **74 idênticos, 7 modificados, 24 novos, 0 removidos** (+ este relatório). Nada fora de `server/`; `main.py`, `api.py`, `requirements.txt`, `backend` e o Front **não** foram tocados.

**Novos (código da aplicação, 16):**
`app/application/{erros,repositorios,unidade_de_trabalho}.py`;
`app/infrastructure/db/traducao_de_erros.py`, `uow.py`;
`app/infrastructure/db/mapeadores/{__init__,cadastro,politica,operacao,recursos}.py`;
`app/infrastructure/db/repositorios/{__init__,_contexto,cadastro,politica_fila,recursos,operacoes}.py`.

**Novos (testes, 8):**
`tests/integration/{apoio_b4,test_b4_cadastro,test_b4_recursos,test_b4_operacoes,test_b4_politica,test_b4_uow,test_b4_traducao_de_erros,test_b4_concorrencia}.py`.

**Novo (documentação):** `docs/etapa-4-b4-repositorios-uow.md`.

**Modificados (6 além do README):**

| Arquivo | Mudança |
|---|---|
| `README.md` | seção de persistência B4, estrutura, comandos de teste, `mypy` |
| `pyproject.toml` | `mypy>=1.10` nas dependências de desenvolvimento e `[tool.mypy]` |
| `tests/integration/conftest.py` | fixture `fabrica` (UoW sobre o banco migrado) |
| `app/domain/recursos.py` | **só anotações de tipo** (`Sequence`, variáveis tipadas); mesma lógica |
| `app/domain/invariantes.py` | **só anotação de tipo** de uma lista local; mesma lógica |
| `app/infrastructure/db/modelos/recursos.py` | `TYPE_CHECKING` no lugar de `# noqa: F821`; mesmo mapeamento |

As mudanças em `domain/` e `modelos/` são exclusivamente de tipagem; os 635 testes anteriores (incluindo os 407 de domínio/API) seguem verdes. `tests/unit/test_arquitetura.py` foi mantido **idêntico** ao commit.

## 15. Instruções para executar os testes localmente

```bash
cd server
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# sem banco: unitários + API (os 405 de banco são pulados, com o motivo no resumo)
pytest

# com PostgreSQL real (usuário que possa criar bancos; cada execução cria e apaga um banco próprio)
export TEST_DATABASE_URL=postgresql+psycopg://postgres:SENHA@127.0.0.1:5432/postgres
pytest                                  # 812 testes
pytest tests/integration/test_b4_concorrencia.py -v    # só a concorrência

ruff check .
mypy
```

Um PostgreSQL descartável para teste (se não houver um instalado):

```bash
docker run --rm -d --name pg16 -e POSTGRES_HOST_AUTH_METHOD=trust -p 5432:5432 postgres:16
```

> Observação: o comando Docker acima é só uma sugestão de uso e **não foi executado** nesta etapa; os testes rodaram em um PostgreSQL 16.15 instalado diretamente no ambiente de desenvolvimento.
