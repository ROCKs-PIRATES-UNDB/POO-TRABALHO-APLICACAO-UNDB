# Integração Front-end ↔ Back-end (Etapa 6)

Fontes: `server/docs/contrato-api-v1-frontend.md`, `server/docs/openapi-v1.json`, `server/docs/etapa-5-1-execucao-decisoes-b6-b9.md`, `server/README.md`. O back-end é a autoridade das regras; o Front só as representa.

## Como rodar

1. Subir o back-end (ver `server/README.md`): PostgreSQL, `python -m app.cli migrar`, `criar-administrador`, `carregar-recursos-demonstracao` e `uvicorn app.main:create_app --factory --port 8000`. `CORS_ORIGINS` deve incluir a origem do Front (`http://localhost:3000`).
2. No Front, definir `NEXT_PUBLIC_API_URL` (em desenvolvimento o padrão é `http://localhost:8000/api/v1`; em build de produção é obrigatória, ver `README.md`) e rodar `npm run dev`.
3. Entrar com o login do administrador criado; os demais funcionários são cadastrados na tela **Funcionários**.

## Arquitetura

| Camada | Pasta | Responsabilidade |
|---|---|---|
| Contrato | `src/api/contrato.ts` | Tipos **gerados** do OpenAPI (`npm run contrato`; `contrato:verificar` acusa desatualização). Não editar à mão. |
| HTTP | `src/api/cliente.ts`, `erros.ts`, `sessao.ts` | Um único ponto de requisição: injeta o `Bearer`, converte erros em `ErroApi` (401/403/409/422/503/rede), descarta a sessão em 401. |
| Serviços | `src/api/servicos/*` | Uma função por endpoint (auth, operações, recursos, gestão, funcionários). |
| Adaptadores | `src/api/adaptadores.ts`, `src/store/terminal-modelo.ts` | Transformam as respostas no modelo de exibição `Terminal` usado pelas telas. Campos que a API não fornece ficam `null`; nada é inventado. |
| Dados | `src/store/terminal-dados.ts`, `carregar-terminal.ts` | Fotografia do servidor (loading, erro, desatualizado), leitura a cada 30 s e releitura forçada após cada ação. |
| Ações | `src/store/acoes.ts` | Uma ação por vez (bloqueia duplo envio), chama a API, relê os dados e emite o aviso de sucesso. |
| Auth | `src/auth/*` | `AuthProvider`, `RotaProtegida`, `permissoes.ts`. |

### Autenticação

- `/auth/login`, `/auth/me`, `/auth/change-password`. A senha nunca é guardada.
- O token fica em `sessionStorage` (`terminal-portuario:sessao`, com `expiraEm`); some ao fechar a aba. Não há refresh token no back-end: ao expirar, volta ao login.
- Ao recarregar, a sessão é restaurada por `/auth/me`. 401/403 limpa a sessão e redireciona a `/login?proximo=…` (apenas destinos internos). Servidor fora do ar mantém o token e mostra "Tentar novamente".
- Trocar a senha devolve sessão nova e invalida as anteriores.

### Autorização

- A UI usa a lista `permissoes` de `/auth/me`, sem matriz duplicada. `PERMISSAO_DA_ACAO` só liga cada ação do servidor (`acoes_permitidas`) à permissão correspondente.
- Um botão aparece habilitado quando **o estado permite** (`acoes_permitidas`) **e a função tem a permissão**. Só o OPERADOR tem `iniciar_operacao` (iniciar, retomar e prévia de alocação).
- Iniciar e retomar também exigem habilitação para o tipo da operação (RF03). `/auth/me` traz `habilitacoes`; `acoesDisponiveis` compara com `op.tipo` e, sem a habilitação, o painel "Próximo passo" mostra o motivo no lugar do botão e não consulta a prévia. O servidor continua recusando (409) se o pedido chegar.
- 403 = falta de permissão; 409 = conflito de regra/estado (a mensagem do servidor é exibida). A decisão final é sempre do servidor.

### Avisos antes de confirmar

- **Liberar caminhão:** o diálogo lista as ocorrências abertas da operação (tipo, gravidade e descrição; `lib/liberacao.ts`) e troca o botão para "Liberar mesmo assim". A liberação não resolve ocorrências: elas continuam abertas em Ocorrências. A ocorrência de cancelamento não entra na lista porque o diálogo já informa o cancelamento e o motivo.
- **Registrar chegada:** o conflito "placa já possui operação ativa" (409) fica ligado à placa enviada e some quando a placa digitada muda (`lib/erro-da-chegada.ts`). Erros que não dependem da placa permanecem até o próximo envio.
- **Funcionários:** ao confirmar com erro, o foco vai para o primeiro campo inválido em "Novo funcionário", "Criar acesso" e "Redefinir senha" (`lib/validacao-de-acesso.ts`).

## Cobertura dos endpoints

Todos os 30 endpoints do OpenAPI têm função em `src/api/servicos/`. Consumidos pelas telas: autenticação, chegada, documentação, inspeção, entrada, prévia, início/retomada, interrupção, cancelamento, finalização, liberação, ocorrências (registrar e resolver), recursos, manutenção, interdição, fila, painel, relatório e funcionários.

## O que a API não fornece

O Front não calcula nem inventa estes dados; as telas os omitem ou mostram "—".

- **Ocorrências globais**: resolvido na Etapa 6.2 com `GET /occurrences` (ver "Ocorrências globais" abaixo). Limites remanescentes: o recurso afetado vem só por tipo (sem o código) e não há nome do responsável pela resolução, só o id.
- **Docas compatíveis** para uma operação (não há consulta; o servidor valida ao iniciar). Para a **vaga** na entrada existe `yard-entry-options` (ver "Vagas compatíveis na entrada").
- **Motivo de espera**, **restrição de doca**, **previsão de fim de manutenção**, **título e métrica de ocorrência**, **operações afetadas**, **duração estimada**, **média por etapa** e **tipos compatíveis por equipamento**.
- **Funcionários**: `/employees` é só do ADMINISTRADOR; os demais perfis veem apenas o próprio nome em "Registrado por".
- **Interrupção** não aceita "recurso envolvido".
- **Habilitação por tipo** (carga/descarga) não vem em `permissoes`; só o servidor a confere (409).
- A **placa** é exibida na forma canônica do servidor (sem hífen).
- Os tempos exibidos (`tempos_minutos`) são calculados no navegador a partir de datas do servidor, apenas para exibição; o relógio é corrigido pela diferença contra `painel.gerado_em`.

## Ocorrências globais (Etapa 6.2)

- Tela `/ocorrencias` (item "Ocorrências" na navegação), `src/components/views/ocorrencias-view.tsx`. Lê `GET /occurrences` por `gestaoApi.listarOcorrencias` (`src/api/servicos/gestao.ts`); tipos gerados em `src/api/contrato.ts` (`OcorrenciaGlobalResposta`, `OcorrenciasResposta`). Sem mocks.
- Filtro por estado na URL (`?estado=ABERTA|RESOLVIDA|todas`, padrão Abertas) e ocorrência selecionada em `?ocorrencia=` (painel lateral `ContextPanel`). Contadores das abas vêm do servidor (`abertas`/`resolvidas`), não de contagem local.
- Resolver reutiliza `AcoesOcorrencia` (`resolve-occurrence` em `store/acoes.ts`, mesmo `POST .../resolve` do painel da operação). O botão só aparece com a permissão `resolver_ocorrencia` de `/auth/me`; sem ela a UI mostra "Somente a supervisão resolve ocorrências." O servidor continua sendo a autoridade (403).
- Após resolver, a lista é relida sem recarregar a página; na aba Abertas o painel fecha, nas demais o item continua à vista já resolvido. Conflito (409, outra pessoa resolveu antes) vira aviso de erro e a lista é relida.
- Paginação: 50 por vez, "Mostrar mais" até esgotar o `total`. Relê a lista a cada atualização do painel (30 s) e após ações.
- Estados tratados: carregando, vazio, filtro sem resultado, erro de comunicação com "Tentar novamente", erro ao resolver, sucesso, sem permissão.

## Finalizadas do dia no Painel (leitura leve)

- O Painel só precisa do total de operações liberadas hoje (`finalizados_hoje`). `store/carregar-terminal.ts` o lê em `GET /reports/finalized-count?de=&ate=` (`gestaoApi.consultarFinalizadas`), que devolve `{ de, ate, finalizadas }` com o mesmo `finalizadas` do relatório para o mesmo período, sem calcular os demais indicadores. O carregamento inicial, o ciclo de 30 s e a releitura após ações usam essa consulta; o Terminal não chama `/reports/summary`.
- A página `/relatorios` continua em `GET /reports/summary` (`gestaoApi.consultarRelatorio`) com os 10 indicadores. As médias do relatório não alimentam mais o modelo do Terminal (`tempos` só tem `media_por_etapa_minutos`, sempre vazio: a API não informa média por etapa).

## Detalhe das operações ativas no Terminal (leitura em lote)

O Terminal precisa do detalhe de cada operação ativa (histórico, ocorrências, inspeções, carga, motorista, vaga/doca/equipamento da viagem). Há três leituras de operação, cada uma com um papel:

| Leitura | Endpoint | O que traz | Quem usa |
|---|---|---|---|
| Resumo | `GET /operations` (`operacoesApi.listarOperacoes`) | `OperacaoResumo`: placa, transportadora, motorista (nome), tipo, características, estado, chegada, **contagem** de ocorrências abertas, ações permitidas | Disponível no serviço; o carregamento do Terminal **não** o usa mais |
| Detalhe individual | `GET /operations/{id}` (`operacoesApi.consultarOperacao`) | `OperacaoResposta` completa de UMA operação | Consultas específicas, como abrir uma operação anterior (`painel-operacao-anterior.tsx`), e as ações |
| Detalhe em lote | `GET /operations/active-details` (`operacoesApi.listarDetalhesDasOperacoesAtivas`) | `OperacaoResposta[]`: o mesmo detalhe individual, de TODAS as operações ativas, em uma consulta | `store/carregar-terminal.ts`, a única fonte de `operacoes` do Terminal |

- As operações "ativas" e a ordem (chegada mais antiga primeiro) são as de `GET /operations`; cada item do lote é idêntico ao de `GET /operations/{id}` (o back-end tem testes de paridade). Lista vazia quando não há ativas. Qualquer usuário autenticado lê; não há regra por função.
- O carregamento usa o lote em vez de um `GET /operations/{id}` por operação ativa (evita o N+1): cada ciclo faz 6 leituras paralelas, **independentes do número de operações**: recursos, painel, fila, lote de detalhes, contagem de finalizadas e ocorrências abertas (mais `GET /employees` para o administrador).
- Os ciclos continuam os mesmos: carga inicial, a cada 30 s com a aba visível, ao voltar para a aba e após cada ação (releitura forçada). Leituras simultâneas sem `forcar` compartilham a leitura em andamento. Todas as telas leem a mesma fotografia (`terminal-dados.ts`); navegar entre elas não consulta a API.
- Erro no lote segue o fluxo de qualquer leitura: o carregamento rejeita com `ErroApi` e a fotografia mantém os últimos dados com o aviso de desatualizados.

## Pendências de operações finalizadas no Painel

- Indicador secundário logo abaixo do título de "Atenção agora": `N pendências de operações finalizadas →` (link para `/ocorrencias`) e "Não fazem parte do fluxo operacional atual.". Conta **ocorrências** (não operações) com estado `ABERTA` cuja operação está `FINALIZADO`. Some somente quando a contagem é completa e zero (sem espaço reservado); numa leitura parcial sem achados ele permanece, como verificação incompleta (ver abaixo). Visível a qualquer perfil que acesse o Painel; não oferece ação, só leva à tela global.
- Não entra no contador nem na lista de "Atenção agora", que continuam só com operações ativas. Consultar e resolver essas pendências continua sendo feito em `/ocorrencias` (resolver exige a permissão `resolver_ocorrencia`; o servidor decide).
- Origem: mesma `GET /occurrences?estado=ABERTA&limite=500` da tela global, lida junto do ciclo de atualização do Painel (30 s, sem polling próprio) em `store/carregar-terminal.ts`; a contagem filtra `operacao.estado` da própria resposta (`lib/pendencias-finalizadas.ts`). Com mais abertas do que a página traz (500), a contagem é parcial: o texto vira "pelo menos N …" (mínimo comprovado, nunca total exato nem "mais de N"); e se nenhuma finalizada aparece na página incompleta, o indicador não some: mostra "Pendências de operações finalizadas não verificadas por completo" (zero só é afirmado com contagem completa).
- Falha nessa consulta não derruba o Painel nem vira zero: mostra o aviso discreto "Não foi possível verificar as pendências de operações finalizadas." até a próxima atualização.

## Motorista pelo documento no registro de chegada

Ao sair do campo **Documento do motorista**, o formulário de chegada (`form-chegada.tsx`) procura o motorista já cadastrado com aquele documento e, se existir, preenche o nome.

- **Endpoint:** `GET /drivers/lookup?documento=` (`motoristasApi.buscarMotoristaPorDocumento`), só leitura. Busca **exata** pelo documento normalizado no servidor (a mesma normalização da regra D4-M); não há busca parcial. Resposta `{ motorista: { id, nome, documento } | null }`: documento sem cadastro é **HTTP 200 com `motorista: null`**, não erro. Exige a permissão de registrar chegada (recepção, supervisão, administração); sem token, 401; sem a permissão, 403; documento vazio ou sem letras/dígitos, 422.
- **Nome do cadastro prevalece:** com motorista encontrado, o campo Motorista recebe o nome do cadastro mesmo que outro nome tenha sido digitado antes, e aparece o aviso discreto sob o campo ("Nome preenchido/atualizado/conforme o cadastro existente."). Sem cadastro, o nome segue livre.
- **Só apoio de tela:** o cadastro e o reaproveitamento continuam exclusivamente no registro da chegada (`POST /operations`, D4-M: mesmo documento = mesmo cadastro, o nome gravado permanece). O Front não valida CPF/CNH nem duplica essa regra; a "chave" de `lib/motorista-por-documento.ts` serve só para não repetir consultas.
- **Quando consulta:** ao sair do campo (não a cada tecla), uma consulta por vez, sem repetir o mesmo documento (em qualquer grafia) e só para quem tem a permissão de registrar chegada. Alterar o documento aborta a consulta em andamento (`AbortController`), descarta respostas antigas e limpa o nome que o próprio sistema tinha escrito (ele pertence ao documento anterior); um nome digitado ou editado pela pessoa permanece. Falha (rede, 403, 5xx) não preenche nada e não impede o registro.
- **Preenchimento pela placa** continua igual (só completa campos vazios). Ele não dispara a consulta: o nome vem da operação ativa daquela placa.
- **Log:** o documento vai na query string, então o servidor mascara `documento=` nos logs de acesso (`***`) e nenhum erro devolve o valor enviado.

## Sugestões de transportadora pelo histórico do motorista

Com o motorista identificado, o campo **Transportadora** do formulário de chegada oferece até 5 transportadoras que ele já usou. É só ajuda de preenchimento: o campo continua de texto livre e a transportadora da viagem segue sendo decidida pelo servidor (`POST /operations`, D3-T).

- **Endpoint:** `GET /drivers/{motorista_id}/carriers` (`motoristasApi.listarTransportadorasDoMotorista`), só leitura, **pelo `id` do motorista** (o de `/drivers/lookup`; o documento não viaja de novo). Resposta `{ transportadoras: [{ id, nome, ocorrencias }] }`. O servidor conta **só operações não canceladas**, ordena por frequência (empate: operação mais recente; depois nome e `id`), limita a 5 e agrega no banco. Sem histórico válido **ou motorista inexistente**: **HTTP 200 com lista vazia**. Exige a permissão de registrar chegada; sem token, 401; sem a permissão, 403; `id` que não é UUID, 422.
- **Origem do `id`:** (1) o resultado da consulta por documento (Melhoria 1, `motorista.id`); (2) a placa de um caminhão já conhecido: os dados da operação em andamento já trazem `caminhao.motorista.id`, então não há consulta extra, e só vale se o documento do formulário é o desse motorista (`lib/transportadoras-do-motorista.ts`, `motoristaIdDaPlaca`). Alterar o documento descarta o motorista identificado e as sugestões.
- **Quando carrega e quando aparece:** carrega em segundo plano assim que o motorista é identificado (sem repetir o mesmo motorista; trocar de motorista aborta a consulta anterior e descarta respostas atrasadas). A lista só aparece com o campo Transportadora **focado**; se a resposta chegar com o campo já focado (Tab saindo do Documento), ela abre nesse momento. Sem histórico, sem permissão ou com a consulta falhando, o campo funciona como sempre, sem aviso de erro.
- **Sugestões vinculadas ao motorista:** cada conjunto guarda o `id` que o originou e só é exibido para o motorista vigente; as de um motorista anterior nunca aparecem para o atual.
- **A placa não é sobrescrita:** a transportadora preenchida pela placa continua como estava; as sugestões só oferecem alternativas. Trocar de motorista também não apaga o texto da transportadora.
- **Filtro local:** correspondência parcial pelo conteúdo, sem diferenciar maiúsculas nem acentos. Sem correspondência, ou quando a única opção que sobra já é o texto digitado, a lista some. A seleção só ocorre por clique ou por Enter sobre uma opção destacada; nada é selecionado sozinho (nem a mais frequente).
- **Teclado e acessibilidade:** campo com `role="combobox"` (`aria-expanded`, `aria-controls`, `aria-activedescendant`) e lista `role="listbox"`. ↓/↑ destacam (circular), Enter seleciona só com opção destacada (sem destaque, envia o formulário normalmente), Esc fecha a lista sem fechar o painel, Tab fecha sem selecionar. Clique e toque não perdem o foco do campo antes da seleção.
- **Arquivos:** lógica em `lib/transportadoras-do-motorista.ts` (carregador, vínculo com o motorista) e `lib/lista-de-sugestoes.ts` (filtro e teclado), com testes; componente `components/terminal/campo-com-sugestoes.tsx`; hook `use-transportadoras-do-motorista.ts`.

## Sugestões de descrição da carga pelo histórico

O campo **Descrição da carga** do formulário de chegada oferece descrições já usadas. É só ajuda de preenchimento: o campo continua de texto livre (limite de 120 caracteres, como antes), escolher uma sugestão apenas escreve o texto no campo (não preenche nem altera características, tipo ou qualquer outro campo) e a descrição enviada é sempre a que está no campo.

- **Endpoint:** `GET /operations/cargo-descriptions` (`operacoesApi.listarDescricoesDeCarga`), só leitura, sem parâmetros. Resposta `{ descricoes: string[] }` (sem contagem). O servidor lê `operacao.descricao_carga`, **ignora operações canceladas**, agrupa **sem diferenciar caixa nem espaços** nas pontas/repetidos (acentos **não** são normalizados), devolve a **grafia original mais recente** de cada grupo, ordena por frequência (empate: uso mais recente; depois a chave normalizada), descarta descrições com **mais de 120 caracteres**, limita a **50** e agrega no banco. Sem histórico: **HTTP 200 com lista vazia**. Exige a permissão de registrar chegada; sem token, 401; sem a permissão, 403. Declarada antes de `/operations/{id}`.
- **Quando carrega:** **uma vez**, ao montar o formulário, e só para quem tem a permissão de registrar chegada (`useDescricoesDeCarga`); não há requisição por tecla. Desmontar (ou perder a permissão) aborta a consulta e descarta a resposta tardia. Falha (rede, 403, 5xx) não sugere nada e não gera aviso.
- **Filtro e limite local:** `sugestoesDeDescricao` filtra pelo trecho digitado (sem diferenciar caixa nem acentos, o mesmo filtro do campo Transportadora) e mostra no máximo **5**, na ordem do servidor. Campo vazio e focado mostra as 5 mais relevantes; sem correspondência, ou quando a única opção é o próprio texto, a lista some.
- **Interação:** reaproveita `CampoComSugestoes` sem alterações (setas circulares, Enter só com opção destacada, Esc fecha só a lista, Tab fecha sem selecionar, mouse e toque sem perder o foco, ARIA de combobox).
- **Arquivos:** `lib/descricoes-de-carga.ts` (filtro, corte e carregador com cancelamento), hook `components/terminal/use-descricoes-de-carga.ts`, serviço em `api/servicos/operacoes.ts`, integração em `form-chegada.tsx`, com testes.

## Vagas compatíveis na entrada

Ao autorizar a entrada, a lista de vagas mostra o que o servidor diz sobre cada vaga **para a carga daquela operação**: todas aparecem, e as que não servem ficam desabilitadas, com o motivo escrito sob o código. O front não decide nada disso.

- **Endpoint:** `GET /operations/{id}/yard-entry-options` (`operacoesApi.opcoesDeEntrada`, aceita `AbortSignal`), só leitura e sem trava. Resposta `{ vagas: [{ vaga_id, codigo, area, disponivel, motivo }] }`; `motivo` é o **primeiro** motivo do domínio (`Ocupada`, `Em manutenção`, `Indisponível`, `Área interditada`, `Área sem refrigeração`, `Área não autorizada para carga perigosa`) e `null` quando `disponivel`. Mesma permissão de autorizar a entrada (401/403/404); **409** se a operação não está liberada para entrada.
- **Autoridade:** a lista é um retrato. Quem decide é `POST .../yard-entry`, que revalida sob trava e pode recusar (409) se algo mudou. O texto do 409 traz o motivo (`Vaga indisponível ou inadequada para a carga. Motivo: Ocupada.`) e é mostrado como vem.
- **Quando carrega:** ao abrir o formulário de entrada (`useOpcoesDeEntrada`), **só para aquela operação**; não há consulta para todas as operações na montagem do terminal. Relê em silêncio quando o terminal é atualizado e depois de um 409. Trocar de operação ou fechar cancela a consulta e descarta a resposta tardia.
- **Áreas compartilháveis:** a carga comum pode aparecer como compatível com vagas de áreas especiais (autorizadas para perigosa ou refrigeradas), sempre depois das convencionais na lista; carga perigosa e refrigerada só veem como compatíveis as vagas de área autorizada e refrigerada. A regra é do servidor; o front só apresenta.
- **Seleção:** vem marcada a primeira vaga **compatível na ordem recebida do servidor** (a de preferência do domínio; nunca uma desabilitada); se a escolhida deixa de servir após uma releitura, cai na primeira compatível. Sem nenhuma, nada fica marcado, a mensagem "Nenhuma vaga compatível disponível no momento" aparece acima de uma lista só de vagas desabilitadas com o motivo, e **Autorizar entrada** fica desabilitado.
- **Carregando e falha:** enquanto consulta, aviso no lugar da lista (nada de opções antigas, e confirmar fica desabilitado). Se a consulta falha, mensagem com **Tentar novamente**; as vagas **não** são liberadas por falta de resposta.
- **Teclado e acessibilidade:** grupo de botões de rádio (`GrupoEscolha` e `Escolha`) com `<input type="radio" disabled>` nas indisponíveis: as setas pulam as desabilitadas, o leitor de tela as lê como indisponíveis, e a situação ("Compatível"/"Indisponível") e o motivo estão em texto, não só na cor.
- **O botão "Próximo passo":** não depende de saber se há vaga (isso exigiria consultar todas as operações); abre o formulário, que mostra o estado.
- **Arquivos:** `lib/opcoes-de-entrada.ts` (detalhe de cada vaga, vaga marcada, carregador com cancelamento), `components/terminal/campo-de-vaga.tsx` (estados da lista), hook `use-opcoes-de-entrada.ts`, adaptador `adaptarOpcoesDeEntrada` e serviço em `api/servicos/operacoes.ts`, com testes ao lado.

## Observações sobre o contrato

- Retomada é reconhecida no Front por `estado === AGUARDANDO_RECURSO && iniciada_em !== null`; a resposta de `start` traz `retomada` e o teste de integração confirma que `iniciada_em` é preservado.
- Mudar a senha do próprio usuário mata os tokens anteriores (incluindo os de outras abas) — comportamento esperado.
- **Tipo da ocorrência de uma interrupção (limitação conhecida):** `POST /operations/{id}/interrupt` registra a ocorrência como `EQUIPAMENTO_QUEBRADO` (com `equipamento_quebrado`) ou `ATRASO`. Nenhum dos tipos existentes é definido como de interrupção, e a classificação é do back-end, então a tela mostra o tipo que o servidor devolve ("Atraso" nas interrupções comuns). O motivo informado fica na descrição da ocorrência e aparece nos detalhes dela, além do histórico. O rótulo só muda quando a equipe definir a regra (um tipo para interrupção ou outro critério) no back-end.

## Testes

- `npm test`: 97 unitários (cliente HTTP, erros, sessão, adaptadores, permissões, validação, ações, modelo, rótulos). Mocks de `fetch` ficam só em `src/testes/`.
- `npm run test:integracao`: 44 testes contra o back-end real em PostgreSQL (login, `/auth/me`, 401/403/409, **matriz função × ação: o que a UI oferece coincide com o que o servidor aceita**, fluxo completo chegada→liberação, retomada, ocorrências, manutenção/interdição, fila, relatório, funcionários, `carregarRespostas` + `montarTerminal`). Variáveis: `NEXT_PUBLIC_API_URL`, `TESTE_ADMIN_LOGIN`, `TESTE_ADMIN_SENHA`. Cria funcionários e operações próprios (logins e placas únicos por execução; pode ser repetido) e **não** deve ser apontado para um banco de produção.
- `tests-e2e/`: roteiros no navegador (Playwright) contra o servidor real, fora de `npm test` e do CI; ver `tests-e2e/README.md`. Resultado da Etapa 6.1 em `docs/validacao-e2e-etapa-6-1.md`; da 6.2 em `ocorrencias-globais.js` (ver `../server/docs/etapa-6-2-ocorrencias-globais.md`).
- Não coberto por testes automatizados no CI: renderização dos componentes (não há testes de componente no projeto); essa camada é verificada pelos roteiros E2E.
