# Contrato da API v1 para o Front-end (autenticação e execução)

Documento de integração. O contrato completo e atual é o OpenAPI gerado pela própria API
(`/api/v1/openapi.json`; uma cópia versionada está em `docs/openapi-v1.json`). Este texto só reúne o que
**muda** para o Front e o que ele precisa fazer. Nada aqui altera o Front: é o que ele deve
implementar quando for integrar.

## 1. Login e sessão (D5-R)

1. `POST /api/v1/auth/login` com `{"login": "...", "senha": "..."}`.
   - 200: `{access_token, token_type: "bearer", expires_in, expires_at, usuario: {id, nome, funcao, habilitacoes, permissoes[]}}`.
   - 401 `NAO_AUTENTICADO` ("Login ou senha inválidos."): mensagem única para login inexistente, senha errada, conta bloqueada por tentativas e funcionário inativo. Não dá para o Front distinguir (de propósito).
   - 422: corpo inválido. 503 `AUTENTICACAO_NAO_CONFIGURADA`: servidor sem chave de assinatura.
2. Enviar `Authorization: Bearer <access_token>` em **todas** as chamadas, exceto `GET /health` e `POST /auth/login`.
3. `GET /auth/me` devolve o usuário e as `permissoes` (nomes das ações que a função pode executar). Use para mostrar/esconder botões. A decisão final é do servidor (403).
4. 401 em qualquer rota (token ausente, malformado, vencido, de senha trocada ou de funcionário desativado): descartar o token e voltar ao login. O token vale `expires_in` segundos (padrão 8 h); não há refresh token (decisão: relogar).
5. 403 `PERMISSAO_NEGADA`: autenticado, mas a função não pode a ação (ou o funcionário está inativo). Mensagem pronta para exibir.
6. `POST /auth/change-password` `{senha_atual, nova_senha}` devolve **uma sessão nova** (os tokens antigos morrem). Senha atual errada = 422 (e não 401, para o Front não confundir com sessão expirada). Política da senha: 12 a 128 caracteres, diferente do login.
7. Bloqueio: 5 senhas erradas seguidas bloqueiam o login por 15 min (configurável). Ainda assim a resposta é o 401 genérico.
8. CORS: o cabeçalho `Authorization` é permitido para as origens configuradas.

## 2. O que deixou de ser enviado

- **`responsavel_id` não existe mais em nenhum corpo.** O responsável é a pessoa autenticada. Quem enviar o campo recebe 422 (campo desconhecido).
- As respostas continuam trazendo `responsavel_id` nos eventos, inspeções e ocorrências (quem fez).

## 3. Funções e permissões (D4-P, aplicadas no servidor)

| Ação | Funções |
|---|---|
| registrar_chegada, validar_documentacao, autorizar_entrada, cancelar, liberar_caminhao | RECEPCAO, SUPERVISOR, ADMINISTRADOR |
| registrar_inspecao | INSPETOR, SUPERVISOR, ADMINISTRADOR |
| iniciar_operacao (inclui retomar e `GET .../allocation-preview`) | **somente OPERADOR** |
| interromper, finalizar_operacao | OPERADOR, SUPERVISOR, ADMINISTRADOR |
| registrar_ocorrencia | todas |
| resolver_ocorrencia, alterar_manutencao, alterar_interdicao | SUPERVISOR, ADMINISTRADOR |
| adicionar_vagas, adicionar_docas, adicionar_equipamentos, desativar_recurso (RF10, capacidade) | ADMINISTRADOR |
| gerenciar_funcionarios | ADMINISTRADOR |

Iniciar (ou retomar) uma operação é **só do OPERADOR** (RF03: "nem todo funcionário pode executar
qualquer operação"). SUPERVISOR e ADMINISTRADOR recebem **403** `PERMISSAO_NEGADA` em `/start` e em
`/allocation-preview`, e a operação não muda. Um OPERADOR sem habilitação para o tipo (carga ou
descarga) recebe **409** `REGRA_VIOLADA`. Regra para o Front: **403 = falta de permissão da função**
(esconda a ação); **409 = conflito de estado ou de regra** (mostre a mensagem). A lista
`permissoes` de `/auth/me` e do login é exatamente a matriz acima (testado por função): só quem tem
`iniciar_operacao` na lista deve ver o botão "Iniciar/Retomar". A habilitação por tipo não é uma permissão: `/auth/me` e o login a trazem em `habilitacoes`
(`carga`, `descarga`). O Front compara `habilitacoes` com o `tipo` da operação e, sem a habilitação,
não oferece "Iniciar/Retomar" e informa o motivo; o servidor continua conferindo (409).

### Compatibilidade da carga com vagas e docas

- Toda carga: área **não interditada**.
- Carga **refrigerada**: só área refrigerada. Carga **perigosa**: só área autorizada para carga perigosa. Essas restrições são rígidas e não têm exceção.
- **Áreas autorizadas para perigosa são compartilháveis**: ser autorizada permite receber carga perigosa, mas não reserva a área a ela. A carga **comum** também pode ocupar vagas especiais (autorizadas ou refrigeradas), porém **só quando não há vaga convencional livre**: as vagas de áreas sem característica especial vêm antes, tanto na lista de `yard-entry-options` quanto na escolha automática do `start`.
- **Docas**: elegível é a doca livre, de área adequada à carga e de tipo igual ao da operação **ou sem tipo** (doca de tipo contrário nunca serve). Entre as elegíveis, a escolha (`allocation-preview` e `start`, a mesma) segue a ordem: (1) área sem característica especial antes das especiais; (2) dentro de cada nível de área, doca do tipo da operação (descarga/carregamento) antes da doca sem tipo; (3) pelo código. A ordem só prioriza: sem doca preferível livre, as demais elegíveis são usadas, e carga perigosa e refrigerada continuam restritas às áreas autorizadas e refrigeradas.

## 4. Mudanças em respostas existentes

- `OperacaoResposta` ganhou `transportadora` (a **desta viagem**, D3-T; pode diferir da do cadastro do caminhão em `caminhao.transportadora`), `doca` e `equipamento` (`null` fora da execução).
- `POST /operations` (chegada) ganhou `motorista_ja_cadastrado` (D4-M: motorista reaproveitado pelo documento; o nome enviado agora **não** substitui o gravado) e `transportadora_difere_do_cadastro`.
- `documento` do motorista e `placa` são normalizados (D4-M, B-13): placa em maiúsculas sem espaço, ponto, sublinhado ou hífen; documento só com letras e dígitos. A resposta traz a forma canônica.
- `POST /operations/{id}/documentation` aceita `observacao` (D2). Reprovação de inspeção mantém a operação em `AGUARDANDO_INSPECAO` (D1).
- Novo tipo de ocorrência `CAMINHAO_COM_PROBLEMA` (D3-O): só registro, não muda estado nem bloqueia etapa.
- `AGUARDANDO_LIBERACAO` continua sendo operação **ativa** (o caminhão ainda está no terminal); só `release` a leva a `FINALIZADO`. Nesse estado `vaga`, `doca` e `equipamento` já são `null`.

## 5. Rotas novas

| Rota | Quem | Observação |
|---|---|---|
| `GET /drivers/lookup?documento=` | recepção+ (a permissão de registrar chegada) | motorista **já cadastrado** com o documento, só leitura (apoio ao registro da chegada). Igualdade exata do documento normalizado (D4-M: letras e dígitos, em maiúsculas; sem busca parcial). Resposta `{motorista: {id, nome, documento} | null}`: **200 com `motorista: null`** quando não há cadastro. 401 sem token; 403 sem a permissão (conferida antes de ler o cadastro); 422 se o documento for vazio ou sem letras/dígitos (o valor enviado não volta na resposta). Não cria nem altera cadastro: quem decide reaproveitar ou criar o motorista continua sendo `POST /operations`. O servidor mascara `documento=` nos logs de acesso |
| `GET /drivers/{motorista_id}/carriers` | recepção+ (a permissão de registrar chegada) | até **5** transportadoras do histórico do motorista, para **sugerir** no campo Transportadora do registro da chegada (nunca restringe: o campo continua livre). Só leitura, pelo `id` do motorista (o de `/drivers/lookup`; o documento não viaja de novo). Resposta `{transportadoras: [{id, nome, ocorrencias}]}`. Conta só operações **não canceladas** (`cancelada = false`); ordem: mais ocorrências primeiro, empate pela operação mais recente, depois nome (sem diferenciar caixa) e `id`. A agregação e o limite (fixo em 5, sem parâmetro) são do banco. Motorista sem histórico válido **ou inexistente**: **200 com lista vazia**. 401 sem token; 403 sem a permissão (conferida antes da consulta); 422 se o `id` não for um UUID |
| `GET /operations/cargo-descriptions` | recepção+ (a permissão de registrar chegada) | até **50** descrições de carga já usadas, para **sugerir** no campo Descrição da carga do registro da chegada (nunca restringe: o campo continua livre). Só leitura, sem parâmetros (o filtro pelo texto digitado é do frontend). Resposta `{descricoes: [string]}`, sem contagem. Agrupa ignorando caixa e espaços nas pontas/repetidos (acentos **não** são normalizados) e devolve a grafia **original mais recente** de cada grupo. Conta só operações **não canceladas**; descrições com mais de **120** caracteres ficam de fora; ordem: mais ocorrências primeiro, empate pela mais recente, depois a chave normalizada. A agregação e o limite (fixo) são do banco. Sem histórico: **200 com lista vazia**. 401 sem token; 403 sem a permissão (conferida antes da consulta). Declarada antes de `/operations/{operacao_id}` |
| `GET /operations/{id}/yard-entry-options` | recepção+ (a permissão de autorizar a entrada) | as vagas e se a **carga desta operação** pode entrar em cada uma **agora**, para a tela de entrada desabilitar o que não serve e dizer por quê. Só leitura, **sem trava**: é um retrato, e quem decide é `POST .../yard-entry`. Resposta `{vagas: [{vaga_id, codigo, area, disponivel, motivo}]}`, na **ordem de preferência** do domínio (vagas de áreas sem característica especial primeiro; depois as de área refrigerada ou autorizada para carga perigosa; no empate, pelo código). A ordem só prioriza: **nenhuma vaga é escondida ou bloqueada por ela**, e sem vaga convencional livre as especiais compatíveis continuam disponíveis. O início da operação (`start`, `allocation-preview`) escolhe a vaga pela mesma ordem; `disponivel` é a compatibilidade com a carga (não só "fisicamente livre") e `motivo` é o **primeiro** motivo do domínio (`null` se disponível): `Ocupada`, `Em manutenção`, `Indisponível`, `Área interditada`, `Área sem refrigeração`, `Área não autorizada para carga perigosa`. É a mesma função que `yard-entry` usa, então nenhuma regra é repetida. 401 sem token; 403 sem a permissão (conferida antes de abrir a operação); 404 operação inexistente; **409** se a operação não está liberada para entrada (fora de `AGUARDANDO_ENTRADA`, ou inspeção obrigatória sem aprovação). Não confundir com `allocation-preview` (só operador, prévia do **início**). `POST .../yard-entry` continua 409 no mesmo formato `{codigo, detail}`, agora com o motivo no texto: `Vaga indisponível ou inadequada para a carga. Motivo: Área sem refrigeração.` (mesmo prefixo de antes; `detail` é para mostrar, não para comparar) |
| `POST /operations/{id}/start` | operador habilitado | 200 sempre que o pedido é válido; `iniciada=false` + `faltando[]` quando ficou `AGUARDANDO_RECURSO` |
| `GET /operations/{id}/allocation-preview` | operador | o que seria reservado, sem reservar |
| `POST /operations/{id}/interrupt` | operador+ | `{descricao, equipamento_quebrado?, severidade?, impacto?}` |
| `POST /operations/{id}/cancel` | recepção+ | `{motivo}`; em `EM_OPERACAO` é 409 ("interrompa antes") |
| `POST /operations/{id}/finish` | operador+ | vai a `AGUARDANDO_LIBERACAO` e devolve os recursos |
| `POST /operations/{id}/release` | recepção+ | `AGUARDANDO_LIBERACAO -> FINALIZADO` |
| `POST /operations/{id}/occurrences` | todas | ocorrência avulsa (201) |
| `POST /operations/{id}/occurrences/{oid}/resolve` | supervisão+ | |
| `GET /operations?estado=...` | todas | ativas por padrão; `estado` repetível |
| `GET /operations/active-details` | todas | o **detalhe completo** (`OperacaoResposta`, o mesmo de `GET /operations/{id}`) de TODAS as operações ativas, em uma só consulta; lista vazia quando não há ativas. As ativas e a ordem (chegada mais antiga primeiro) são as de `GET /operations`; cada item é idêntico ao detalhe individual. Evita um `GET /operations/{id}` por operação (ex.: carregamento do Terminal). `GET /operations` (resumo) e `GET /operations/{id}` continuam como estão |
| `GET /operations/history?placa=&limite=&deslocamento=` | todas | operações **anteriores** (`FINALIZADO`: concluídas ou canceladas) de UMA placa, igualdade exata após normalizar (placa inválida = 422); mais recentemente liberadas primeiro; `limite` 1–100 (padrão 20); resposta `{itens, total, limite, deslocamento}`. `espera_minutos` = primeiro início − chegada (`null` se nunca iniciou); `cancelada` + `motivo_cancelamento` dão o resultado. O detalhe de qualquer uma abre em `GET /operations/{id}` |
| `GET /occurrences` | todas | **E6.2** · ocorrências de **qualquer** operação (inclusive `FINALIZADO`); ver seção 5.1 |
| `GET /resources` | todas | áreas, vagas, docas, equipamentos com estado e `operacao_id` |
| `PUT /resources/{vaga|doca|equipment}/{id}/maintenance` | supervisão+ | `{em_manutencao}` |
| `PUT /areas/{id}/interdiction` | supervisão+ | `{interditada, motivo?}` |
| `GET /capacity` | todas | **RF10** · capacidade ATIVA do terminal por grupo e situação, mais os limites; ver seção 5.2 |
| `POST /capacity/slots` | ADMINISTRADOR | **RF10** · acrescenta vagas a uma área. Corpo `{area_id, quantidade}`; **201** `{afetados, capacidade}`; os códigos (`V-04`...) são gerados pelo servidor |
| `POST /capacity/docks` | ADMINISTRADOR | **RF10** · acrescenta docas a uma área. Corpo `{area_id, quantidade, tipo?}` (`tipo` = `carga` ou `descarga`; ausente = aceita as duas); **201** `{afetados, capacidade}`; códigos `D-NN` gerados |
| `POST /capacity/equipment` | ADMINISTRADOR | **RF10** · acrescenta empilhadeiras ou guindastes. Corpo `{categoria, quantidade, tipos_compativeis?, aceita_carga_fragil?}` (`categoria` = `empilhadeira` ou `guindaste`; `tipos_compativeis` ausente ou vazio = carga e descarga; `aceita_carga_fragil` padrão `false`); **201** `{afetados, capacidade}`; nomes gerados (`Guindaste 1`...) |
| `POST /capacity/{tipo}/{recurso_id}/deactivate` | ADMINISTRADOR | **RF10** · desativa (não apaga) uma vaga, doca ou equipamento; `tipo` = `vaga`, `doca` ou `equipment`; sem corpo; **200** `{afetados, capacidade}`; ver seção 5.2 |
| `GET /queue` | todas | fila ordenada com `fatores` (explicação da pontuação) |
| `GET /dashboard` | todas | contagens por estado, recursos, ocorrências abertas |
| `GET /reports/summary?de=&ate=` | todas | período `[de, ate)` com fuso, no máximo 366 dias. Além das médias, devolve `maiores_esperas` (até 10 operações liberadas no período, por espera da chegada ao PRIMEIRO início; empate: chegada mais antiga; não inclui esperas pós-interrupção) e `uso_de_equipamentos` (todos os equipamentos, por minutos de alocação sobrepostos a `[de, ate)`, independente da liberação; alocação aberta conta até agora, limitada a `ate`; `operacoes_atendidas` = operações distintas) |
| `GET /reports/finalized-count?de=&ate=` | todas | só `{de, ate, finalizadas}`: o MESMO `finalizadas` de `/reports/summary` (operações `FINALIZADO` com a liberação em `[de, ate)`, concluídas e canceladas), por uma contagem no banco, sem calcular os demais indicadores. Mesmas regras de período do relatório (fuso obrigatório, fim depois do início, no máximo 366 dias). Feito para leituras frequentes que só precisam desse total (ex.: atualização periódica do Terminal) |
| `/employees` (lista, cria, consulta, PATCH, `/access`, `/reset-password`) | ADMINISTRADOR | |

Valores de enumeração são os do domínio: `tipo` da operação e `habilitacoes` em minúsculas
(`carga`, `descarga`), características como `frágil`/`prioritária`, severidade e impacto em
minúsculas, função em maiúsculas, `recurso_tipo` em `vaga`, `doca`, `equipment`.

### 5.1 `GET /occurrences` (Etapa 6.2)

Consulta global de ocorrências, independente do estado da operação. Autenticação Bearer; qualquer
funcionário ativo consulta (a leitura não tem permissão própria, como as demais).

Parâmetros (todos opcionais, combinados com E):

| Parâmetro | Valores | Observação |
|---|---|---|
| `estado` | `ABERTA`, `RESOLVIDA` | sem o parâmetro, devolve as duas |
| `tipo` | enumeração `TipoOcorrencia` | |
| `severidade` | enumeração `SeveridadeOcorrencia` | |
| `operacao_id` | UUID | |
| `placa` | texto | placa exata em qualquer grafia (o servidor normaliza) |
| `limite` | 1 a 500 (padrão 100) | fora da faixa: 422 |
| `deslocamento` | inteiro >= 0 (padrão 0) | |

Resposta 200: `{itens, total, abertas, resolvidas, limite, deslocamento}`.
`itens[]` = `{ocorrencia, operacao}`; `ocorrencia` tem o mesmo formato de `ocorrencias[]` do detalhe da
operação (`id`, `tipo`, `descricao`, `severidade`, `impacto`, `estado`, `criada_em`, `resolvida_em`,
`resolvida_por`, `recurso_tipo`, `recurso_id`...) e `operacao` traz `id`, `estado`, `tipo`, `placa`
e `transportadora` (campos que existem; nada é preenchido por inferência).
`total` conta o que casa com o filtro; `abertas` e `resolvidas` contam o mesmo filtro **sem** `estado`
(alimentam os contadores das abas). Ordem: abertas primeiro, depois `criada_em` decrescente, depois `id`
(estável para paginar). Erros: 401 sem token, 422 parâmetro inválido (`{detail:[...]}`).

**Resolução:** não há rota nova. Usa-se a existente `POST /operations/{id}/occurrences/{oid}/resolve`
(supervisão e administrador; 403 para as demais funções; 409 se já estiver resolvida). Ela não depende
do estado da operação, então funciona em `FINALIZADO`. Detalhes em `etapa-6-2-ocorrencias-globais.md`.

### 5.2 Capacidade do terminal (RF10)

Resposta de `GET /capacity` (qualquer funcionário autenticado):
`{vagas, docas, empilhadeiras, guindastes, outros_equipamentos, limites}`.

- Cada grupo é `{total, livres, ocupados, em_manutencao, interditados}` e conta **só recursos ativos**
  (os desativados não aparecem). Cada recurso cai em **uma** situação, nesta ordem: ocupado, em
  manutenção, interditado; por isso `total = livres + ocupados + em_manutencao + interditados`.
- `livres` são os que o terminal pode alocar agora. `interditados` são vagas e docas desocupadas e
  fora de manutenção, mas em **área interditada** (não recebem alocação); um recurso em manutenção
  numa área interditada conta como `em_manutencao`. Equipamento não tem área: `interditados` é
  sempre `0` nos grupos de equipamento.
- `outros_equipamentos` é o equipamento cadastrado sem categoria (`categoria: null` em
  `GET /resources`); a soma dos três grupos de equipamento fecha com o total de equipamentos.
- `limites` = `{maximo_por_pedido, maximo_ativos_por_tipo}` (hoje 50 e 200); o Front deve usá-los em
  vez de repetir os números.
- `GET /dashboard` continua contando vagas e docas **por estado do recurso** (`por_estado`), sem
  considerar a interdição da área; as áreas interditadas vêm à parte, em `areas_interditadas`.

Respostas dos `POST`: `{afetados, capacidade}`. `afetados` são os códigos (vaga e doca) ou nomes
(equipamento) criados ou desativados; `capacidade` é a mesma estrutura de `GET /capacity`, **depois**
da mudança. Os códigos e nomes novos seguem o maior número já usado por recursos ativos **ou já
desativados** (`V-04`, `D-03`, `Guindaste 2`...): um número desativado nunca é reaproveitado.

`quantidade` é um inteiro de 1 a 50 por pedido, e o terminal comporta até 200 recursos ativos de cada
tipo (vagas, docas, equipamentos).

Desativar um recurso o tira da alocação e de `GET /resources`, mas não apaga nada: alocações,
ocorrências e eventos que o citam continuam válidos e consultáveis. Só é aceito recurso desocupado
(livre ou disponível), fora de manutenção e, para vaga e doca, em área não interditada. Esta API não
reativa recursos.

Erros (formato da seção 6):

| Status | Quando |
|---|---|
| 401 `NAO_AUTENTICADO` | sem token ou token inválido |
| 403 `PERMISSAO_NEGADA` | função diferente de ADMINISTRADOR em qualquer `POST /capacity/...` |
| 422 | corpo inválido (`quantidade` fora de 1 a 50 ou não inteira, campo desconhecido, `categoria` inválida, `area_id` ou `recurso_id` que não é UUID): `{detail:[...]}`; `tipo` = `area` em `deactivate`: `DADO_INVALIDO` |
| 404 `NAO_ENCONTRADO` | área inexistente; recurso inexistente **ou já desativado** (repetir a desativação) |
| 409 `REGRA_VIOLADA` | passaria de 200 recursos ativos do tipo; recurso ocupado, em manutenção ou em área interditada na desativação |

## 6. Formato de erro (inalterado)

`{"codigo": "...", "detail": "mensagem para pessoas"}`. Erros de validação (422 do corpo) vêm como
`{"detail": [{type, loc, msg}]}` e **nunca** repetem o valor enviado (senhas não vazam em resposta).
Códigos: `NAO_AUTENTICADO` 401, `PERMISSAO_NEGADA` 403, `NAO_ENCONTRADO` 404, `DADO_INVALIDO` 422,
`REGRA_VIOLADA` e `CONFLITO_DE_CONCORRENCIA` 409, `BANCO_NAO_CONFIGURADO`,
`BANCO_INDISPONIVEL` (banco configurado, mas sem resposta) e `AUTENTICACAO_NAO_CONFIGURADA` 503.
