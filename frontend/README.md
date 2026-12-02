# 🚛 Terminal Portuário — Front-end

Interface web para gerenciar a operação de um terminal portuário: controle da entrada de caminhões, fila com prioridade, ocupação de vagas, docas e equipamentos, histórico das operações e ocorrências.

![Next.js](https://img.shields.io/badge/Next.js-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)
![shadcn/ui](https://img.shields.io/badge/shadcn%2Fui-000000?style=for-the-badge&logo=shadcnui&logoColor=white)
![Radix UI](https://img.shields.io/badge/Radix_UI-161618?style=for-the-badge&logo=radixui&logoColor=white)
![Recharts](https://img.shields.io/badge/Recharts-22B5BF?style=for-the-badge)
![ESLint](https://img.shields.io/badge/ESLint-4B32C3?style=for-the-badge&logo=eslint&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-339933?style=for-the-badge&logo=nodedotjs&logoColor=white)

---

## 🏛️ Arquitetura

```
Front-end (Next.js + React + TypeScript + Tailwind CSS + shadcn/ui)
        ↓
API / Back-end (Python + FastAPI)
        ↓
Serviços (casos de uso)
        ↓
Domínio em POO (regras, estados, fila)
        ↓
Repositórios (SQL)
        ↓
Banco de dados (PostgreSQL)
```

O front consome a API real do back-end (`server/`, FastAPI + PostgreSQL), com login e permissões por função. Não há dados simulados na aplicação; mocks existem apenas nos testes. Detalhes em [`docs/integracao-api.md`](docs/integracao-api.md).

---

## 🛠️ Tecnologias

| Tecnologia | Uso |
|---|---|
| [Node.js](https://nodejs.org/) | Ambiente para executar o Next.js e gerenciar pacotes (npm) |
| [Next.js](https://nextjs.org/) (App Router) | Framework e roteamento |
| [React](https://react.dev/) | Interface |
| [TypeScript](https://www.typescriptlang.org/) | Tipagem estática |
| [Tailwind CSS](https://tailwindcss.com/) | Estilização |
| [shadcn/ui](https://ui.shadcn.com/) + [Radix UI](https://www.radix-ui.com/) | Componentes de interface acessíveis |
| [Lucide](https://lucide.dev/) | Ícones |
| [Recharts](https://recharts.org/) | Gráficos do painel e dos relatórios |
| [date-fns](https://date-fns.org/) | Datas, horários e tempo de espera |
| [ESLint](https://eslint.org/) | Padronização do código |

---

## 🖥️ Telas

O planejamento inicial previa nove telas, entre elas Docas, Equipamentos, Registro de chegada e Histórico do caminhão como páginas próprias. No escopo atual essas funções ficam dentro das telas operacionais abaixo (ver "Onde encontrar cada função").

### Estado atual

Todas as telas consomem a API real (`/api/v1`). O acesso exige login; a interface mostra só o que as `permissoes` devolvidas por `/auth/me` permitem, e o back-end continua sendo a autoridade.

| Tela | Rota | Quem vê |
|---|---|---|
| Login | `/login` | público |
| Painel | `/dashboard` (`/` redireciona) | todos |
| Fila de atendimento | `/fila` | todos |
| Pátio, docas, equipamentos e operações | `/patio` | todos; ações conforme a função |
| Ocorrências (todas, inclusive de operações finalizadas) | `/ocorrencias` | todos consultam; só supervisão e administrador resolvem |
| Relatórios por período | `/relatorios` | todos |
| Funcionários | `/funcionarios` | administrador |
| Capacidade do terminal (RF10) | `/capacidade` | administrador (permissões `adicionar_vagas`, `adicionar_docas`, `adicionar_equipamentos` e `desativar_recurso`) |

**Navegação (menu lateral).** Os itens aparecem agrupados nesta ordem; um grupo sem item permitido ao usuário não é exibido.

| Grupo | Itens |
|---|---|
| OPERAÇÃO | Painel, Fila, Pátio e docas |
| REGISTROS | Ocorrências, Relatórios |
| ADMINISTRAÇÃO | Funcionários (só quem tem `gerenciar_funcionarios`), Capacidade (só quem tem `adicionar_vagas`) |

- Selecionar um item abre o painel contextual (a seleção fica na URL); `Esc` fecha.
- Chegada, documentação, inspeção, entrada, prévia de alocação, início/retomada, interrupção, cancelamento, finalização, liberação, ocorrências, manutenção e interdição executam no back-end e atualizam os dados em seguida.
- Os dados são relidos a cada 30 s e após cada ação; se o servidor ficar indisponível, a tela mantém os últimos dados e avisa que estão desatualizados.

### Onde encontrar cada função

- **Equipamentos e docas:** em Pátio e docas (`/patio`), nas seções de recursos, com estado e manutenção.
- **Capacidade (RF10):** em Capacidade (`/capacidade`, menu ADMINISTRAÇÃO). Mostra vagas, docas, empilhadeiras e guindastes ativos (e "outros equipamentos", quando houver equipamento sem categoria), com total, livres, ocupados, em manutenção e interditados. *Acrescentar* cria recursos novos (quantidade; para vagas e docas, a área e, nas docas, a operação atendida; para empilhadeiras e guindastes, as operações atendidas e se aceitam carga frágil) e *Reduzir* desativa o recurso escolhido, com confirmação; nada é apagado. Os limites por pedido e por tipo vêm da API. Quem não é administrador não vê o item no menu.
- **Caminhões:** pela Fila (`/fila`). A busca por placa fica na barra superior; com a placa completa, a seção "Operações anteriores" mostra o histórico das operações já liberadas ou canceladas.
- **Registro de chegada:** botão "Registrar chegada" na barra superior, visível para quem tem a permissão de registrar chegada.
- **Login (`/login`):** tela de acesso, fora do menu de navegação.

Não existem telas independentes de Equipamentos, Docas ou Caminhões/Frota no escopo atual. Pastas vazias com `.gitkeep` em `src/app/` (fora de `(terminal)`) não têm `page.tsx` e não geram rota.

Camadas: `api/` (cliente HTTP, sessão, erros, serviços por endpoint, tipos gerados do OpenAPI) → `store/` (leitura do servidor, ações) → `auth/` (sessão e permissões) → `lib/` (rótulos e formatação, sem regra de negócio) → componentes.

---

## 📁 Estrutura de pastas

```
frontend/
├── docs/                    ← integracao-api.md (arquitetura, limitações e testes)
├── scripts/                 ← gerar-contrato.mjs (tipos a partir do OpenAPI)
├── tests-integracao/        ← testes contra o back-end real
├── public/                  ← arquivos estáticos
└── src/
    ├── app/                 ← rotas (cada pasta com `page.tsx` vira uma rota)
    │   ├── layout.tsx
    │   ├── page.tsx         ← redireciona para /dashboard
    │   ├── login/
    │   └── (terminal)/      ← rotas operacionais protegidas (exigem login)
    │       ├── layout.tsx
    │       ├── dashboard/
    │       ├── fila/
    │       ├── patio/
    │       ├── ocorrencias/
    │       ├── relatorios/
    │       ├── funcionarios/
    │       └── capacidade/
    ├── components/
    │   ├── ui/              ← componentes base (shadcn/ui)
    │   ├── layout/          ← menu lateral, barra superior
    │   ├── views/           ← conteúdo de cada tela
    │   ├── terminal/        ← painéis, formulários e ações da operação
    │   └── relatorio/       ← blocos do relatório
    ├── api/                 ← cliente HTTP, sessão, serviços e tipos do contrato
    ├── auth/                ← sessão, rota protegida e permissões
    ├── store/               ← dados do servidor e ações
    ├── types/               ← tipos e enums do domínio
    ├── lib/                 ← utilitários e formatadores
```

---

## 🚀 Como rodar

**Pré-requisitos:** Node.js (versão LTS) e npm.

```bash
# 1. Clonar o repositório
git clone https://github.com/ROCKs-PIRATES-UNDB/POO-TRABALHO-APLICACAO-UNDB.git
cd POO-TRABALHO-APLICACAO-UNDB

# 2. Instalar as dependências
cd frontend
npm install

# 3. Subir o back-end (ver server/README.md) e apontar o front para ele
cp .env.example .env.local   # opcional em desenvolvimento: sem ele vale http://localhost:8000/api/v1

# 4. Rodar em desenvolvimento
npm run dev
```

Acesse **http://localhost:3000**.

### URL da API (`NEXT_PUBLIC_API_URL`)

A variável é pública e **gravada no bundle durante `next build`**: não é lida em tempo de execução, e
trocar a API exige um novo build. Em `npm run dev` e `npm test`, sem a variável vale
`http://localhost:8000/api/v1`. Em **build de produção ela é obrigatória**: sem ela `npm run build`
falha com uma mensagem explicativa, em vez de gerar um site que aponta em silêncio para `localhost`.

```bash
NEXT_PUBLIC_API_URL=https://api.seu-dominio/api/v1 npm run build    # PowerShell: $env:NEXT_PUBLIC_API_URL="..."; npm run build
```

A origem do Front precisa estar em `CORS_ORIGINS` do back-end. Modelo em `.env.example`. Não coloque
segredos em variáveis `NEXT_PUBLIC_*`: elas ficam visíveis no navegador.

### Scripts disponíveis

| Comando | Descrição |
|---|---|
| `npm run dev` | Servidor de desenvolvimento |
| `npm run build` | Build de produção |
| `npm run start` | Executa o build de produção |
| `npm run lint` | Verifica o código com ESLint |
| `npx tsc --noEmit` | Verificação de tipos (roda também no CI) |
| `npm test` | Testes unitários (sem rede) |
| `npm run test:integracao` | Testes contra o back-end real (ver `docs/integracao-api.md`) |
| `tests-e2e/` | Roteiros no navegador (Playwright), fora do CI; ver `tests-e2e/README.md` e `docs/validacao-e2e-etapa-6-1.md` |
| `npm run contrato` | Regenera `src/api/contrato.ts` a partir de `server/docs/openapi-v1.json` |
| `npm run contrato:verificar` | Falha se o contrato gerado estiver desatualizado |

---

📚 Projeto acadêmico — Programação Orientada a Objetos · UNDB