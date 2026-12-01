# Demonstração completa (seed): `carregar-demonstracao-completa`

> **Use só em um banco dedicado à demonstração.** O comando grava funcionários com acesso, cadastros,
> 85 operações e um histórico imutável. Não existe comando para desfazer (ver
> [Ambiente limpo](#ambiente-limpo-sem-comandos-destrutivos-automáticos)). Nunca rode contra um
> banco com dados reais.

## Para que serve

Deixa o terminal "vivo" para apresentar o sistema: cada funcionalidade da checklist de demonstração
(fila e prioridade, opções de entrada com motivo, aguardando recurso, interrupção por equipamento
quebrado, relatórios de 7 e 30 dias, ocorrências com paginação, filtros de funcionários, etc.) tem um
caso real no banco. Tudo é criado **pelos mesmos casos de uso da API**, com um relógio simulado que
conta a história dos últimos 28 dias. Não há SQL direto nem regra duplicada: se o domínio recusar
algo, a carga inteira é desfeita.

Não substitui `carregar-recursos-demonstracao`, que continua igual (só áreas, vagas, docas e
equipamentos básicos, sem funcionários nem operações).

## O que é carregado

Totais medidos numa carga real (`tests/integration/test_demonstracao_completa.py` os confere):

| Entidade | Total | Observações |
|---|---|---|
| Funcionários | 10 (+ o administrador que já existia) | 9 com acesso, 1 inativo, 1 ativo **sem** acesso |
| Áreas | 5 | as 3 do comando básico + "Pátio B" e "Área de contingência" (esta fica **interditada**) |
| Vagas | 14 | V-01…V-06 do comando básico + V-07…V-14; V-11 em manutenção |
| Docas | 7 | D-01…D-04 + D-05…D-07; D-07 em manutenção |
| Equipamentos | 7 | os 3 básicos + 4 adicionais com compatibilidades diferentes; "Empilhadeira 1" em manutenção |
| Transportadoras | 8 | |
| Motoristas | 12 | vários aparecem com 2 ou mais transportadoras no histórico (o cadastro do motorista não fixa a transportadora) |
| Caminhões | 17 | placas `DEM1A01` a `DEM1A17` |
| Operações | 85 | **15 ativas** e **70 finalizadas** (inclui canceladas) |
| Ocorrências | 79 | 13 abertas, 3 delas em operações já finalizadas |
| Interrupções | 11 | |

Desvios em relação aos volumes-alvo do planejamento (aproximados): previam-se ~14 operações ativas
(são 15: a C9 ficou como cancelada aguardando liberação, separada da C12) e "52 ou mais"
ocorrências (são 79, o que garante mais de uma página com `limite` 20 ou 50). As demais
quantidades seguem o planejado.

### Funcionários de demonstração

Todos usam **a mesma senha**, a que você informar ao executar o comando.

| Login | Nome | Função | Observação |
|---|---|---|---|
| `demo.supervisora` | Helena Duarte | Supervisor | |
| `demo.supervisor2` | Otávio Ramalho | Supervisor | |
| `demo.recepcao1` | Paulo Medeiros | Recepção | |
| `demo.recepcao2` | Aline Barros | Recepção | |
| `demo.inspetor` | Caio Nogueira | Inspetor | |
| `demo.operador1` | Bruno Tavares | Operador | habilitado em carga e descarga |
| `demo.operador2` | Larissa Pires | Operador | só descarga |
| `demo.operador3` | Rafael Moura | Operador | **sem habilitação** (C10) |
| `demo.inativo` | Tiago Brandão | Recepção | funcionário **inativo**: o login é recusado |
| *(sem login)* | Débora Freitas | Inspetor | **sem acesso**: use "criar acesso" na tela de funcionários (C15) |

O administrador é o que você criou antes com `criar-administrador`; ele não é alterado.

## Pré-requisitos

1. Banco PostgreSQL **dedicado à demonstração** e migrado: `python -m app.cli migrar`.
2. O administrador inicial já criado: `python -m app.cli criar-administrador ...`. O comando
   **não** cria administradores e recusa a carga se não houver nenhum.
3. O banco **não** pode ter operações, funcionários ou cadastros de outro uso (ver
   [Segurança](#segurança-e-idempotência)).
4. `DATABASE_URL` definida (como nos demais comandos).

## Como executar

```bash
cd server

# a senha SEMPRE entra por stdin, variável de ambiente ou digitação (nunca por argumento):
printf '%s\n' "$SENHA" | python -m app.cli carregar-demonstracao-completa \
    --confirmo-ambiente-de-demonstracao --senha-stdin
```

Formas de informar a senha (12 a 128 caracteres; passa pelo mesmo hash Argon2id do sistema):

| Forma | Como | Quando usar |
|---|---|---|
| `--senha-stdin` (preferencial) | uma linha na entrada padrão | scripts e hospedagem |
| Variável `TERMINAL_DEMO_SENHA` | `export TERMINAL_DEMO_SENHA=...` no ambiente do processo | quando o shell não permite stdin (alguns painéis de hospedagem) |
| Digitação | sem a flag e sem a variável: o comando pede duas vezes, sem eco | uso local interativo |

Ordem de prioridade: `--senha-stdin`, depois a variável, depois a digitação. A senha **nunca** é
gravada em arquivo, impressa, registrada em log nem colocada no histórico do shell (por isso não há
`--senha`). Guarde-a no gerenciador de segredos da hospedagem, não no repositório.

### Flags

| Flag | Efeito |
|---|---|
| `--confirmo-ambiente-de-demonstracao` | **Obrigatória.** Sem ela o comando recusa (saída 2) antes de ler a senha ou abrir o banco. |
| `--confirmo-producao-dedicada` | Obrigatória **além da anterior** quando `ENV=production`. Confirma que este banco de produção é exclusivo da demonstração. |
| `--senha-stdin` | Lê a senha da entrada padrão (uma linha). |

### Local (Windows / PowerShell)

```powershell
cd server
$env:DATABASE_URL = "postgresql+psycopg://usuario:SENHA_DO_BANCO@127.0.0.1:5432/terminal_demo"
python -m app.cli migrar
python -m app.cli criar-administrador --nome "Seu Nome" --login admin
python -m app.cli carregar-demonstracao-completa --confirmo-ambiente-de-demonstracao
# (o comando pede a senha dos funcionários de demonstração duas vezes, sem eco)
```

### Hospedado (banco de produção exclusivo da demonstração)

```bash
export ENV=production
export TERMINAL_DEMO_SENHA="..."      # definida no painel de segredos, não em arquivo versionado
python -m app.cli carregar-demonstracao-completa \
    --confirmo-ambiente-de-demonstracao --confirmo-producao-dedicada
```

A saída é um resumo com contagens. Em caso de recusa ou erro, a saída 1 vem com o diagnóstico, e
**nada** foi gravado.

## Segurança e idempotência

- **Tudo ou nada:** a carga roda numa transação única (com `pg_advisory_xact_lock`, então duas
  execuções simultâneas não se atropelam). Qualquer falha desfaz tudo. Nada é apagado, truncado,
  recriado ou migrado; o comando nunca altera funcionários, credenciais ou cadastros existentes.
- **Antes de gravar, o banco é diagnosticado** (somente leitura). Cada bloco (funcionários,
  recursos adicionais, histórico e cada cenário) fica em um estado:
  `não carregado`, `completo`, `parcial` ou `inconsistente`.
  - **Tudo `completo`:** responde "já está carregada" e **não altera nada** (saída 0). Pode rodar
    quantas vezes quiser. "Completo" é decidido pela **identidade** da carga (funcionários, recursos
    com seus atributos e a **quantidade** de operações de cada placa), não pelo estado atual de cada
    operação: se a demonstração já foi usada (operações iniciadas, finalizadas, canceladas,
    recursos em manutenção), a repetição do comando ainda responde "já está carregada" e não grava
    nada. Ela não "reinicia" o estado das operações.
  - **Tudo `não carregado` e sem bloqueio:** carrega.
  - **Qualquer outra combinação:** recusa com o diagnóstico (saída 1), sem gravar e **sem
    tentar completar ou corrigir**. O histórico gravado é imutável (o banco recusa `UPDATE` e
    `DELETE`), e completar uma carga pela metade não seria determinístico.
- **Bloqueios** (recusa antes de gravar): nenhum administrador ativo com acesso; operações fora
  do conjunto da demonstração; funcionários que não são da demonstração; recursos que não estão
  livres, fora de manutenção e de áreas interditadas; cadastros em conflito (por exemplo, uma
  placa `DEM1A..` com operação de outro uso).
- **Autoverificação:** ao terminar, o comando confere se o banco ficou como o plano descreve (quais
  vagas, docas e equipamentos estão ocupados ou em manutenção, quantas operações e ocorrências). Se
  não conferir, a transação inteira é desfeita.
- **Sem vazamento:** o comando não imprime `DATABASE_URL`, senhas ou hashes; num erro inesperado
  mostra só o **tipo** da exceção, porque a mensagem de um erro do banco pode trazer parâmetros.
- A carga usa o relógio do sistema como "agora" e conta a história para trás a partir dele (28
  dias, chegadas concentradas em horários de pico). Por isso a quantidade de operações é a mesma em
  qualquer data, mas as datas mudam a cada carga.

## Como testar cada cenário

Entre com o login indicado. Estados e placas valem para o retrato logo após a carga.

| Cenário | Placa / onde | O que mostrar |
|---|---|---|
| **C1** Fluxo completo do zero | `DEM1A01` (aguardando documentação) | Valide a documentação → inspeção, se pedida → autorize entrada → inicie a operação → finalize → libere. Entre como `demo.recepcao1`, `demo.inspetor`, `demo.operador1`. |
| **C2** Fila: prioritária x comum | `DEM1A07` (comum, espera há horas) e `DEM1A08` (prioritária recém-chegada) | Abra a **fila**: cada item mostra a pontuação e os fatores (peso da prioridade + minutos de espera). |
| **C3** Carga refrigerada | `DEM1A05` (aguardando entrada), `DEM1A12` (em operação) | Em **opções de entrada**: vaga livre na câmara fria, vagas ocupadas, V-11 em manutenção e "Área sem refrigeração". |
| **C4** Carga perigosa | `DEM1A06` (aguardando entrada), `DEM1A11` (em operação) | Opções de entrada: V-12 livre, ocupadas, áreas "não autorizada para carga perigosa" e a área interditada. |
| **C5** Carga frágil | `DEM1A09` (aguardando recurso), `DEM1A10` (em operação) | Só um equipamento aceita frágil e está em uso. Como `demo.operador1`, finalize `DEM1A10` e depois inicie `DEM1A09`: agora há equipamento. |
| **C6** Equipamento quebrado | `DEM1A13` (aguardando recurso) | Interrupção + ocorrência "equipamento quebrado" + Empilhadeira 1 em manutenção. Como `demo.supervisora`, tire a Empilhadeira 1 da manutenção; como `demo.operador1`, retome `DEM1A13`. |
| **C7** Documentação irregular | `DEM1A02` | Fica aguardando documentação, com ocorrência aberta. |
| **C8** Inspeção | `DEM1A03` (pendente), `DEM1A04` (reprovada) | Registre uma inspeção como `demo.inspetor` na pendente. |
| **C9** Cancelamento com motivo | `DEM1A15` (cancelada aguardando liberação) | Veja o motivo no detalhe e a ocorrência de cancelamento aberta. |
| **C10** Habilitação e permissão | `DEM1A07` | `demo.operador3` (sem habilitação) tenta iniciar: recusado. `demo.operador1` inicia. `demo.recepcao1` não resolve ocorrências (403). |
| **C11** Interdição e manutenção | Aba de recursos | "Área de contingência" interditada, V-11 e D-07 em manutenção. |
| **C12** Pendências de finalizadas | `DEM1A14` + 3 finalizadas com ocorrência aberta | Liberação com ocorrência aberta; lista de pendências. |
| **C13** Placa ativa e placa já cadastrada | Registrar chegada com `DEM1A01` e com `DEM1A16` ou `DEM1A17` | `DEM1A01` já tem operação ativa: recusada (409). `DEM1A16` e `DEM1A17` estão cadastradas e sem operação ativa: a chegada é aceita e reaproveita o cadastro do caminhão (e o motorista pelo documento). |
| **C14** Relatórios | Relatório com período de 7 e de 30 dias | Todos os indicadores têm dados: finalizadas, canceladas, caminhões atendidos, tempos médios, ocorrências por tipo, interrupções, maiores esperas. |
| **C15** Funcionários | Como administrador | Filtros por função e situação; "criar acesso" para Débora Freitas; redefinir senha; o inativo não consegue entrar. |
| **C16** Paginação | Lista de ocorrências | 79 ocorrências; use `limite` 20 e navegue. |
| **C17** Caminhão recorrente | Histórico por placa `DEM1A01` | 23 operações (mais de 20): teste a paginação do histórico. |

> Os testes de integração rodam essas verificações pela API real (`tests/integration/test_demonstracao_completa.py`),
> mas a conferência visual na interface continua sendo uma etapa manual.

## Limitações

- **Só desenvolvimento e demonstração.** Não há comando de desfazer e o histórico é imutável.
- A carga não "completa" cargas parciais nem corrige divergências: diagnostica e para.
- O estado das operações ativas é um retrato do momento da carga. Depois de usar a demonstração
  (iniciar, finalizar etc.), ela deixa de estar "como nova", mas o comando **não** a restaura: se a
  carga continua reconhecível (mesmos funcionários, recursos e quantidade de operações por placa),
  ele responde "já está carregada" sem gravar nada. Ele só **recusa** se encontrar algo parcial,
  inconsistente ou em conflito (por exemplo, uma operação a mais numa placa `DEM1A..`). Para
  reapresentar do zero, use um banco novo.
- Os horários são relativos ao momento da carga; a fila e as esperas "andam" com o tempo real.
  Rode a carga pouco antes de apresentar.
- Foi validada em 01/12/2026 num banco PostgreSQL isolado no Docker, com `ENV=production` e as
  confirmações exigidas: três cargas seguidas deixaram os mesmos ids e totais, e o banco original do
  projeto não foi tocado. Isso não cobre o fluxo completo de operações (chegada → liberação) nem o
  Front contra essa API dentro de contêiner (ver os READMEs).
- A conferência visual no navegador não faz parte deste comando.
- Regra da demonstração: as áreas autorizadas para carga perigosa são compartilháveis. Uma carga
  comum só usa vagas especiais quando não há vaga convencional livre; carga perigosa continua
  restrita às áreas autorizadas. As docas seguem preferência parecida: áreas sem característica
  especial antes das especiais e, dentro do nível, doca do tipo da operação antes da doca sem tipo.

## Ambiente limpo (sem comandos destrutivos automáticos)

O comando nunca apaga nada. Para recomeçar, **crie outro banco** e carregue nele, em vez de limpar
o antigo:

```sql
-- no psql, como um usuário que possa criar bancos (você digita; nada disso é automático)
CREATE DATABASE terminal_demo_2;
```

Depois: `DATABASE_URL` apontando para o novo banco → `migrar` → `criar-administrador` →
`carregar-demonstracao-completa`. O banco antigo pode ser apagado manualmente, quando você quiser,
com `DROP DATABASE` (ação sua, consciente, e irreversível). Com Docker Compose, o equivalente é
subir um volume novo; apagar o volume atual (`docker compose down -v`) também é uma decisão manual
e destrói os dados.
