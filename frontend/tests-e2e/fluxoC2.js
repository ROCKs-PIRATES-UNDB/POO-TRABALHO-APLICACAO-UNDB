// Fluxo C (restante): refrigerada, vaga incompatível, área interditada, equipamentos em manutenção, documentação irregular, placa duplicada.
const L = require('./lib'); const { ok } = L; const P = require('./perm-lib.js');
const primario = async (page, nome) => { await page.locator('[aria-label="Próximo passo"]').getByRole('button', { name: nome, exact: true }).click(); await page.waitForTimeout(600); };
const confirmar = async (page, nome) => { await L.dlg(page).getByRole('button', { name: nome, exact: true }).click(); await page.waitForTimeout(1800); };
(async () => {
  const rec = await L.novo(); const sup = await L.novo(); const op = await L.novo();
  await L.entrar(rec.page, 'recepcao'); await L.entrar(sup.page, 'supervisor'); await L.entrar(op.page, 'operador');
  // 1. refrigerada → vaga comum é recusada pelo servidor; o diálogo permanece aberto com a mensagem
  const fria = await P.chegada({ caracteristicas: ['refrigerada'] });
  await L.abrir(rec.page, fria.placa); await primario(rec.page, 'Autorizar entrada');
  const d = L.dlg(rec.page); const dicaTxt = await d.innerText();
  const opcoes = await d.getByRole('combobox').locator('option').allInnerTexts();
  console.log('   opções:', opcoes.join(' | ')); console.log('   dica:', dicaTxt.match(/\d+ vagas? livres?[^\n]*/)?.[0]);
  const sel = await d.getByRole('combobox').inputValue();
  await d.getByRole('combobox').selectOption({ label: opcoes.find(o => /^V-01/.test(o)) });
  await d.getByRole('button', { name: 'Autorizar entrada', exact: true }).click(); await rec.page.waitForTimeout(1800);
  const t1 = await L.dlg(rec.page).innerText().catch(() => '(fechado)');
  ok('C: refrigerada em vaga comum → 409 do servidor, diálogo aberto com a mensagem', /inadequada|indispon/i.test(t1), t1.replace(/\s+/g, ' ').match(/(Vaga|vaga)[^.]*\./)?.[0]);
  ok('C: operação continua AGUARDANDO_ENTRADA', (await L.estadoApi('recepcao', fria.placa)).estado === 'AGUARDANDO_ENTRADA');
  const dicaOk = !/compat[ií]veis/.test(dicaTxt);
  ok('C: a dica não promete "compatíveis" que o front não verifica', dicaOk, dicaTxt.match(/\d+ vagas? livres?[^\n]*/)?.[0]);
  await rec.page.keyboard.press('Escape'); await rec.page.waitForTimeout(400);
  // 2. vaga na câmara fria funciona
  await L.abrir(rec.page, fria.placa); await primario(rec.page, 'Autorizar entrada');
  const d2 = L.dlg(rec.page); const op2 = await d2.getByRole('combobox').locator('option').allInnerTexts();
  await d2.getByRole('combobox').selectOption({ label: op2.find(o => /Câmara fria/.test(o)) });
  await d2.getByRole('button', { name: 'Autorizar entrada', exact: true }).click(); await rec.page.waitForTimeout(1800);
  ok('C: refrigerada em vaga da Câmara fria → NO_PATIO', (await L.estadoApi('recepcao', fria.placa)).estado === 'NO_PATIO');
  // 3. área interditada pela UI: a vaga some das opções (motivo) e a prévia/alocação respeita
  const rs = (await P.call('supervisor', 'GET', '/resources')).body; const camara = rs.vagas.find(v => v.area_refrigerada && v.estado === 'LIVRE');
  // interdição com recurso da área ocupado: o servidor recusa e o diálogo mostra a mensagem
  const camaraOcupada = (await P.call('supervisor', 'GET', '/resources')).body.vagas.find(v => v.area_refrigerada && v.estado === 'OCUPADO');
  await sup.page.goto(`${L.BASE}/patio?recurso=vaga:${(camaraOcupada ?? camara).id}`); await sup.page.waitForTimeout(1500);
  await sup.page.getByRole('button', { name: /Interditar área/ }).click(); await sup.page.waitForTimeout(500);
  await L.dlg(sup.page).getByRole('textbox').fill('Piso danificado (teste E2E)');
  await L.dlg(sup.page).getByRole('button', { name: 'Interditar área', exact: true }).click(); await sup.page.waitForTimeout(1800);
  ok('C: interditar área com vaga ocupada → recusado, diálogo aberto com a mensagem do servidor', /Libere os recursos ocupados/.test(await L.dlg(sup.page).innerText()), (await L.dlg(sup.page).innerText()).replace(/\s+/g, ' ').match(/Libere[^.]*\./)?.[0]);
  await sup.page.keyboard.press('Escape'); await P.limparOp(fria.id);
  await sup.page.goto(`${L.BASE}/patio?recurso=vaga:${camara.id}`); await sup.page.waitForTimeout(1500);
  await sup.page.getByRole('button', { name: /Interditar área/ }).click(); await sup.page.waitForTimeout(500);
  await L.dlg(sup.page).getByRole('button', { name: 'Interditar área', exact: true }).click(); await sup.page.waitForTimeout(1200);
  ok('C: interdição sem motivo é barrada no formulário (validação)', /Informe o motivo/.test(await L.dlg(sup.page).innerText()));
  await L.dlg(sup.page).getByRole('textbox').fill('Piso danificado (teste E2E)');
  await L.dlg(sup.page).getByRole('button', { name: 'Interditar área', exact: true }).click(); await sup.page.waitForTimeout(2000);
  let rr = (await P.call('supervisor', 'GET', '/resources')).body; const ar = rr.areas.find(a => a.nome === 'Câmara fria');
  ok('C: área interditada pela interface (servidor confirma, com motivo)', ar.interditada && /Piso danificado/.test(ar.motivo_interdicao ?? ''), ar.motivo_interdicao);
  const fria2 = await P.chegada({ caracteristicas: ['refrigerada'] });
  await L.abrir(rec.page, fria2.placa); await primario(rec.page, 'Autorizar entrada');
  const op3 = await L.dlg(rec.page).getByRole('combobox').locator('option').allInnerTexts();
  ok('C: vaga de área interditada aparece indisponível com o motivo', op3.some(o => /Área interditada/.test(o)), op3.filter(o => /interdit/i.test(o)).join(' | '));
  await rec.page.keyboard.press('Escape');
  const viaApi = await P.call('recepcao', 'POST', `/operations/${fria2.id}/yard-entry`, { vaga_id: camara.id });
  ok('C: servidor também recusa entrada em área interditada', viaApi.status === 409, `${viaApi.status} ${viaApi.body?.detail}`);
  await sup.page.goto(`${L.BASE}/patio?recurso=vaga:${camara.id}`); await sup.page.waitForTimeout(1500);
  await sup.page.getByRole('button', { name: /Liberar área/ }).click(); await sup.page.waitForTimeout(400);
  await L.dlg(sup.page).getByRole('button', { name: 'Liberar área', exact: true }).click(); await sup.page.waitForTimeout(1800);
  rr = (await P.call('supervisor', 'GET', '/resources')).body;
  ok('C: área liberada de volta pela interface', !rr.areas.find(a => a.nome === 'Câmara fria').interditada);
  // 4. equipamentos em manutenção → iniciar fica AGUARDANDO_RECURSO e mostra o que falta; depois retoma
  const eq = rr.equipamentos.filter(e => e.estado === 'DISPONIVEL');
  for (const e of eq) await P.call('supervisor', 'PUT', `/resources/equipment/${e.id}/maintenance`, { em_manutencao: true });
  const comum = await P.noPatio();
  await L.abrir(op.page, comum.placa); const prev = await L.painelTexto(op.page);
  ok('C: prévia sem equipamentos mostra o que falta (sem inventar recurso)', /Faltando|Sem recursos/i.test(prev), prev.match(/(Faltando|Sem recursos)[^\n]*/)?.[0]);
  await primario(op.page, 'Iniciar operação'); await L.dlg(op.page).getByRole('button', { name: 'Aguardar recursos', exact: true }).click(); await op.page.waitForTimeout(2200);
  let e = await L.estadoApi('operador', comum.placa);
  ok('C: sem equipamento a operação fica AGUARDANDO_RECURSO (não "em operação")', e.estado === 'AGUARDANDO_RECURSO', e.estado);
  await L.abrir(op.page, comum.placa); const tx = await L.painelTexto(op.page);
  ok('C: painel informa a espera por recurso', /recurso|aguardando/i.test(tx));
  for (const x of eq) await P.call('supervisor', 'PUT', `/resources/equipment/${x.id}/maintenance`, { em_manutencao: false });
  await L.abrir(op.page, comum.placa); await primario(op.page, 'Iniciar operação'); await L.dlg(op.page).getByRole('button', { name: 'Iniciar operação', exact: true }).click(); await op.page.waitForTimeout(2200);
  e = await L.estadoApi('operador', comum.placa);
  ok('C: com o equipamento de volta, iniciar → EM_OPERACAO', e.estado === 'EM_OPERACAO', e.estado);
  // 5. documentação irregular: não avança e cancela
  const di = await P.chegada({ documentacao_regular: false });
  await L.abrir(rec.page, di.placa); await primario(rec.page, 'Validar documentação');
  const dd = L.dlg(rec.page); await dd.getByLabel(/irregular/i).check().catch(async () => { await dd.getByText(/Irregular/).first().click(); });
  await dd.getByRole('button', { name: /Registrar|Confirmar|Validar/ }).last().click(); await rec.page.waitForTimeout(1800);
  e = await L.estadoApi('recepcao', di.placa);
  console.log('   após irregular:', e?.estado);
  ok('C: documentação irregular não libera a entrada', e && e.estado !== 'AGUARDANDO_ENTRADA' && e.estado !== 'NO_PATIO', e?.estado);
  // 6. placa duplicada em operação ativa: erro no formulário, dados preservados
  await rec.page.goto(`${L.BASE}/fila`); await rec.page.getByRole('link', { name: 'Registrar chegada' }).first().click(); await rec.page.waitForTimeout(1200);
  await rec.page.getByRole('textbox', { name: 'Placa', exact: true }).fill(comum.placa); await rec.page.keyboard.press('Tab'); await rec.page.waitForTimeout(500);
  ok('C: placa já em operação → a tela avisa e completa só campos vazios', /operação em andamento/.test(await rec.page.locator('body').innerText()));
  await rec.page.getByLabel('Motorista', { exact: true }).fill('Motorista Dup'); await rec.page.getByLabel('Documento do motorista').fill('DUP123');
  await rec.page.getByLabel('Transportadora').fill('Transp Dup'); await rec.page.getByLabel('Descarga', { exact: true }).check();
  await rec.page.getByLabel('Descrição da carga').fill('desc dup'); await rec.page.getByLabel('Comum', { exact: true }).check(); await rec.page.getByLabel('A conferir na recepção').check();
  await rec.page.getByRole('button', { name: 'Registrar chegada' }).click(); await rec.page.waitForTimeout(1800);
  const f = await rec.page.locator('body').innerText();
  ok('C: placa com operação ativa → mensagem do servidor e formulário preservado', /ativ|já|andamento/i.test(f) && (await rec.page.getByLabel('Motorista', { exact: true }).inputValue()) === 'Motorista Dup' && (await rec.page.getByLabel('Descrição da carga').inputValue()) === 'desc dup', f.replace(/\s+/g, ' ').match(/[^.]*(operação ativa|em andamento|já )[^.]*\./i)?.[0]);
  for (const x of [fria, fria2, comum, di]) await P.limparOp(x.id);
  ok('console sem erros inesperados', [rec, sup, op].every(x => x.erros.filter(m => !/409|Failed to load resource/.test(m)).length === 0), [rec, sup, op].flatMap(x => x.erros).slice(0, 3).join(' | '));
  await rec.browser.close(); await sup.browser.close(); await op.browser.close();
  const fl = L.resultados.filter(x => !x.ok); console.log(`\n${L.resultados.length - fl.length}/${L.resultados.length} ok`);
})().catch(e => { console.error('ERRO', e.message.split('\n').slice(0, 6).join('\n')); process.exit(1); });
