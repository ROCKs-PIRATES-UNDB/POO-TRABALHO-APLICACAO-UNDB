# Validação funcional no navegador (Etapa 6.1)

Execução em **25/11/2026**, contra o servidor real (FastAPI + PostgreSQL 16, banco **isolado de testes**) e o
front em **build de produção** (`next start`). Cada verificação foi feita pela interface (clicar, preencher,
confirmar) e conferida de volta na API. Os roteiros estão em `tests-e2e/`.

## O que foi executado

| Roteiro | Verificações | Resultado |
|---|---:|---|
| Autenticação e sessão (`auth.js`) | 21 | todas OK |
| Backend indisponível e reconexão (`offline.js`, local; não versionado) | 6 | todas OK |
| Fluxo A: chegada, validações, documentação, inspeção (aprova e reprova), entrada (`fluxoA.js`) | 7 | todas OK |
| Fluxo B: prévia, iniciar, interromper com equipamento quebrado, retomar, concluir, liberar (`fluxoB.js`) | 26 | todas OK |
| Fluxo C, parte 1: retomada com duplo clique, operador sem habilitação (409), cancelar com e sem motivo (`fluxoC.js`) | — | todas OK |
| Fluxo C, parte 2: refrigerada, vaga incompatível, área interditada, equipamentos em manutenção, documentação irregular, placa duplicada (`fluxoC2.js`) | 18 | todas OK |
| Permissões na API: 5 funções × 13 ações + manutenção, interdição e resolver ocorrência (`permissoes-api.js`) | 81 | todas OK |
| Permissões na interface: menu, rota `/funcionarios`, botões por estado, recursos (`permissoes-ui.js`) | 60 | todas OK |
| Relatórios, Funcionários, filtros do Pátio, resolver ocorrência, layout 1280/1024/768/390 px (`telas.js`) | 39 | todas OK |
| Registrar ocorrência (`ocorrencias.js`) | 5 | todas OK |
| Atualização automática com diálogo aberto e ação sobre dado desatualizado (`estabilidade.js`) | 5 | todas OK |

Isso comprova o que foi **executado** nesses cenários, com os dados de teste e a configuração descritos. Não
comprova ausência de defeitos fora deles, desempenho, nem funcionamento em produção.

## Problemas encontrados e corrigidos

1. **Painel, "Vagas do pátio"**: o marcador mostrava `-01` (o código real é `V-01`). Passou a usar `numeroDoRecurso`.
2. **Severidade**: "alta" e "média" apareciam ambas como "Atenção" e "crítica" como "Crítico", o que escondia a severidade real. Os textos agora são os da API (Baixa, Média, Alta, Crítica); o nível visual (cor e ícone) não mudou.
3. **"Ordenado por impacto"** no Painel era impreciso: a ordem é por severidade e, no empate, a mais antiga (a API não fornece métrica de impacto). Agora diz "Mais graves primeiro".
4. **"Tempo médio por etapa"** no Painel: a API não informa média por etapa, então cada etapa exibia "sem média". O título virou "Caminhões por etapa" e o texto repetido foi removido.
5. **Entrada no pátio**: a dica dizia "N vagas livres compatíveis com a carga", mas o Front não verifica compatibilidade (regra do servidor; carga refrigerada em vaga comum recebe 409). A dica agora diz "N vagas livres. O sistema confere se a vaga é adequada à carga ao confirmar."
6. **Dado desatualizado**: depois de um 409 a tela só se corrigia no próximo ciclo (até 30 s). Agora o 409 dispara uma releitura imediata em segundo plano; a mensagem do servidor continua aparecendo no diálogo.
7. **Busca de placa de operação já liberada/cancelada** respondia "Nenhum caminhão na fila", sem dizer que a consulta cobre só operações ativas. A mensagem agora explica.
8. **Teste de integração frágil**: usava uma placa fixa e deixava uma operação ativa, quebrando a segunda execução. Agora usa placa única e libera a operação.

Verificado e **sem defeito**: duplo clique (uma única operação/ocorrência/funcionário), diálogos que permanecem abertos com a mensagem do servidor nos erros, formulários que mantêm os dados após erro, a atualização automática não fecha o diálogo nem apaga o texto digitado, nenhuma rolagem horizontal da página de 390 a 1280 px, console sem erros inesperados (apenas os 409/422 provocados de propósito).

## Limitações do back-end e do contrato que ainda afetam a experiência

- **Sem endpoint global de ocorrências.** As ocorrências só chegam pelo detalhe de cada operação; o Front lista as das operações **ativas**. Uma ocorrência aberta de operação já finalizada continua `ABERTA` no servidor (verificado), não aparece no Painel (o `/dashboard` também a exclui) e não há caminho na interface para consultá-la ou resolvê-la. O relatório conta ocorrências por tipo de todas as operações liberadas no período, então os totais do Relatório e a lista do Painel não se correspondem por desenho.
- **Cancelamento gera uma ocorrência `CANCELAMENTO`**: no Relatório, "Cancelamento" em "Ocorrências por tipo" repete o número de "Canceladas".
- **Sem histórico de operações finalizadas na interface.** A API aceita `GET /operations?estado=FINALIZADO` (sem paginação); não foi criada tela porque o volume crescente exigiria paginação no servidor.
- **Interrupção**: a API aceita interromper em `NO_PATIO` e `AGUARDANDO_RECURSO`; a interface só a oferece em `EM_OPERACAO` (decisão do Front, mantida).
- **Validação antes de permissão**: com corpo inválido o servidor responde 422 mesmo para quem não tem permissão (FastAPI valida o corpo antes). Não afeta a interface, que nunca envia corpo inválido.
- `/patio?caminhao=PLACA` não abre o painel da operação (só `/fila?caminhao=`).
- Habilitação por tipo (carga/descarga) não vem em `permissoes`; só o servidor a confere (409).

## Docker

- `docker compose config` (com variáveis fictícias) valida a sintaxe de `server/docker-compose.yml`.
- Neste ambiente foi possível iniciar o `dockerd`, mas o acesso ao Docker Hub é bloqueado pelo proxy de rede (`registry-1.docker.io`: "no rule or network setting allows this host"). Sem a imagem base (`python:3.12-slim`, `postgres:16`), **a imagem não foi construída e os serviços não foram iniciados**. Nenhuma validação de build, healthcheck do contêiner, migração em contêiner ou fluxo Front ↔ API conteinerizado foi simulada.
- **Pendente**: `docker compose up --build` em uma máquina com acesso ao Docker Hub, `criar-administrador`, login e uma chamada protegida.
