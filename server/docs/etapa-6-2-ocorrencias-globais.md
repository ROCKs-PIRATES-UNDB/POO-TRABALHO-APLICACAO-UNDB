# Etapa 6.2 — Gestão global de ocorrências

Data: 26/11/2026. Branch: `feat/integracao-final`.

## 1. Problema

Não havia consulta global de ocorrências: elas só eram lidas dentro de uma operação, e o Front as montava a
partir das operações **ativas**. Ao finalizar a operação, a ocorrência continuava no banco, mas não podia mais
ser consultada nem resolvida pela interface.

## 2. O que foi feito

### Backend (camadas existentes, sem estrutura paralela)

| Camada | Arquivo | Mudança |
|---|---|---|
| application | `application/repositorios.py` | `FiltroDeOcorrencias`, `OcorrenciaComOperacao`, `PaginaDeOcorrencias` e o método `listar_ocorrencias(filtro, *, limite, deslocamento)` no contrato `RepositorioDeOperacoes` |
| application | `application/casos_de_uso/consultas.py` | caso de uso `ListarOcorrencias` (limite padrão 100, máximo 500) |
| infrastructure | `infrastructure/db/repositorios/operacoes.py` | consulta única: `ocorrencias` + operação + caminhão + transportadora (sem N+1), contagens por estado e paginação |
| api | `api/v1/gestao.py`, `esquemas_gestao.py`, `esquemas_operacao.py` | `GET /api/v1/occurrences` e esquemas de resposta; o controller só valida a entrada e converte |
| docs | `docs/openapi-v1.json` | regenerado |

Decisões:

- **Resolução sem rota nova.** Reusa `POST /operations/{id}/occurrences/{oid}/resolve`, que chama
  `Ocorrencia.resolver` no domínio (409 se já resolvida). O domínio não depende do estado da operação, então
  funciona em `FINALIZADO`. Duplicar a regra em outra rota criaria dois caminhos para a mesma decisão.
- **Leitura somente de projeção.** `listar_ocorrencias` devolve dados de leitura e **não** carrega nem rastreia
  agregados (`Operacao`); nada é gravado por ela.
- **Sem dados inventados.** O recurso afetado vai só como tipo (a API não guarda o código na ocorrência) e o
  responsável pela resolução só como id.
- **Ordem estável**: abertas primeiro, depois `criada_em` decrescente, depois `id`.
- **Limite de 500** por consulta; a tela pagina de 50 em 50.
- 422 de validação (corpo/consulta) segue o comportamento já existente (`{detail:[...]}`, sem `codigo`) e vem
  antes do 403 quando o corpo é inválido.

### Frontend

| Arquivo | Papel |
|---|---|
| `src/app/(terminal)/ocorrencias/page.tsx` | rota `/ocorrencias` |
| `src/components/views/ocorrencias-view.tsx` | tela: abas Abertas / Resolvidas / Todas com contadores do servidor, lista, painel de detalhe, "Mostrar mais", estados de erro/vazio/carregando |
| `src/lib/ocorrencias-globais.ts` | funções puras (filtro da URL, busca do item selecionado, contagem) + testes |
| `src/api/servicos/gestao.ts` | `listarOcorrencias` (+ testes em `gestao.test.ts`) |
| `src/api/contrato.ts` | tipos regenerados do OpenAPI |
| `src/components/terminal/rows.tsx` | `OcorrenciaGlobalRow` (placa, tipo, descrição, severidade em texto, estado da operação, data) |
| `src/components/terminal/acoes-recursos.tsx` | `AcoesOcorrencia` aceita `aoResolver` e, na lista global, repete o erro de resolução num aviso (o painel pode sumir quando a lista é relida após conflito) |
| `src/components/layout/sidebar-nav.tsx` | item "Ocorrências" na navegação |

Navegação: menu lateral → **Ocorrências** (`/ocorrencias`, padrão aba "Abertas"). O filtro (`?estado=`) e o item
selecionado (`?ocorrencia=`) ficam na URL, então recarregar a página ou compartilhar o link preserva a vista.
Padrões reaproveitados: `ContextPanel`, `ChipLink`, `Dialogo`, `AcoesOcorrencia` e a store com polling de 30 s.

## 3. Permissões

| Ação | Quem | Onde é imposto |
|---|---|---|
| Consultar `GET /occurrences` | qualquer funcionário ativo autenticado | servidor (401 sem token) |
| Resolver ocorrência | SUPERVISOR e ADMINISTRADOR | servidor (403); a UI só esconde o botão a partir de `permissoes` de `/auth/me` |

Justificativa: é a matriz já vigente (`resolver_ocorrencia`) e a leitura de ocorrências já era aberta a todas as
funções dentro das operações. **Nenhuma permissão de outro módulo foi alterada.** Para quem não resolve, a tela
mostra "Somente a supervisão resolve ocorrências." em vez de um botão desabilitado sem explicação.

## 4. Validação (ambiente isolado: PostgreSQL 16 de teste, nunca banco de dados real)

| Verificação | Resultado |
|---|---|
| Backend: pytest completo | 1493 passed (146 s) |
| Backend: testes novos `test_e62_ocorrencias_globais.py` | 41 (consulta global, ativa × finalizada, filtros, contadores, paginação, placa, resolver aberta, 409 se já resolvida, 401/403/404/409/422, funcionário desativado, ausência de dados, ordem, consulta que não grava e convive com a mesma unidade de trabalho) |
| ruff `check` / `format --check`, mypy `app` | limpos (157 arquivos formatados; 84 fontes sem erro) |
| OpenAPI sincronizado com o código; `contrato:verificar` | "Contrato em dia" |
| Front: `npm test` | 79/79 |
| Front: `tsc --noEmit`, `eslint .`, `next build` | sem erros |
| Front: `npm run test:integracao` (API real) | 36/36 (2 novos da 6.2) |
| E2E no navegador (`tests-e2e/ocorrencias-globais.js`, Playwright, build de produção, API real) | 42/42 |

### Fluxo E2E validado (os 8 passos pedidos)

1. Ocorrência registrada **durante** a operação (caminhão no pátio), pela API.
2. Operação iniciada, concluída e liberada → `FINALIZADO` (some das listas operacionais).
3. Tela global (`/ocorrencias`) acessada pela navegação, como supervisor.
4. Ocorrência da operação finalizada localizada na lista com placa, tipo, estado "Finalizado" e severidade.
5. Detalhe aberto (caminhão, transportadora, operação, impacto, datas; sem link para a Fila, pois já finalizou).
6. Resolvida pela interface com usuário autorizado (diálogo, aviso de sucesso, sem recarregar a página).
7. Status conferido na API (`RESOLVIDA`, `resolvida_em`, `resolvida_por`, operação continua `FINALIZADO`, histórico registra) e na UI (contadores e abas atualizados).
8. Ocorrência continua registrada: aparece em "Resolvidas" e "Todas", com detalhe, inclusive após recarregar a página.

Também cobertos no mesmo roteiro: recepção vê a lista mas não tem botão e leva **403 direto na API** (idem
inspetor e operador; a ocorrência segue aberta); conflito 409 (outra pessoa resolveu antes); falha de rede com
"Tentar novamente"; sem sessão → login; paginação com 52 ocorrências; lista vazia; ausência de rolagem
horizontal em 1280, 1024, 768 e 390 px; console sem erros de aplicação.

## 5. Limitações e riscos

- A UI filtra só por estado; a API também aceita `tipo`, `severidade`, `operacao_id` e `placa` (testados no backend).
- Sem busca por texto e sem filtro por data na tela (fora do escopo pedido).
- Recurso afetado só por tipo e responsável só por id (a API não os fornece).
- Consulta limitada a 500 por requisição; a tela pagina, mas a contagem de `total` é a do filtro atual.
- A tela relê a lista a cada ciclo de 30 s do painel; não há atualização em tempo real.
- Ocorrências nunca são removidas (é o objetivo), então bases de teste acumulam registros: os roteiros E2E usam
  descrições únicas por execução.
- Não foi testado com o banco e o Docker Compose do projeto; a validação foi no ambiente de teste isolado.
