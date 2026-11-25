# Etapa 5.1 — Execução das decisões, autenticação, B6–B9 e fechamento

Data: 25/11/2026. Escopo: somente `server/`. Frontend, arquivos legados da raiz e Git não foram
tocados. Este relatório reflete o estado **depois da revisão de fechamento** (seção G).

## A. Decisões aplicadas

| Código | Decisão aplicada |
|---|---|
| D1/D2 | Cada verificação da documentação fica no histórico (`tipo_evento = DOCUMENTACAO`); no máximo uma ocorrência de documentação irregular ABERTA por operação (índice único parcial). |
| D3-T | A transportadora pertence à operação (`operacao.transportadora_id`), com nome único normalizado. |
| D4-M | Motorista reaproveitado pelo documento (único, só letras/dígitos, maiúsculo). O mesmo motorista pode dirigir caminhões diferentes. |
| D5-R | Autenticação por funcionário: Argon2id, JWT HS256, verificação por requisição no banco, bloqueio após 5 falhas (15 min), administrador criado por CLI sem credencial embutida. Responsável vem do token. |
| D3-O | Novo tipo de ocorrência `CAMINHAO_COM_PROBLEMA`. |
| D4-P | Matriz de permissões por função, mínimo privilégio, aplicada no back-end antes de qualquer trava (inclui a triagem). **Revisada no fechamento: iniciar é só do OPERADOR (G.1).** |
| D8 | Códigos de vaga e de doca únicos. |
| D9 | Inspeção guarda responsável autenticado, resultado, data/hora, histórico e relação com a operação. |
| B-13 | Placa canônica (5 a 8 letras/dígitos, sem separadores), única. **Altera a normalização da D7.2**; a migração normaliza placas existentes e funde as que coincidem. |
| AGUARDANDO_LIBERACAO | A operação segue ativa até a liberação efetiva; recursos são liberados ao fim da execução. |
| Preservadas | D5-antigo, D6, D7.1–D7.3, alocação como única fonte de ocupação, `NO_PATIO → EM_OPERACAO`, cancelar em execução exige interromper antes, retomar realoca, interrupções só acrescentam. |

Matriz D4-P vigente: registrar chegada, validar documentação, autorizar entrada, cancelar e
liberar = RECEPCAO, SUPERVISOR, ADMINISTRADOR. Inspeção = INSPETOR, SUPERVISOR, ADMINISTRADOR.
**Iniciar/retomar (e prévia de alocação) = somente OPERADOR.** Interromper e finalizar = OPERADOR,
SUPERVISOR, ADMINISTRADOR. Registrar ocorrência = todos. Resolver ocorrência, manutenção,
interdição = SUPERVISOR, ADMINISTRADOR. Funcionários = ADMINISTRADOR.

## B. Implementações

- **Migração** `0002_identidade_triagem_e_acesso.py` (única, consolidada).
- **Segurança** (`infrastructure/seguranca/`): Argon2id e JWT atrás das portas `ServicoDeSenha` e
  `EmissorDeToken`; `application` não importa `argon2`/`jwt` (teste de arquitetura).
- **Casos de uso**: autenticação, funcionários (último administrador com `FOR UPDATE`), execução,
  ocorrências, manutenção/interdição, consultas (operações, recursos, fila, painel, relatório) e
  demonstração.
- **API**: `/auth/*`, `/employees`, rotas de execução, ocorrências, recursos, fila, painel,
  relatórios; 30 operações em `docs/openapi-v1.json`.
- **CLI** `python -m app.cli`: `migrar`, `criar-administrador`, `redefinir-senha`,
  `carregar-recursos-demonstracao`.
- **Docker**: `Dockerfile` (não root, `HEALTHCHECK`), `docker-compose.yml`, `.dockerignore`.

## C. Testes — matriz final (executada após todas as alterações do fechamento)

PostgreSQL 16 real (nenhum SQLite nem mock de banco). Cada linha é uma execução completa nova, em
ambiente virtual recriado, **incluindo o teste de contrato OpenAPI**.

| Ambiente | Pytest | mypy |
|---|---|---|
| Python 3.10.20 (SQLAlchemy 2.0.58, Alembic 1.20.1, psycopg 3.3.9) | 1452 passed, 0 avisos | limpo, 84 arquivos |
| Python 3.11.18 (idem) | 1452 passed, 0 avisos | limpo, 84 arquivos |
| Python 3.12.3 (idem) | 1452 passed, 0 avisos | limpo, 84 arquivos |
| Python 3.13.18 (idem) | 1452 passed em todas as execuções; 1 aviso intermitente (ver abaixo) | limpo, 84 arquivos |
| Dependências mínimas, Python 3.10 (SQLAlchemy 2.0.50, Alembic 1.18.0, psycopg 3.2.1, argon2-cffi 23.1.0, PyJWT 2.8.0) | 1452 passed, 0 avisos | limpo, 84 arquivos |

Além disso, no ambiente de desenvolvimento (3.12): `ruff check .` limpo, `ruff format --check .`
com 156 arquivos formatados, `mypy` limpo em 84 arquivos.

Cobertura de assuntos: autenticação, autorização (matriz por função, `/auth/me`, negação,
falsificação de token, funcionário inativo, bloqueio), migrações sobre dados reais, constraints,
concorrência (cadastro e alocação), API por rota, regressão B1–B5, arquitetura/invariantes e
correspondência entre a matriz e os casos de uso.

### Avisos (warnings)

- **PyJWT, "HMAC key is 53 bytes long … SHA512"**: vinha do teste de token forjado com HS512
  (`test_algoritmo_diferente_do_fixado_e_recusado`), que assinava com a chave do servidor (53 bytes,
  ≥ 32 como HS256 exige) usando HS512. Era problema do teste, não da configuração de produção: o
  teste agora monta o token HS512 à mão (HMAC-SHA512 com a chave certa) e continua verificando que o
  servidor o recusa. Nenhuma verificação foi desativada; a validação do tamanho mínimo da chave de
  produção (32 caracteres) não foi alterada.
- **Os 2 avisos da execução em 3.10**: não reproduzidos em nenhuma das novas execuções em 3.10
  (matriz e execuções avulsas); um deles era o do PyJWT acima. **O outro não foi identificado.**
- **Pydantic `UnsupportedFieldAttributeWarning` ('alias' com valor 'dados')** — aparece de forma
  intermitente em 3.13 (2 de 5 execuções completas em 3.13 neste fechamento: na matriz e na
  primeira da repetição; as outras 3 foram limpas) e não apareceu nas outras versões. Não há
  `alias` em `app/`. O FastAPI 0.165 suprime esse aviso com `warnings.catch_warnings()`; a
  hipótese (não comprovada) é que esse mecanismo não seja seguro entre threads e os testes de
  concorrência, que usam threads, façam o aviso vazar. Não foi mascarado nem suprimido; fica
  registrado como aviso de terceiros, sem efeito funcional observado.

## D. Estado de B1–B9

B1 a B9 implementadas e testadas. B9 (seeds + Docker): seeds testados; **a imagem Docker não foi
construída** (G.2).

## E. Contrato e impactos no frontend

Ver `docs/contrato-api-v1-frontend.md`. Resumo: login obrigatório (`/auth/login`, Bearer);
`responsavel_id` deixa de ser enviado; transportadora por operação; motorista reaproveitado; novo
tipo de ocorrência; novas rotas de execução. **Mudança do fechamento:** `POST .../start` e
`GET .../allocation-preview` agora respondem **403** `PERMISSAO_NEGADA` para SUPERVISOR e
ADMINISTRADOR (antes, 409); 409 só para conflito de regra (ex.: operador sem habilitação). O Front
deve mostrar "Iniciar/Retomar" apenas a quem tem `iniciar_operacao` em `permissoes`. O frontend não
foi alterado.

## F. Pendências e riscos reais

1. **Docker não validado por build**: sem daemon. Comandos para validar na máquina local estão no
   README ("Validar o Docker na sua máquina").
2. Sem refresh token nem lista de senhas comuns.
3. O relatório carrega as operações finalizadas do período em memória (limite de 366 dias).
4. A migração 0002 funde cadastros e normaliza placas de forma **irreversível** (G.3).
5. Aviso intermitente de terceiros em 3.13 e 1 aviso de 3.10 não identificado (seção C).
6. A prévia de alocação passou a ser só do OPERADOR; o Front que a exibia para a supervisão
   precisa tratar o 403.
7. Habilitação por tipo (carga/descarga) não aparece em `permissoes`; só o servidor a confere.

## G. Revisão de fechamento (25/11/2026)

### G.1 F.1 — permissões × RF03
Base documental: o PDF do cliente ("nem todo funcionário pode executar qualquer operação"), a
auditoria funcional (`start` "exige funcionário com função OPERADOR habilitado") e o domínio
(`Alocador.verificar_operador`). A matriz era a parte que divergia; RF03 não foi alterado. Decisão:
`INICIAR_OPERACAO = {OPERADOR}`. Efeitos: SUPERVISOR/ADMINISTRADOR recebem 403 (permissão) em vez
de 409 (conflito); `/auth/me` e o login passam a listar exatamente a matriz; o domínio continua
recusando quem não é operador mesmo sem o proxy (defesa em profundidade). Interromper/finalizar
continuam abertos à supervisão (o domínio não exige OPERADOR para eles). Testes novos/ajustados:
matriz esperada, "só o operador inicia", supervisor recusado pelo proxy e pelo domínio sem proxy,
API 403 para supervisor e administrador em `/start` e `/allocation-preview` com a operação
inalterada, e `/auth/me` igual à matriz para as cinco funções (só o operador tem `iniciar_operacao`).

### G.2 Docker
O cliente Docker existe, mas **o daemon não está disponível** (`docker build --check` falha ao
conectar ao socket). Nenhuma imagem foi construída. Verificado de fato: `docker compose config`
resolve o compose com variáveis válidas e falha, pedindo `POSTGRES_PASSWORD` e `AUTH_SECRET_KEY`,
sem elas; o pacote, instalado por `pip install .` em ambiente limpo fora da pasta do código, traz as
migrações e executa `migrar` (duas vezes), `criar-administrador --senha-stdin`, sobe o `uvicorn` com
a fábrica, responde `/health` 200, rota protegida 401 e login 200; o comando do `HEALTHCHECK` e o
`CMD` funcionam nesse ambiente. Auditoria estática: Dockerfile, Compose, `.dockerignore`, variáveis
e README coerentes entre si. Ajustes: comentário enganoso do Dockerfile corrigido, `HEALTHCHECK`
adicionado, aviso sobre caracteres especiais em `POSTGRES_PASSWORD` (entra na URL do banco). Não
verificado: `docker build`, `docker compose up`, o `HEALTHCHECK` dentro do contêiner e a imagem
`postgres:16`.

### G.3 Migração 0002
Revisada sem mudar a estratégia (nenhuma falha real encontrada): a transportadora por operação é
preenchida antes das fusões, então a de cada viagem é preservada; referências são movidas antes de
apagar duplicatas (as FKs impedem órfãos); as ocorrências repetidas são resolvidas, não apagadas.
O que mudou foi a honestidade do `downgrade`: o docstring agora lista o que ele **não** restaura
(fusões, normalização, ocorrências resolvidas) e o que **apaga** (`operacao.transportadora_id`,
tabela `credencial` com todos os logins/senhas, `funcionario.ativo`), recomendando cópia do banco.
Teste novo comprova subir-descer sem restauração, sem órfãos, sem `credencial`/`ativo`.
