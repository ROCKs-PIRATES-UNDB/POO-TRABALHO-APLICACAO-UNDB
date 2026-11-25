# Integração Front-end ↔ Back-end (Etapa 6)

Fontes: `server/docs/contrato-api-v1-frontend.md`, `server/docs/openapi-v1.json`, `server/docs/etapa-5-1-execucao-decisoes-b6-b9.md`, `server/README.md`. O back-end é a autoridade das regras; o Front só as representa.

## Como rodar

1. Subir o back-end (ver `server/README.md`): PostgreSQL, `python -m app.cli migrar`, `criar-administrador`, `carregar-recursos-demonstracao` e `uvicorn app.main:create_app --factory --port 8000`. `CORS_ORIGINS` deve incluir a origem do Front (`http://localhost:3000`).
2. No Front, definir `NEXT_PUBLIC_API_URL` (padrão `http://localhost:8000/api/v1`) e rodar `npm run dev`.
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
- 403 = falta de permissão; 409 = conflito de regra/estado (a mensagem do servidor é exibida). A decisão final é sempre do servidor.

## Cobertura dos endpoints

Todos os 30 endpoints do OpenAPI têm função em `src/api/servicos/`. Consumidos pelas telas: autenticação, chegada, documentação, inspeção, entrada, prévia, início/retomada, interrupção, cancelamento, finalização, liberação, ocorrências (registrar e resolver), recursos, manutenção, interdição, fila, painel, relatório e funcionários.

## O que a API não fornece

O Front não calcula nem inventa estes dados; as telas os omitem ou mostram "—".

- **Detalhe em lote**: `/operations` devolve só o resumo; o detalhe exige `GET /operations/{id}` por operação ativa (N+1, concorrência 6). Um endpoint em lote ou o detalhe embutido reduziria o tráfego.
- **Ocorrências globais**: não há endpoint de ocorrências. O Front as monta a partir das operações ativas; ocorrências de operações já finalizadas não aparecem (o relatório traz apenas a contagem).
- **Docas compatíveis** para uma operação (a seleção de vaga na entrada lista todas; o servidor valida e responde 409).
- **Motivo de espera**, **restrição de doca**, **previsão de fim de manutenção**, **título e métrica de ocorrência**, **operações afetadas**, **duração estimada**, **média por etapa** e **tipos compatíveis por equipamento**.
- **Funcionários**: `/employees` é só do ADMINISTRADOR; os demais perfis veem apenas o próprio nome em "Registrado por".
- **Interrupção** não aceita "recurso envolvido".
- **Habilitação por tipo** (carga/descarga) não vem em `permissoes`; só o servidor a confere (409).
- A **placa** é exibida na forma canônica do servidor (sem hífen).
- Os tempos exibidos (`tempos_minutos`) são calculados no navegador a partir de datas do servidor, apenas para exibição; o relógio é corrigido pela diferença contra `painel.gerado_em`.

## Observações sobre o contrato

- Retomada é reconhecida no Front por `estado === AGUARDANDO_RECURSO && iniciada_em !== null`; a resposta de `start` traz `retomada` e o teste de integração confirma que `iniciada_em` é preservado.
- Mudar a senha do próprio usuário mata os tokens anteriores (incluindo os de outras abas) — comportamento esperado.

## Testes

- `npm test`: unitários (cliente HTTP, erros, sessão, adaptadores, permissões, validação, ações, modelo). Mocks de `fetch` ficam só em `src/testes/`.
- `npm run test:integracao`: 32 testes contra o back-end real em PostgreSQL (login, `/auth/me`, 401/403/409, fluxo completo chegada→liberação, retomada, ocorrências, manutenção/interdição, fila, relatório, funcionários, `carregarRespostas` + `montarTerminal`). Variáveis: `NEXT_PUBLIC_API_URL`, `TESTE_ADMIN_LOGIN`, `TESTE_ADMIN_SENHA`. Cria funcionários e operações próprios (logins únicos por execução) e **não** deve ser apontado para um banco de produção.
- Não coberto por testes automatizados: renderização dos componentes no navegador (não há testes de UI no projeto).

Verificação manual no navegador (Playwright/Chromium, build de produção contra o back-end real): redirecionamento anônimo para `/login`, login do administrador, navegação por Painel, Pátio, Fila, Relatórios e Funcionários, recarga com sessão restaurada e console sem erros. Capturas não fazem parte do repositório; não houve teste manual de todas as ações pela interface (as ações são cobertas pelos testes de integração na camada de API).
