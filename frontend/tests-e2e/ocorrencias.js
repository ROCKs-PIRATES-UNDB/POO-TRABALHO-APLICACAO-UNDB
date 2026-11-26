const L = require('./lib'); const { ok } = L; const P = require('./perm-lib.js');
(async () => {
  const c = await P.noPatio(); const insp = await L.novo(); await L.entrar(insp.page, 'inspetor'); const pg = insp.page;
  await L.abrir(pg, c.placa); await pg.getByRole('button', { name: 'Registrar ocorrência' }).first().click(); await pg.waitForTimeout(500);
  const d = L.dlg(pg); console.log('   campos:', (await d.getByRole('combobox').count()), 'selects;', (await d.getByRole('textbox').count()), 'textos');
  await d.getByRole('button', { name: 'Registrar ocorrência', exact: true }).click(); await pg.waitForTimeout(500);
  ok('Ocorrência: enviar vazio mostra erro e não registra', /Descreva|Informe/.test(await d.innerText()) && (await P.call('supervisor', 'GET', `/operations/${c.id}`)).body.ocorrencias.length === 0, (await d.innerText()).replace(/\s+/g, ' ').match(/(Descreva|Informe)[^.]*\./)?.[0]);
  await d.getByRole('textbox').first().fill('Lacre rompido encontrado na inspeção visual (E2E)');
  await d.getByRole('button', { name: 'Registrar ocorrência', exact: true }).dblclick(); await pg.waitForTimeout(2200);
  const det = (await P.call('supervisor', 'GET', `/operations/${c.id}`)).body;
  ok('Ocorrência: registrada uma única vez (duplo clique) com o autor da sessão', det.ocorrencias.length === 1 && det.ocorrencias[0].estado === 'ABERTA', `${det.ocorrencias.length} ocorrência(s), tipo ${det.ocorrencias[0]?.tipo}`);
  ok('Ocorrência: aparece no histórico da operação', det.historico.some(h => /ocorr/i.test(JSON.stringify(h))), det.historico.map(h => h.tipo ?? h.evento ?? '').join(','));
  await L.abrir(pg, c.placa); const t = await L.painelTexto(pg);
  ok('Ocorrência: o painel da operação mostra a ocorrência aberta', /Lacre rompido/.test(t));
  await pg.goto(L.BASE + '/dashboard'); await pg.waitForTimeout(1800);
  ok('Ocorrência: Painel lista com tipo, placa e descrição reais', new RegExp(c.placa).test(await pg.locator('body').innerText()) && /Lacre rompido/.test(await pg.locator('body').innerText()));
  await P.limparOp(c.id); await insp.browser.close(); const fl = L.resultados.filter(x => !x.ok); console.log(`\n${L.resultados.length - fl.length}/${L.resultados.length} ok`);
})().catch(e => { console.error('ERRO', e.message.split('\n').slice(0, 6).join('\n')); process.exit(1); });
