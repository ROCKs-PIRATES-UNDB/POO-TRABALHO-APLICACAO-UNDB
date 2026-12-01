// Telas de consulta e gestão: Relatórios, Funcionários, Pátio (filtros), Ocorrências (resolver) e responsividade.
const L = require('./lib'); const { ok } = L; const P = require('./perm-lib.js');
const nomeNovo = 'Func Tela ' + P.S, loginNovo = 'tela' + P.S.toLowerCase();
(async () => {
  const adm = await L.novo(); const sup = await L.novo();
  await L.entrar(adm.page, 'admin'); await L.entrar(sup.page, 'supervisor');
  // ---------- Relatórios ----------
  const r = sup.page; await r.goto(L.BASE + '/relatorios'); await r.waitForTimeout(2200);
  const num = async (rotulo) => Number((await r.locator('section[aria-label="Resumo do período"] > *').filter({ hasText: rotulo }).first().innerText()).match(/\d+/)?.[0]);
  const hoje = new Date(); const dia = (d) => d.toISOString().slice(0, 10);
  const de = new Date(hoje.getTime() - 6 * 86400000); de.setUTCHours(0, 0, 0, 0); const ate = new Date(Date.UTC(hoje.getUTCFullYear(), hoje.getUTCMonth(), hoje.getUTCDate() + 1));
  const api = (await P.call('supervisor', 'GET', `/reports/summary?de=${encodeURIComponent(de.toISOString())}&ate=${encodeURIComponent(ate.toISOString())}`)).body;
  ok('Relatórios: "Caminhões atendidos" confere com a API', await num('Caminhões atendidos') === api.caminhoes_atendidos, `${await num('Caminhões atendidos')} vs ${api.caminhoes_atendidos}`);
  // O total de operações finalizadas (concluídas e canceladas) aparece no bloco de cargas por característica.
  const totalOps = `${api.finalizadas} ${api.finalizadas === 1 ? 'operação' : 'operações'} no período`;
  ok('Relatórios: total de operações finalizadas confere com a API', api.finalizadas === 0 || (await r.locator('body').innerText()).includes(totalOps), totalOps);
  ok('Relatórios: Concluídas e Canceladas conferem com a API', await num('Concluídas') === api.concluidas && await num('Canceladas') === api.canceladas, `${api.concluidas}/${api.canceladas}`);
  ok('Relatórios: Interrupções conferem com a API', await num('Interrupções') === api.interrupcoes);
  const totalTipos = Object.values(api.ocorrencias_por_tipo).reduce((a, b) => a + b, 0);
  ok('Relatórios: total de ocorrências por tipo confere com a API', (await r.locator('body').innerText()).includes(`${totalTipos} no período`), String(totalTipos));
  // período futuro → vazio sem inventar números
  await r.getByLabel('De', { exact: true }).fill('2030-01-01'); await r.getByLabel('Até', { exact: true }).fill('2030-01-31'); await r.getByRole('button', { name: 'Consultar' }).click(); await r.waitForTimeout(1800);
  ok('Relatórios: período sem operações mostra zeros e "—" nas médias', await num('Caminhões atendidos') === 0 && await num('Concluídas') === 0 && await num('Canceladas') === 0 && /—/.test(await r.locator('body').innerText()) && /Nenhuma ocorrência/.test(await r.locator('body').innerText()));
  // intervalo > 366 dias → mensagem do servidor
  await r.getByLabel('De', { exact: true }).fill('2020-01-01'); await r.getByLabel('Até', { exact: true }).fill('2026-11-25'); await r.getByRole('button', { name: 'Consultar' }).click(); await r.waitForTimeout(1800);
  const t366 = await r.locator('[role=alert]').allInnerTexts();
  ok('Relatórios: período acima de 366 dias → erro do servidor visível', t366.join(' ').length > 5, t366.join(' | ').replace(/\s+/g, ' '));
  ok('Relatórios: após o erro não restam números do período anterior', (await r.locator('section[aria-label="Resumo do período"]').count()) === 0, '');
  // data final anterior à inicial
  await r.getByLabel('De', { exact: true }).fill('2026-11-25'); await r.getByLabel('Até', { exact: true }).fill('2026-11-20'); await r.getByRole('button', { name: 'Consultar' }).click(); await r.waitForTimeout(800);
  ok('Relatórios: data final anterior à inicial → erro local', /não pode ser anterior/.test(await r.locator('body').innerText()));
  // ---------- Funcionários ----------
  const a = adm.page; await a.goto(L.BASE + '/funcionarios'); await a.waitForTimeout(2000);
  const emp = (await P.call('admin', 'GET', '/employees')).body;
  ok('Funcionários: contagem confere com a API', (await a.locator('body').innerText()).includes(`${emp.length} cadastrados`), String(emp.length));
  await a.getByRole('button', { name: 'Novo funcionário' }).click(); await a.waitForTimeout(400);
  const dlg = L.dlg(a);
  await dlg.getByRole('button', { name: 'Cadastrar', exact: true }).click(); await a.waitForTimeout(400);
  ok('Funcionários: cadastro vazio mostra os erros dos campos', /Informe o nome/.test(await dlg.innerText()) && /Informe o login/.test(await dlg.innerText()));
  await dlg.getByLabel('Nome').fill(nomeNovo); await dlg.getByLabel('Login').fill('operador'); await dlg.getByLabel('Senha inicial').fill('curta');
  await dlg.getByRole('button', { name: 'Cadastrar', exact: true }).click(); await a.waitForTimeout(500);
  ok('Funcionários: senha curta é barrada antes de enviar', /senha|caracteres/i.test(await dlg.innerText()) && (await P.call('admin', 'GET', '/employees')).body.length === emp.length, (await dlg.innerText()).replace(/\s+/g, ' ').match(/[^.]*(caracteres|senha)[^.]*\./i)?.[0]);
  await dlg.getByLabel('Senha inicial').fill(P.SENHA); await dlg.getByRole('button', { name: 'Cadastrar', exact: true }).click(); await a.waitForTimeout(1800);
  ok('Funcionários: login duplicado → erro do servidor, diálogo aberto e dados mantidos', (await dlg.count()) === 1 && (await dlg.getByLabel('Nome').inputValue()) === nomeNovo && /login|existe|uso|já/i.test(await dlg.innerText()), (await dlg.innerText()).replace(/\s+/g, ' ').match(/[^.]*(já|existe|uso)[^.]*\./i)?.[0]);
  await dlg.getByLabel('Login').fill(loginNovo); await dlg.getByRole('button', { name: 'Cadastrar', exact: true }).dblclick(); await a.waitForTimeout(2200);
  const emp2 = (await P.call('admin', 'GET', '/employees')).body;
  ok('Funcionários: cadastro com duplo clique cria apenas um registro', emp2.filter(f => f.nome === nomeNovo).length === 1 && emp2.length === emp.length + 1, `${emp2.length - emp.length} novo(s)`);
  ok('Funcionários: o novo funcionário aparece na lista sem recarregar', (await a.locator('body').innerText()).includes(nomeNovo));
  const novo = emp2.find(f => f.nome === nomeNovo);
  ok('Funcionários: novo funcionário consegue entrar com o login criado', !!(await L.apiLogin(loginNovo)));
  await a.getByRole('button', { name: `Editar ${nomeNovo}` }).click(); await a.waitForTimeout(400);
  await L.dlg(a).getByLabel('Ativo').uncheck(); await L.dlg(a).getByRole('button', { name: 'Salvar', exact: true }).click(); await a.waitForTimeout(1800);
  ok('Funcionários: desativar pela interface impede o login (efeito real)', !(await L.apiLogin(loginNovo)) && (await P.call('admin', 'GET', '/employees')).body.find(f => f.id === novo.id).ativo === false);
  ok('Funcionários: lista mostra "Inativo"', /Inativo/.test(await a.locator('body').innerText()));
  // ---------- Pátio: filtros ----------
  const p = sup.page; await p.goto(L.BASE + '/patio'); await p.waitForTimeout(2000);
  const rs = (await P.call('supervisor', 'GET', '/resources')).body;
  const livres = [...rs.vagas, ...rs.docas].filter(x => x.estado === 'LIVRE' && !(x.area_interditada)).length, ocup = [...rs.vagas, ...rs.docas].filter(x => x.estado === 'OCUPADO').length;
  const chip = async (nome) => Number((await p.getByRole('link', { name: new RegExp('^' + nome) }).first().innerText().catch(async () => (await p.getByRole('button', { name: new RegExp('^' + nome) }).first().innerText()))).match(/\d+/)?.[0]);
  ok('Pátio: contadores Livres/Ocupados conferem com /resources', await chip('Livres') === livres && await chip('Ocupados') === ocup, `${await chip('Livres')}/${await chip('Ocupados')} vs ${livres}/${ocup}`);
  await p.goto(L.BASE + '/patio?filtro=ocupados'); await p.waitForTimeout(1500);
  const total = await p.locator('main a[class*="opacity-40"]').count(), visiveis = await p.locator('main a').filter({ hasText: /^(V|D)-\d+/ }).count();
  ok('Pátio: filtro "ocupados" atenua (não esconde) os recursos fora do filtro — 6 vagas+docas livres atenuadas', total >= 6, `${total} atenuados de ${visiveis}`);
  // ---------- Ocorrências: abrir e resolver pela interface ----------
  const seed = JSON.parse(require('fs').readFileSync('seed.json'));
  const det = (await P.call('supervisor', 'GET', `/operations/${seed.ent.id}`)).body; const oc = det.ocorrencias.find(o => o.estado === 'ABERTA');
  await sup.page.goto(`${L.BASE}/dashboard?ocorrencia=${oc.id}`); await sup.page.waitForTimeout(1800);
  const painel = await sup.page.locator('body').innerText();
  ok('Ocorrências: detalhe abre com a descrição real e a severidade real', /Divergência de volumes/.test(painel) && /Alta/.test(painel), '');
  await sup.page.getByRole('button', { name: /Resolver ocorrência/ }).first().click(); await sup.page.waitForTimeout(500);
  await L.dlg(sup.page).getByRole('button', { name: 'Resolver ocorrência', exact: true }).click(); await sup.page.waitForTimeout(2000);
  const det2 = (await P.call('supervisor', 'GET', `/operations/${seed.ent.id}`)).body;
  ok('Ocorrências: resolver pela interface muda o estado no servidor', det2.ocorrencias.find(o => o.id === oc.id).estado !== 'ABERTA', det2.ocorrencias.find(o => o.id === oc.id).estado);
  ok('Ocorrências: Painel atualiza a contagem sem recarregar', /1 aberta\b/.test(await sup.page.locator('body').innerText()), (await sup.page.locator('body').innerText()).match(/\d+ abertas?/)?.[0]);
  // ---------- Responsividade ----------
  for (const [w, h] of [[1280, 800], [1024, 768], [768, 1024], [390, 844]]) {
    const c = await sup.browser.newContext({ viewport: { width: w, height: h } }); const pg = await c.newPage(); await pg.addInitScript(() => {});
    const t = (await P.apiLogin('supervisor')); await pg.goto(L.BASE + '/login'); await pg.getByLabel('Login').fill('supervisor'); await pg.getByLabel('Senha').fill(P.SENHA); await pg.getByRole('button', { name: /^Entrar/ }).click(); await pg.waitForURL(u => !/login/.test(u.pathname)); await pg.waitForTimeout(1200);
    for (const rota of ['/dashboard', '/fila', '/patio', '/relatorios']) {
      await pg.goto(L.BASE + rota); await pg.waitForTimeout(1500);
      const sobra = await pg.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      ok(`Layout ${w}px ${rota}: sem rolagem horizontal da página`, sobra <= 1, `sobra ${sobra}px`);
      if (rota === '/dashboard' || rota === '/patio') await pg.screenshot({ path: `shots/resp-${w}${rota.replace('/', '-')}.png` });
    }
    await c.close();
  }
  ok('Console sem erros inesperados', [adm, sup].every(x => x.erros.filter(m => !/409|422|400|Failed to load resource/.test(m)).length === 0), [adm, sup].flatMap(x => x.erros).slice(0, 3).join(' | '));
  await adm.browser.close(); await sup.browser.close();
  const fl = L.resultados.filter(x => !x.ok); console.log(`\n${L.resultados.length - fl.length}/${L.resultados.length} ok`);
})().catch(e => { console.error('ERRO', e.message.split('\n').slice(0, 8).join('\n')); process.exit(1); });
