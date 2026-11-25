# Etapa B5 — Chegada, documentação, inspeção e entrada no pátio

Branch `feat/mvp-backend`, a partir de `0197764`. Só `server/` foi alterado. Nenhum commit foi feito.

## 1. Resumo

Os quatro fluxos (5.1 a 5.4) estão implementados como casos de uso, cada um em **uma unidade de
trabalho**, com `confirmar_se_consistente` antes do commit e rollback em qualquer falha. Há rotas
HTTP para cada um, mais uma consulta. O banco vem de `DATABASE_URL`, lida pelo `lifespan` do
`create_app` (sem segunda configuração e sem sessão global). **Nenhuma migração nova**: o esquema da
B3 já comporta tudo (verificado, não suposto). Nenhuma decisão pendente bloqueou a etapa.

## 2. Casos de uso (`app/application/casos_de_uso/`)

| Caso de uso | O que faz | Bloqueios (ordem B4) |
|---|---|---|
| `RegistrarChegada` | normaliza a placa; reaproveita o caminhão cadastrado ou cadastra transportadora + caminhão; cria motorista e operação pelo `ServicoDeTriagem`; etapa inicial definida pelo domínio | nenhum (a defesa é o índice único) |
| `ValidarDocumentacao` | regular → avança; irregular → ocorrência `DOCUMENTACAO_IRREGULAR`, mesma etapa | operação |
| `RegistrarInspecao` | aprovada → `AGUARDANDO_ENTRADA`; reprovada → `AGUARDANDO_DOCUMENTACAO` | operação |
| `AutorizarEntrada` | ocupa a `vaga_id` informada (D6 e demais restrições no domínio) e vai a `NO_PATIO` | operação → recursos |
| `ConsultarOperacao` | leitura, sem commit | — |

- Em `RegistrarChegada`, perder a corrida pela mesma placa nova (`PlacaJaCadastrada`) repete a
  tentativa **uma vez**; na segunda o caminhão já existe e a regra D7.3 responde com clareza.
- A validação dos dados (motorista, carga, transportadora) roda antes de qualquer escrita.
- Todos usam só a porta única do domínio; `test_arquitetura.py` continua proibindo chamadas diretas
  às ações internas. `test_casos_de_uso_arquitetura.py` (novo) proíbe `commit()` manual nos casos
  de uso e exige `confirmar_se_consistente` em todo caso que grava.

## 3. Endpoints (`/api/v1`)

| Rota | Sucesso | Erros principais |
|---|---|---|
| `POST /operations` | 201 + operação + `caminhao_ja_cadastrado` | 422 corpo/dado inválido; 404 responsável; 409 já possui operação ativa |
| `GET /operations/{id}` | 200 | 404 |
| `POST /operations/{id}/documentation` | 200 | 404; 409 etapa errada |
| `POST /operations/{id}/inspections` | 200 | 404; 409 etapa errada / resultado em branco |
| `POST /operations/{id}/yard-entry` | 200 | 404 operação ou vaga; 409 vaga inadequada, etapa errada |

Erros: `{"codigo", "detail"}`. 500 é genérico (sem SQL, tabela ou restrição; detalhe só no log).
503 `BANCO_NAO_CONFIGURADO` sem `DATABASE_URL` (o 503 vem antes da validação do corpo). Esquemas em
`api/v1/esquemas_operacao.py` (entradas com `extra="forbid"`, `documentacao_regular` e
`exige_inspecao` obrigatórios, sem `chegada_em`: a hora é do relógio do servidor). A tabela de
mapeamento de erros está em `api/v1/erros.py`.

## 4. Arquivos

Criados em `app/`: `application/casos_de_uso/{__init__,visao,registrar_chegada,validar_documentacao,
registrar_inspecao,autorizar_entrada,consultar_operacao}.py`, `api/v1/{erros,esquemas_operacao,
operacoes}.py`. Modificados: `api/v1/deps.py`, `api/v1/router.py`, `main.py`, `README.md`.
Criados em `tests/`: `integration/{apoio_b5,test_b5_chegada,test_b5_documentacao,test_b5_inspecao,
test_b5_entrada,test_b5_concorrencia,test_b5_api}.py`, `api/test_b5_sem_banco.py`,
`unit/{test_erros_api,test_casos_de_uso_arquitetura}.py`. Este relatório em `docs/`.
Não tocados: domínio, infraestrutura, migrações, frontend, arquivos legados da raiz.

## 5. Migrações

Nenhuma. Conferido: unicidade de placa, índice parcial `uq_operacao_ativa_por_caminhao` (D7.3),
motorista na operação (D7.1/D7.2: o caminhão não tem coluna de motorista), alocação de vaga e
`ocorrencia` já existem na `0001`.

## 6. Decisões respeitadas e fontes

- **D5, D6, D7.1, D7.2, D7.3** (`claude/etapa-1-1-decisoes-aplicadas.md`): refrigerada só em área
  refrigerada (testada em vaga comum, ocupada, em manutenção, interditada); motorista pertence à
  operação; uma operação ativa por caminhão (inclui `AGUARDANDO_LIBERACAO`), nova depois de
  `FINALIZADO`.
- **B4.1**: porta única, invariantes antes do commit, ordem de bloqueio.

## 7. Pendências e hipóteses (não decididas aqui)

- **Pendentes, sem alteração de comportamento**: D3, D4 (a entrada no pátio é livre de função; só
  passa pelo proxy), D8 (documentação segue como regular/irregular, sem tipos de documento), D9,
  B-13, B-14, `AGUARDANDO_LIBERACAO`.
- **B-04**: validar de novo uma documentação irregular abre outra ocorrência (comportamento atual do
  domínio, mantido e **não** coberto por teste, para não congelá-lo).
- **Comportamento do domínio a validar**: documentação regular leva direto a `AGUARDANDO_ENTRADA`
  mesmo com `exige_inspecao=True` (observado nos testes; não codificado em teste).
- **Hipóteses de design** (propor ao Jhonata): caminhos e campos da API; `vaga_id` explícito na
  entrada (não existe endpoint de listagem de vagas livres); `transportadora` ignorada para caminhão
  já cadastrado; motorista novo a cada chegada; `responsavel_id` informado pelo cliente (sem
  autenticação).

## 8. Testes (127 novos)

Com PostgreSQL 16 real (`TEST_DATABASE_URL`): **1042 passed, 0 failed, 0 skipped** (baseline 915).
Sem a variável: 553 passed, **489 skipped** (os de banco). Cobertura: unitários (mapeamento de
erros, arquitetura dos casos de uso), aplicação e integração (chegada, documentação, inspeção,
entrada, rollback por invariante violada e por erro do banco), concorrência com duas conexões
(mesma placa nova, caminhão já cadastrado, duas entradas na mesma vaga, entrada dupla, validação
simultânea; a segunda unidade é vista presa em `pg_stat_activity`; variante em que a primeira
desiste), API ponta a ponta e ciclo de vida com `DATABASE_URL`.

## 9. Ruff, mypy, versões

`ruff check .` limpo; `ruff format --check` limpo nos arquivos da B5 (`tests/unit/test_arquitetura.py`,
anterior à B5, já estava fora do formato; não alterado). `mypy`: sem erros (67 arquivos). Suíte
completa (1042 testes com PostgreSQL) verde e mypy limpo em Python 3.10, 3.11, 3.12 e 3.13, e também com o piso de dependências (SQLAlchemy 2.0.50, Alembic 1.18.0, psycopg 3.2.1, Python 3.10).

## 10. Limitações

Sem listagem de vagas livres; sem autenticação; sem teste de carga; os testes de banco dependem de
um PostgreSQL local; nada foi testado contra o front-end.

## 11. Git

Branch `feat/mvp-backend`, HEAD `0197764`, nada em stage, nada commitado. Existe
`.git/objects/maintenance.lock` na máquina (não criado nem tocado por esta etapa).
