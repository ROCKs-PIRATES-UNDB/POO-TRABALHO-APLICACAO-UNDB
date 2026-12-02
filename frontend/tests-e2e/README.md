# Roteiros E2E no navegador (Playwright)

Roteiros usados na Etapa 6.1 para validar a interface integrada à API **real**, como uma pessoa usuária:
clicar, preencher, executar e conferir o resultado no servidor. **Não rodam no CI e não fazem parte de
`npm test`**: exigem servidor + PostgreSQL + front no ar e **alteram dados**. Use somente um banco de teste.

## Pré-requisitos

1. API no ar (`server/`, PostgreSQL migrado, recursos de demonstração carregados, um administrador criado).
2. Front no ar (`npm run build && npm start`, com `NEXT_PUBLIC_API_URL` apontando para a API de teste).
3. Playwright instalado fora do `package.json` do projeto: `npm i --no-save playwright && npx playwright install chromium`.
4. Funcionários de teste: `E2E_ADMIN_LOGIN=admin E2E_ADMIN_SENHA=... node preparar.js`
   (o administrador deve ter a senha `E2E_SENHA`, padrão do `lib.js`, para os roteiros de permissão; os demais
   logins são `recepcao`, `inspetor`, `operador`, `operador2` (só descarga) e `supervisor`).

Variáveis: `E2E_BASE_URL` (padrão `http://127.0.0.1:3000`), `E2E_API_URL` (padrão `http://127.0.0.1:8000/api/v1`), `E2E_SENHA`.

## Roteiros

| Arquivo | O que verifica |
|---|---|
| `auth.js` | login válido/inválido, obrigatórios, sessão ao recarregar, troca de senha, logout, rota protegida, 401 |
| `fluxoA.js` | chegada, validações, envio duplicado, documentação, inspeção (aprova/reprova), entrada |
| `fluxoB.js` | prévia, iniciar, interromper (equipamento quebrado), retomar, concluir, liberar |
| `fluxoC.js`, `fluxoC2.js` | restrições: sem habilitação (aviso no painel, sem o botão Iniciar, e 409 direto na API), cancelar, refrigerada, vaga incompatível, área interditada, equipamentos em manutenção, documentação irregular, placa duplicada |
| `permissoes-api.js` | matriz função × ação direto na API (403 nas negadas, estado inalterado) |
| `permissoes-ui.js` | o que cada função vê (menu, rota `/funcionarios`, botões, recursos) |
| `telas.js` | Relatórios e Funcionários contra a API, filtros do Pátio, resolver ocorrência, layout em 1280/1024/768/390 px |
| `ocorrencias.js` | registrar ocorrência (validação, duplo clique, histórico, painel) |
| `ocorrencias-globais.js` | E6.2: ocorrência registrada na operação → finalizada → tela global → detalhe → resolver (supervisão) → status na API e na UI → continua consultável; recepção sem botão e 403 direto; erro de rede, conflito 409, "Mostrar mais", vazio e layout |
| `estabilidade.js` | atualização automática com diálogo aberto, ação sobre dado desatualizado |

`fluxoA.js` e `fluxoB.js` criam as próprias placas; `fluxoC.js` recebe duas placas em estados preparados
(veja o início do arquivo). `seed.js` monta um cenário com vários estados (usado por `telas.js`); `limpar.js`
encerra as operações ativas de teste. Capturas de tela ficam em `./shots/` (não versionar).

Cada roteiro imprime `OK`/`FALHA` por verificação e termina com o total.
