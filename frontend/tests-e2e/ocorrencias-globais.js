// E6.2 · gestão global de ocorrências, no navegador, contra a API real (banco de TESTE).
// Fluxo: registrar ocorrência -> finalizar a operação -> tela global -> detalhe -> resolver -> conferir.
// Preparação das operações pela API (a jornada pela interface já é coberta por fluxoA/fluxoB);
// consulta, detalhe, filtros, resolução e permissões são feitos pela interface.
const L = require('./lib'); const { ok } = L; const P = require('./perm-lib.js');
// Ocorrências nunca são apagadas (é o ponto da funcionalidade): textos únicos por execução evitam colisão com rodadas anteriores.
const id = Date.now().toString(36).slice(-5);
const descA = `Avaria na cancela (E2E ${id})`, descB = `Atraso no portão (E2E ${id})`, descC = `Lacre rompido (E2E ${id})`, descD = `Atraso em massa (E2E ${id})`;
const corpo = async (pg) => (await pg.locator('body').innerText()).replace(/\s+/g, ' ');
const linhas = (pg) => pg.locator('main a[href*="ocorrencia="]');
const registrar = async (op, tipo, descricao, severidade = 'media') => (await P.call('recepcao', 'POST', `/operations/${op.id}/occurrences`, { tipo, descricao, severidade })).body.ocorrencias.at(-1);
const global = async (login, q = '') => (await P.call(login, 'GET', `/occurrences${q}`)).body;
const ir = async (pg, caminho) => { await pg.goto(L.BASE + caminho); await pg.waitForSelector('main h1', { timeout: 15000 }); await pg.waitForTimeout(1200); };
// A lista é paginada ("Mostrar mais") e ordenada abertas primeiro, mais recentes antes: em um banco com muitos registros os textos
// desta rodada podem não estar na primeira página. Estes auxiliares carregam páginas até o que se procura aparecer (ou a lista acabar),
// sem supor quantos registros existem.
const maisPaginas = async (pg) => {
  const botao = pg.getByRole('button', { name: 'Mostrar mais' });
  if (!(await botao.count())) return false;
  const antes = await linhas(pg).count();
  await botao.click();
  await pg.waitForFunction((n) => document.querySelectorAll('main a[href*="ocorrencia="]').length > n, antes, { timeout: 15000 });
  return true;
};
const carregarAte = async (pg, texto) => {
  for (let i = 0; i < 60; i++) {
    if ((await corpo(pg)).includes(texto)) return true;
    if (!(await maisPaginas(pg))) return (await corpo(pg)).includes(texto);
  }
  return false;
};
// Carrega a aba inteira. Devolve true se ficou completa; false se a tela parou no limite máximo (aviso "Mostrando as N mais recentes de T").
const carregarTudo = async (pg) => {
  for (let i = 0; i < 60 && (await maisPaginas(pg)); i++);
  return (await pg.getByText(/Mostrando as \d+ mais recentes de \d+/).count()) === 0;
};

(async () => {
  // ---- preparação (API) ----
  const A = await P.noPatio(); const ocA = await registrar(A, 'ACIDENTE', descA, 'alta');
  ok('Prep: ocorrência registrada DURANTE a operação (no pátio)', ocA && (await P.call('supervisor', 'GET', `/operations/${A.id}`)).body.estado === 'NO_PATIO');
  for (const [login, caminho] of [['operador', 'start'], ['operador', 'finish'], ['recepcao', 'release']]) await P.call(login, 'POST', `/operations/${A.id}/${caminho}`);
  ok('Prep: operação A finalizada (fora das listas operacionais)', (await P.call('supervisor', 'GET', `/operations/${A.id}`)).body.estado === 'FINALIZADO' && !(await P.call('supervisor', 'GET', '/operations')).body.some((o) => o.id === A.id));
  const B = await P.noPatio(); const ocB = await registrar(B, 'ATRASO', descB, 'baixa');
  const C = await P.noPatio(); const ocC = await registrar(C, 'CARGA_DIVERGENTE', descC, 'critica');

  // ---- API direta ----
  const semToken = await fetch(L.API + '/occurrences');
  ok('API: sem token a consulta global é 401', semToken.status === 401);
  const g0 = await global('supervisor');
  ok('API: consulta global traz a ocorrência da operação FINALIZADA com placa e estado', (await global('supervisor', `?operacao_id=${A.id}`)).itens.some((i) => i.ocorrencia.id === ocA.id && i.operacao.placa === A.placa && i.operacao.estado === 'FINALIZADO'));

  // ---- interface: supervisor ----
  const sup = await L.novo(); const pg = sup.page; await L.entrar(pg, 'supervisor');
  await pg.getByRole('navigation', { name: 'Navegação principal' }).getByRole('link', { name: 'Ocorrências' }).click();
  await pg.waitForSelector('main h1', { timeout: 15000 }); await pg.waitForTimeout(1500);
  ok('UI: "Ocorrências" está na navegação e abre a tela', /\/ocorrencias$/.test(pg.url()) && (await pg.locator('main h1').innerText()) === 'Ocorrências');
  for (const p of [A.placa, B.placa, C.placa]) await carregarAte(pg, p);
  let t = await corpo(pg);
  ok('UI: aba "Abertas" é a padrão e mostra as 3 ocorrências abertas (inclusive a de operação finalizada)', [A.placa, B.placa, C.placa].every((p) => t.includes(p)) && t.includes(descA));
  const chipAbertas = await pg.locator('nav[aria-label="Filtrar por estado"] a[aria-current="true"]').innerText();
  ok('UI: chip selecionado é "Abertas" com contador', /Abertas\s*\d+/.test(chipAbertas.replace(/\s+/g, ' ')), chipAbertas.replace(/\s+/g, ' '));
  const linhaA = linhas(pg).filter({ hasText: A.placa });
  const txtA = (await linhaA.innerText()).replace(/\s+/g, ' ');
  ok('UI: linha da ocorrência de operação finalizada mostra estado da operação, status e severidade em texto', /Finalizado/.test(txtA) && /Aberta/.test(txtA) && /Alta/i.test(txtA) && /Acidente/.test(txtA), txtA);
  ok('UI: linha de operação ativa mostra "No pátio"', /No pátio/.test((await linhas(pg).filter({ hasText: B.placa }).innerText())));
  await pg.screenshot({ path: 'shots/G-lista-abertas.png' });

  // detalhe da ocorrência de operação finalizada
  await linhaA.click(); await pg.waitForSelector('aside[aria-label="Detalhe da ocorrência"]'); await pg.waitForTimeout(500);
  const painel = pg.locator('aside[aria-label="Detalhe da ocorrência"]');
  let pt = (await painel.innerText()).replace(/\s+/g, ' ');
  ok('UI: detalhe mostra placa, transportadora, operação finalizada, impacto e data de registro', pt.includes(A.placa) && /Transp Perm/.test(pt) && /Finalizado/.test(pt) && /Impacto/.test(pt) && /Registrada/.test(pt), pt.slice(0, 220));
  ok('UI: detalhe de operação finalizada explica que não está mais na Fila e não oferece link para ela', /já foi finalizada/.test(pt) && (await painel.getByRole('link', { name: /na Fila/ }).count()) === 0);
  ok('UI: supervisão vê "Resolver ocorrência"', (await painel.getByRole('button', { name: 'Resolver ocorrência' }).count()) === 1);
  await pg.screenshot({ path: 'shots/G-detalhe-finalizada.png' });
  // detalhe de operação ativa: link para a Fila
  await linhas(pg).filter({ hasText: B.placa }).click(); await pg.waitForTimeout(700);
  ok('UI: detalhe de operação ativa oferece "Ver <placa> na Fila"', (await painel.getByRole('link', { name: new RegExp(`Ver ${B.placa} na Fila`) }).count()) === 1);

  // resolver a ocorrência da operação FINALIZADA
  await linhaA.click(); await pg.waitForTimeout(600);
  const abertasAntes = (await global('supervisor')).abertas;
  await painel.getByRole('button', { name: 'Resolver ocorrência' }).click(); await pg.waitForTimeout(500);
  const dlg = L.dlg(pg);
  ok('UI: diálogo de resolução explica o efeito', /não muda a etapa do caminhão/.test(await dlg.innerText()));
  await dlg.getByRole('button', { name: 'Resolver ocorrência', exact: true }).click(); await pg.waitForTimeout(2500);
  t = await corpo(pg);
  ok('UI: aviso de sucesso e o painel fecha (a aba "Abertas" não tem mais a ocorrência)', /Ocorrência resolvida/.test(t) && (await pg.locator('aside[aria-label="Detalhe da ocorrência"]').count()) === 0 && !t.includes(descA) && !/\bocorrencia=/.test(pg.url()), pg.url());
  const g1 = await global('supervisor');
  // Contadores vêm da consulta geral; o registro específico, do filtro por operação (a lista geral é paginada e ordenada, e em um banco cheio ele pode não estar na primeira página).
  const apiA = (await global('supervisor', `?operacao_id=${A.id}`)).itens.find((i) => i.ocorrencia.id === ocA.id);
  ok('API: ocorrência RESOLVIDA com data e responsável; operação segue FINALIZADA', apiA.ocorrencia.estado === 'RESOLVIDA' && apiA.ocorrencia.resolvida_em && apiA.ocorrencia.resolvida_por && apiA.operacao.estado === 'FINALIZADO');
  ok('API: contadores acompanham (abertas -1, resolvidas +1)', g1.abertas === abertasAntes - 1 && g1.resolvidas === g0.resolvidas + 1, `${g1.abertas} abertas, ${g1.resolvidas} resolvidas`);
  const chips = (await pg.locator('nav[aria-label="Filtrar por estado"]').innerText()).replace(/\s+/g, ' ');
  ok('UI: contadores dos chips atualizados sem recarregar a página', new RegExp(`Abertas ${g1.abertas}`).test(chips) && new RegExp(`Resolvidas ${g1.resolvidas}`).test(chips), chips);
  const hist = (await P.call('supervisor', 'GET', `/operations/${A.id}`)).body.historico;
  ok('API: a resolução ficou no histórico da operação finalizada', /Ocorrência resolvida/.test(hist.at(-1).descricao));

  // aba Resolvidas
  await pg.getByRole('link', { name: /^Resolvidas/ }).click(); await pg.waitForTimeout(1500);
  await carregarAte(pg, descA);
  t = await corpo(pg);
  ok('UI: aba "Resolvidas" lista a ocorrência resolvida (continua registrada) e não lista as abertas', t.includes(descA) && !t.includes(descB) && /Resolvida/.test(await linhas(pg).filter({ hasText: A.placa }).innerText()));
  await linhas(pg).filter({ hasText: A.placa }).click(); await pg.waitForTimeout(700);
  pt = (await painel.innerText()).replace(/\s+/g, ' ');
  ok('UI: detalhe de resolvida mostra "Resolvida" com data, sem botão de resolver', /Resolvida \d{2}\/\d{2}/.test(pt) && (await painel.getByRole('button', { name: 'Resolver ocorrência' }).count()) === 0 && /permanece consultável/.test(pt), pt.slice(0, 260));
  await pg.reload(); await pg.waitForSelector('aside[aria-label="Detalhe da ocorrência"]', { timeout: 15000 }); await pg.waitForTimeout(800);
  ok('UI: recarregar a página mantém aba e ocorrência selecionada (URL)', /estado=RESOLVIDA/.test(pg.url()) && /ocorrencia=/.test(pg.url()) && (await painel.innerText()).includes(A.placa));
  await pg.screenshot({ path: 'shots/G-resolvida.png' });
  await pg.getByRole('link', { name: /^Todas/ }).click(); await pg.waitForTimeout(1500);
  // As abertas vêm antes das resolvidas: com muitos registros a resolvida desta rodada só aparece depois das demais páginas.
  // Se a tela parou no limite máximo (aviso de truncamento), a resolvida pode legitimamente ficar de fora e é conferida na aba "Resolvidas".
  const todasCompleta = await carregarTudo(pg); t = await corpo(pg);
  ok('UI: aba "Todas" lista abertas e resolvidas', t.includes(descB) && t.includes(descC) && (t.includes(descA) || !todasCompleta));

  // erro ao resolver (409): outra pessoa resolveu antes
  await pg.getByRole('link', { name: /^Abertas/ }).click(); await pg.waitForTimeout(1200);
  await carregarAte(pg, B.placa);
  await linhas(pg).filter({ hasText: B.placa }).click(); await pg.waitForTimeout(600);
  const adm = await P.call('administrador' === 'x' ? 'supervisor' : 'supervisor', 'POST', `/operations/${B.id}/occurrences/${ocB.id}/resolve`);
  ok('Prep: outra pessoa resolve a ocorrência B pela API', adm.status === 200);
  await painel.getByRole('button', { name: 'Resolver ocorrência' }).click(); await pg.waitForTimeout(400);
  await L.dlg(pg).getByRole('button', { name: 'Resolver ocorrência', exact: true }).click(); await pg.waitForTimeout(2500);
  t = await corpo(pg);
  ok('UI: resolver algo já resolvido mostra a mensagem do servidor (409) em aviso', /já está resolvida|já foi resolvida|resolvida/i.test(t.replace(descB, '')) && (await pg.locator('[role="alert"], [role="status"]').filter({ hasText: /resolvid/i }).count()) >= 1, t.slice(0, 160));
  ok('UI: depois do conflito a lista é relida (B sai de "Abertas")', !t.includes(descB));
  if (await L.dlg(pg).count()) await pg.keyboard.press('Escape');

  // ---- permissões: recepção consulta, não resolve ----
  const rec = await L.novo(); await L.entrar(rec.page, 'recepcao'); const pr = rec.page;
  await ir(pr, '/ocorrencias');
  ok('UI recepção: vê a lista global (consulta é de todas as funções)', await carregarAte(pr, descC));
  await linhas(pr).filter({ hasText: C.placa }).click(); await pr.waitForSelector('aside[aria-label="Detalhe da ocorrência"]'); await pr.waitForTimeout(600);
  const pp = pr.locator('aside[aria-label="Detalhe da ocorrência"]');
  ok('UI recepção: sem botão de resolver, com aviso de que só a supervisão resolve', (await pp.getByRole('button', { name: 'Resolver ocorrência' }).count()) === 0 && /Somente a supervisão resolve/.test(await pp.innerText()));
  const negada = await P.call('recepcao', 'POST', `/operations/${C.id}/occurrences/${ocC.id}/resolve`);
  const aindaAberta = (await global('supervisor', `?operacao_id=${C.id}`)).itens.find((i) => i.ocorrencia.id === ocC.id).ocorrencia.estado === 'ABERTA';
  ok('API: recepção tentando resolver direto recebe 403 e a ocorrência continua ABERTA', negada.status === 403 && aindaAberta, `HTTP ${negada.status}`);
  for (const login of ['inspetor', 'operador']) {
    const r = await P.call(login, 'POST', `/operations/${C.id}/occurrences/${ocC.id}/resolve`);
    ok(`API: ${login} tentando resolver direto recebe 403`, r.status === 403);
  }
  await pr.screenshot({ path: 'shots/G-recepcao-sem-resolver.png' });

  // ---- estados de erro e vazio ----
  await pr.route('**/occurrences**', (r) => r.abort());
  await pr.reload(); await pr.waitForTimeout(2500);
  t = await corpo(pr);
  ok('UI: falha de comunicação mostra erro com "Tentar novamente"', /Não foi possível carregar as ocorrências/.test(t) && (await pr.getByRole('button', { name: 'Tentar novamente' }).count()) >= 1);
  await pr.unroute('**/occurrences**');
  await pr.getByRole('button', { name: 'Tentar novamente' }).first().click(); await pr.waitForTimeout(2000);
  ok('UI: "Tentar novamente" recupera a lista', await carregarAte(pr, descC));
  await pr.screenshot({ path: 'shots/G-erro-recuperado.png' });
  // 401 com sessão vencida: volta ao login
  const anon = await L.novo(); await anon.page.goto(L.BASE + '/ocorrencias'); await anon.page.waitForURL(/\/login/, { timeout: 15000 });
  ok('UI: sem sessão, /ocorrencias leva ao login', /\/login/.test(anon.page.url()));

  // ---- paginação ("Mostrar mais") ----
  const D = await P.noPatio();
  for (let i = 0; i < 52; i++) await P.call('recepcao', 'POST', `/operations/${D.id}/occurrences`, { tipo: 'ATRASO', descricao: `${descD} #${i}`, severidade: 'baixa' });
  await ir(pg, '/ocorrencias'); await pg.waitForTimeout(1000);
  const n1 = await linhas(pg).count();
  ok('UI: a primeira página traz 50 ocorrências e oferece "Mostrar mais"', n1 === 50 && (await pg.getByRole('button', { name: 'Mostrar mais' }).count()) === 1, `${n1} linhas`);
  // Carrega página após página até o botão sumir (qualquer que seja o volume do banco). Ao fim, ou a aba está completa
  // (linhas = total da API) ou a tela parou no limite máximo, avisando "Mostrando as N mais recentes de T" (linhas < total).
  const completa = await carregarTudo(pg);
  const total = (await global('supervisor', '?estado=ABERTA')).total; const n2 = await linhas(pg).count();
  const hrefs = await linhas(pg).evaluateAll((els) => els.map((e) => e.getAttribute('href')));
  ok('UI: "Mostrar mais" traz o restante, sem repetir linhas, e o botão some', n2 > n1 && n2 <= total && (completa ? n2 === total : n2 < total) && new Set(hrefs).size === n2 && (await pg.getByRole('button', { name: 'Mostrar mais' }).count()) === 0, `${n2} de ${total}${completa ? '' : ' (limite da tela)'}`);
  await pg.screenshot({ path: 'shots/G-mostrar-mais.png' });

  // ---- estado vazio (resolve tudo pela API) ----
  // A API entrega no máximo 500 por consulta: repete até não restar nenhuma aberta (qualquer que seja o volume).
  for (let rodada = 0; rodada < 100; rodada++) {
    const abertas = (await global('supervisor', '?estado=ABERTA&limite=500')).itens;
    if (!abertas.length) break;
    for (const i of abertas) await P.call('supervisor', 'POST', `/operations/${i.operacao.id}/occurrences/${i.ocorrencia.id}/resolve`);
  }
  await ir(pg, '/ocorrencias'); t = await corpo(pg);
  ok('UI: sem ocorrências abertas mostra a mensagem de lista vazia e o contador zerado', /Nenhuma ocorrência aberta no momento/.test(t) && /Abertas 0/.test((await pg.locator('nav[aria-label="Filtrar por estado"]').innerText()).replace(/\s+/g, ' ')));
  await pg.screenshot({ path: 'shots/G-vazio.png' });

  // ---- layout responsivo ----
  for (const w of [1280, 1024, 768, 390]) {
    await pg.setViewportSize({ width: w, height: 900 }); await pg.goto(L.BASE + '/ocorrencias?estado=todas'); await pg.waitForTimeout(1500);
    const sem = await pg.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
    ok(`UI: ${w}px sem rolagem horizontal`, sem);
    if (w === 390) await pg.screenshot({ path: 'shots/G-390.png' });
  }

  // ---- limpeza ----
  for (const op of [B, C, D]) await P.limparOp(op.id);
  const erros = [...sup.erros, ...rec.erros].filter((e) => !/Failed to load resource|net::ERR|status of 4|ERR_FAILED/.test(e));
  ok('Console sem erros de aplicação durante o roteiro', erros.length === 0, erros.slice(0, 3).join(' | '));
  await sup.browser.close(); await rec.browser.close(); await anon.browser.close();
  const fl = L.resultados.filter((x) => !x.ok); console.log(`\n${L.resultados.length - fl.length}/${L.resultados.length} ok`); if (fl.length) process.exit(1);
})().catch((e) => { console.error('ERRO', e.message.split('\n').slice(0, 8).join('\n')); process.exit(1); });
