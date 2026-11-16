# Etapa 4 · B4.1 — Correções de POO, encapsulamento e arquitetura

Branch de trabalho: `feat/mvp-backend` · Pasta: `server/` · Base: commit `66e1202` (B4).

## 1. Resumo

| | |
|---|---|
| **Implementado e testado** | As 5 correções pedidas: **A-01** (estado encapsulado em `Operacao`, `Area`, `Vaga`, `Doca`, `Equipamento`), **A-02** (porta única para ações que ligam operação e recursos), **M-02** (Proxy com métodos explícitos, sem `__getattr__` e sem `Any`), **M-03** (triagem em serviço próprio, sem `Recursos`) e **M-01** (mecanismo de invariantes antes do commit, com rollback). |
| **Testado em PostgreSQL 16.15 real** | **915 testes aprovados** (812 da B4 + 104 novos − 1 renomeado). Sem mocks e sem SQLite. |
| **Decidido para a B5 (ainda não existe código)** | Quais casos de uso devem chamar `confirmar_se_consistente` (seção 5.5). Nenhum caso de uso foi escrito. |
| **Pendente (fora das 5 correções)** | M-04 a M-07 e B-01 a B-05 da revisão; mutabilidade pública de `Ocorrencia`; atributos de identidade de `Operacao` e listas de `Recursos` (seção 10). |
| **Qualidade** | `ruff check .` limpo; `mypy` (configuração do projeto, pasta `app`) limpo em 57 arquivos; `mypy .` com os mesmos 30 erros que já existiam em `tests/` antes da B4.1 (seção 8). |

A B5 **não** foi iniciada. Nada fora de `server/` foi alterado. Nenhum `git add`, `commit` ou `push` foi executado.

---

## 2. Estado inicial do Git e commit base

- Branch: `feat/mvp-backend`. Commit base: `66e1202` (B4, 31 arquivos em `server/`, só `server/`).
- Árvore limpa no início. A branch local está à frente de `origin/backend` (2 commits locais) e `origin/backend` tem 1 commit que não está aqui (`2bbb0b7 vercel`, só arquivos da raiz). **Não houve `pull`, `fetch` forçado, `push` nem alteração de configuração do Git.**
- Observação honesta sobre o método: o trabalho foi feito numa **cópia** de `server/` idêntica ao commit base (106 arquivos, conferida por hash), em um ambiente isolado, porque o repositório da usuária só é lido por essa sessão. Os arquivos alterados são entregues em `server/` pela mesma ponte de arquivos; o `git status` final está na seção 12.

---

## 3. Confirmação dos 5 achados da revisão

Todos foram reproduzidos com script antes de mexer no código (resultado da revisão de POO):

| Achado | Evidência executada na base `66e1202` |
|---|---|
| **A-01** | `op.estado = FINALIZADO` aceito sem validar; `Operacao(...)` aceita `EM_OPERACAO` sem `iniciada_em`; `area.interditada = True` aceito com vaga ocupada; `Vaga` `OCUPADO` sem `operacao_id` aceita. |
| **A-02** | `operacao.registrar_finalizacao(ctx)` chamado direto deixa vaga, doca e equipamento `OCUPADO`; nada impedia a camada de aplicação de fazer isso. |
| **M-01** | `verificar_invariantes` não é chamado em código de produção; o banco só tem checagens locais (sem gatilho de transição). |
| **M-02** | `ServicoComControleDeFuncao.__getattr__` devolvia `Any` e delegava qualquer método sem passar pela política. |
| **M-03** | `criar_operacao`, `validar_documentacao` e `registrar_inspecao` viviam em `ServicoDominioTerminal`, cujo construtor exige `Recursos`: triagem forçava carregar (e, no banco, travar) o terminal inteiro. |

---

## 4. Solução por achado

### A-01 — Encapsulamento do estado
- `Operacao`: o estado (`estado`, `documentacao_regular`, `responsavel_id`, `iniciada_em`, `finalizada_em`, `cancelada`, `motivo_cancelamento`, `tempo_operado`, `trecho_iniciado_em`) agora é privado (`_estado`...) com **propriedades somente leitura**. O construtor **não aceita `estado`**: uma operação nova sempre nasce na etapa que `estado_inicial(...)` define. `historico`, `inspecoes`, `ocorrencias` e `interrupcoes` já eram tuplas.
- `Operacao.reconstituir(...)` (dados do banco) continua existindo, mas **recusa** (`ErroDeValidacao`) o que o ciclo de vida nunca produz: em operação sem início ou sem trecho aberto; trecho aberto fora de `EM_OPERACAO`; fim registrado antes de `AGUARDANDO_LIBERACAO`; cancelada sem motivo, motivo sem cancelamento, cancelada fora de `AGUARDANDO_LIBERACAO`/`FINALIZADO`; tempo operado negativo; estado que não é do fluxo.
- `mudar_estado` virou **`_mudar_estado`** (interno): a etapa só muda por um `registrar_*`, que valida antes.
- `Vaga`, `Doca`, `Equipamento`: `estado` e `operacao_id` somente leitura (mudam por `ocupar`, `liberar`, `alterar_manutencao`). Os construtores não aceitam estado. `reconstituir(...)` recusa: ocupado sem operação; operação em recurso não ocupado; estado que não existe para o tipo (`LIVRE` em equipamento, `DISPONIVEL` em vaga/doca).
- `Area`: `interditada` e `motivo_interdicao` somente leitura; só mudam por `Area.alterar_interdicao(interditada, motivo, *, ha_recurso_ocupado)`. A área não conhece suas vagas e docas, então o `Recursos` informa se há recurso ocupado, e interditar assim é recusado. `Area.reconstituir` recusa motivo sem interdição.
- Mapeadores (`mapeadores/recursos.py` e `mapeadores/operacao.py`) usam `reconstituir`; um dado incoerente no banco vira `DadosInconsistentes` (erro de persistência já existente), não um objeto corrompido.
- A igualdade por valor e `copy.deepcopy` (que a infraestrutura de testes usa para comparar estados) foram preservadas: os campos privados continuam participando de `__eq__`.

### A-02 — Porta única
- A porta já era `ServicoDominioTerminal`; o que faltava era **impedir o desvio**. `Operacao.interromper` foi renomeado para **`registrar_interrupcao`** (padrão dos outros `registrar_*`); assim o nome `interromper` só existe na porta.
- **Teste de arquitetura por AST** (`tests/unit/test_arquitetura.py`): em `app/application` e `app/api` ninguém pode chamar `registrar_entrada_no_patio`, `registrar_inicio`, `registrar_cancelamento`, `registrar_finalizacao`, `registrar_liberacao`, `registrar_interrupcao` (e, além da lista pedida, `registrar_espera_por_recurso`) nem `interromper` em objeto que não seja o serviço. Há um teste que prova que o verificador enxerga o desvio (sem ele o teste passaria vazio, porque ainda não há casos de uso).
- Testes de comportamento (unitários e PostgreSQL): finalizar libera vaga, doca e equipamento; cancelar em operação exige interromper antes e, depois de interromper, fecha a interrupção com desfecho `CANCELAMENTO` e libera tudo; liberar atualiza a operação e as alocações; o desvio (só a operação) é **acusado** por `verificar_invariantes`; falha no meio desfaz a unidade de trabalho e nada fica gravado pela metade (testado com falha simulada **antes e depois** de salvar).

### M-02 — Proxy explícito
- `ServicoComControleDeFuncao` agora tem **um método por ação**, com a mesma assinatura do serviço, e **sem `__getattr__`** nem `Any`.
- Toda ação com responsável pergunta à política antes de qualquer outra validação, usando o nome do método como ação. **A matriz da D4 não mudou**: continuam só `resolver_ocorrencia`, `alterar_manutencao` e `alterar_interdicao` (supervisor/administrador); as demais seguem livres por não terem linha. A diferença é que, quando a D4 for decidida, **uma linha na política basta** (testado: `cancelar` restrito a supervisor sem mexer no proxy).
- Testes: interface idêntica à do serviço (nomes e assinaturas), ausência de `__getattr__` e de `Any`, política vigente inalterada, e cada ação pergunta com o seu nome.

### M-03 — Triagem
- Nova classe **`ServicoDeTriagem`** (`app/domain/triagem.py`), sem estado e sem `Recursos`, com `criar_operacao`, `validar_documentacao` e `registrar_inspecao` (mesmas assinaturas de antes). Foram removidos de `ServicoDominioTerminal`.
- Decisão A × B na seção 5.1. Nenhum caso de uso da B5 foi implementado.

### M-01 — Invariantes antes do commit
- Domínio: `verificar_invariantes_das_operacoes(operacoes, recursos)` — as mesmas regras, só para as operações dadas e os recursos que elas ocupam (não varre o terminal).
- Aplicação: `app/application/invariantes.py` com `exigir_invariantes` e **`confirmar_se_consistente(uow, operacoes, recursos)`**, que no lugar de `uow.commit()` confere e, se houver violação, chama `uow.rollback()` e levanta `ErroDeInvariante` (em `application/erros.py`, com as violações). Usa só o contrato `UnidadeDeTrabalho`: **sem dependência de infraestrutura** e sem nenhuma importação nova no domínio.
- Testado também em PostgreSQL: caminho correto confirma; o desvio é desfeito e nada é gravado; depois do rollback a unidade está encerrada.

---

## 5. Decisões arquiteturais

### 5.1 M-03: Alternativa A × B
- **A — casos de uso usam `FabricaOperacao`/`Operacao` direto.** Menos código, mas não sobra lugar para o controle de função da D4 na triagem (o Proxy só embrulha o serviço), cada caso de uso repete a extração de `responsavel.id`, e a promessa "um ponto único de ação" fica furada exatamente na chegada.
- **B — serviço de triagem independente.** Um ponto onde a D4 pode entrar (o Proxy passa a envolvê-lo se necessário), nada de `Recursos` para testar e nenhuma trava no terminal para uma triagem.
- **Escolhida: B.** Custo: uma classe pequena a mais. O Proxy (`ServicoComControleDeFuncao`) **ainda não** envolve a triagem (ver 10): isso é decisão da D4, e envolvê-la sem regra seria inventar estrutura.

### 5.2 A-01: como encapsular sem trocar o modelo
Mantive `dataclass` (igualdade por valor, `repr`, `deepcopy` e toda a infraestrutura de testes) e escondi o estado em campos privados com `init=False`, em vez de reescrever os agregados em classes comuns. `reconstituir` é a única entrada de estado vindo de fora e valida.

### 5.3 A-02: nome em vez de visibilidade
Python não tem visibilidade de pacote. Em vez de uma convenção só de comentário, a regra é verificada por teste de AST sobre `application` e `api`, e o nome `interromper` foi liberado para a porta.

### 5.4 M-02: a pergunta à política vale para toda ação
O proxy pergunta mesmo para ações sem linha na política: custo zero hoje e é isso que faz a D4 funcionar só com dados. Não é permissão nova (a matriz não mudou; há teste).

### 5.5 M-01: quem deve chamar `confirmar_se_consistente` (decisão para a B5)
Todo caso de uso que **muda** uma operação ou a ocupação de recursos: autorizar entrada, iniciar/retomar, interromper, cancelar, finalizar e liberar o caminhão; chegada e triagem também (só mexem na operação, custam pouco e deixam a regra uniforme). Manutenção e interdição não têm operação no escopo, e o domínio já recusa mexer em recurso ocupado. **Nenhum desses casos de uso existe ainda.**

---

## 6. Arquivos modificados e criados (todos em `server/`)

**Criados (app):** `app/domain/triagem.py`, `app/application/invariantes.py`.

**Modificados (app):** `app/domain/operacao.py`, `app/domain/recursos.py`, `app/domain/servico.py`, `app/domain/permissoes.py`, `app/domain/invariantes.py`, `app/domain/__init__.py` (mapa dos módulos), `app/application/erros.py` (`ErroDeInvariante`), `app/infrastructure/db/mapeadores/operacao.py`, `app/infrastructure/db/mapeadores/recursos.py`.

**Criados (testes):** `tests/unit/domain/test_encapsulamento.py`, `tests/unit/domain/test_porta_unica.py`, `tests/unit/domain/test_invariantes_escopo.py`, `tests/unit/test_invariantes_aplicacao.py`, `tests/integration/test_b41_porta_unica.py`.

**Modificados (testes):** `tests/unit/test_arquitetura.py`, `tests/unit/domain/fabrica.py` (`Terminal.triagem`, helper `corromper`), `test_permissoes.py`, `test_chegada_triagem.py`, `test_fluxo.py`, `test_invariantes.py`, `test_caminhao_operacao_ativa.py`, `test_cancelamento_encerramento.py`, `test_determinismo.py`, `test_iniciar_alocacao.py`, `tests/integration/apoio_b4.py`, `test_b4_concorrencia.py`, `test_b4_operacoes.py`, `test_b4_recursos.py`.

**Criado (doc):** `docs/etapa-4-b4.1-correcoes-poo.md` (este).

Não houve migração nova nem alteração de migração aplicada, de dependência, de `pyproject.toml`/`requirements` ou de configuração de ambiente.

---

## 7. Testes adicionados e atualizados

**104 novos, 1 renomeado, 0 removidos** (a lista de ids foi comparada com a base: a única diferença é `test_mudar_estado_grava_evento...` → `test_mudanca_de_estado_grava_evento...`, porque `mudar_estado` agora é interno).

| Arquivo | Novos | O que cobre |
|---|---|---|
| `test_encapsulamento.py` | 58 | somente leitura de cada campo de estado; construtores sem estado; `reconstituir` aceita todas as etapas do fluxo e recusa as combinações impossíveis; `Area`; recursos |
| `test_porta_unica.py` | 9 | finalizar/cancelar/liberar pela porta; desvio acusado; falha no meio não é engolida |
| `test_b41_porta_unica.py` (PostgreSQL) | 8 | alocações fechadas na finalização e na liberação; cancelar recusado sem efeito; rollback com falha antes/depois de salvar; invariantes antes do commit |
| `test_permissoes.py` | 7 | interface idêntica, sem `__getattr__`/`Any`, política inalterada, cada ação pergunta |
| `test_arquitetura.py` | 7 | AST do ciclo de vida, auto-detecção, `Operacao` sem `interromper`/`mudar_estado`, ausência de ciclos entre módulos |
| `test_invariantes_escopo.py` | 6 | verificação restrita às operações dadas |
| `test_invariantes_aplicacao.py` | 4 | commit/rollback do mecanismo |
| `test_chegada_triagem.py` | 4 | triagem sem `Recursos` |
| `test_fluxo.py` | 1 | (o renomeado) |

**Testes de mutação.** Para provar que os testes novos protegem de verdade, 17 defeitos foram injetados um a um (setter de estado, `reconstituir` sem validação, finalizar/liberar sem soltar recursos, `interromper` de volta em `Operacao`, `mudar_estado` público, `__getattr__` de volta, proxy sem a pergunta, linha nova na política, triagem importando `Recursos`, mecanismo de invariantes sem conferir/sem rollback/sem escopo...). **Os 17 foram detectados.** Um mutante (`liberar_caminhao` sem soltar recursos) a princípio sobreviveu, porque nos fluxos válidos os recursos já estão livres; foi escrito o teste que cobre essa defesa em profundidade e ele passou a ser pego.

---

## 8. Resultados

Ambiente: Python 3.12.3, PostgreSQL 16.15, SQLAlchemy 2.0.57, Alembic 1.20.1, psycopg 3.3.9, pytest 9.2.0, ruff 0.17.5, mypy 2.4.1.

| Verificação | Resultado |
|---|---|
| `pytest` (suíte completa, PostgreSQL real) | **915 passed** |
| `ruff check .` | **All checks passed** |
| `mypy` (configuração do projeto, pasta `app`) | **Success: no issues found in 57 source files** |
| `mypy .` (inclui `tests/`) | 30 erros em 11 arquivos — **o mesmo conjunto de 30 que a base `66e1202` já tinha** (conferido linha a linha); a B4.1 não introduziu nenhum |
| Matriz de versões | ver abaixo |

**Matriz de versões** (venvs novos instalados a partir de `server/`):

| Python | SQLAlchemy | Alembic | psycopg | pytest | mypy |
|---|---|---|---|---|---|
| 3.10.20 | 2.0.57 | 1.20.1 | 3.3.9 | 915 passed | limpo (57 arquivos) |
| 3.11.18 | 2.0.57 | 1.20.1 | 3.3.9 | 915 passed | limpo |
| 3.12.3 | 2.0.57 | 1.20.1 | 3.3.9 | 915 passed | limpo |
| 3.13.18 | 2.0.57 | 1.20.1 | 3.3.9 | 915 passed | limpo |
| 3.10.20 (**piso**: SA 2.0.50, Alembic 1.18.0, psycopg 3.2.1) | 2.0.50 | 1.18.0 | 3.2.1 | 915 passed | limpo |

Observação: `ruff format --check .` aponta 1 arquivo (`tests/unit/test_arquitetura.py`) que **já estava** sem formatar na base; a B4.1 adicionou código a esse arquivo sem reformatar o que já existia, para não misturar mudança de estilo com a tarefa.

---

## 9. Comparação com a linha de base de 812 testes

- Base `66e1202`: **812** testes. B4.1: **915** = 812 − 1 (renomeado) + 104 novos.
- **Nenhuma cobertura foi removida.** Os testes antigos que escreviam estado diretamente foram **adaptados**, não apagados: passam a usar as ações do domínio (`ocupar`, `liberar`, `registrar_entrada_no_patio`...) ou o helper `corromper`, que é o único lugar de teste que grava estado contornando as regras (necessário para testar `verificar_invariantes` e a persistência com objetos já corrompidos) e fica fácil de achar.
- Testes de arquitetura mantidos e ampliados: domínio sem FastAPI/SQLAlchemy/infra; aplicação sem infra; ninguém fora do domínio chama o ciclo de vida direto; **sem dependência circular** entre módulos; mapeadores continuam sendo a fronteira domínio↔ORM (`reconstituir`).

---

## 10. Limitações e pendências (não resolvidas por esta etapa)

1. **Atributos de identidade e de cadastro continuam públicos e mutáveis**: `Operacao.caminhao/motorista/carga/tipo/chegada_em/exige_inspecao`, `Area.nome/refrigerada/autorizada_carga_perigosa`, `Vaga.codigo/area`, `Doca.codigo/tipo`, `Equipamento.nome/tipos_compativeis/aceita_carga_fragil`. A A-01 pedia o **estado**; estes não têm ciclo de vida a proteger, mas podem ser congelados depois.
2. **`Ocorrencia` continua com estado público** (`estado`, `resolvida_em`...) e `Operacao.registrar_evento` é público (acrescenta eventos livremente). Fora das 5 correções.
3. **`Recursos` expõe listas mutáveis** (`recursos.vagas.append(...)`), usadas por montagem de cenário e pelos mapeadores.
4. **A regra de AST confere nomes de método, não tipos**: `interromper` só é permitido quando o receptor se chama `servico`, `servicos`, `protegido` ou `self`. Um caso de uso que desvie com outro nome de variável poderia passar; a revisão de código da B5 deve olhar isso, e `confirmar_se_consistente` é a segunda defesa.
5. **`ServicoDeTriagem` ainda não é envolvido pelo Proxy de função** (decisão da D4). Hoje a triagem é livre, como antes.
6. **O mecanismo de invariantes ainda não é usado por nenhum caso de uso** (não existem; B5). Está testado de ponta a ponta contra o PostgreSQL, mas só será aplicado quando os casos de uso forem escritos.
7. Se a falha no meio de uma ação ocorrer **depois** de a operação ter mudado e **antes** de os recursos serem liberados, os objetos em memória ficam pela metade. A proteção é da unidade de trabalho: descartar o que foi lido e desfazer a transação (testado). O domínio não tenta restaurar objetos.
8. Fora do escopo, **não tratados**: M-04, M-05, M-06, M-07, B-01, B-02, B-03, B-04, B-05.

---

## 11. Confirmação: a B5 não foi iniciada

Não foram criados casos de uso, rotas, endpoints, DTOs, autenticação, seeds, Docker Compose, validação de documentação, chegada/cadastro por API, dashboard, relatórios nem integração com o Front. As mudanças ficaram em `domain/`, em um módulo de `application/` (contrato de invariantes) e nos mapeadores.

---

## 12. Confirmação: nada fora de `server/` foi alterado, sem commit nem push

- Todas as alterações estão em `server/` (lista na seção 6).
- Não foram tocados `frontend/`, arquivos da raiz, `main.py`, `api.py`, `backend` nem `requirements.txt` da raiz, e não houve migração nova.
- **Não foi executado** `git add`, `git commit`, `git push`, `git checkout`/`switch`, `git reset`, `git clean`, alteração de configuração do Git nem manipulação de arquivos `.lock`.
- `git status --short` final (leitura, com `--no-optional-locks`):

```
 M 23 arquivos (9 em server/app e 14 em server/tests)
?? 8 arquivos novos (2 em server/app, 5 em server/tests e este relatório em server/docs)
```

Branch `feat/mvp-backend`, HEAD ainda em `66e1202`, **nenhum arquivo fora de `server/`**, sem `index.lock`. As mudanças estão no diretório de trabalho, **não** preparadas (staged) e **não** commitadas: a revisão e o commit ficam com a usuária.
