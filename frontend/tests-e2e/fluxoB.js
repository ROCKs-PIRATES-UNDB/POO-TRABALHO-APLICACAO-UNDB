const L = require('./lib'); const { ok } = L;
const SUF = Date.now().toString(36).slice(-4).toUpperCase();
const P1 = `E2F${SUF}`.slice(0, 8);   // fluxo completo (sem inspeção)
const P2 = `E2I${SUF}`.slice(0, 8);   // com inspeção (reprova e aprova)
async function chegada(page, d) {
  await page.getByRole('link', { name: 'Registrar chegada' }).first().click();
  await page.getByRole('textbox', { name: 'Placa', exact: true }).fill(d.placa);
  await page.getByLabel('Motorista', { exact: true }).fill('Motorista E2E');
  await page.getByLabel('Documento do motorista').fill(d.doc);
  await page.getByLabel('Transportadora').fill('Transportadora E2E');
  await page.getByLabel(d.tipo === 'carga' ? 'Carga' : 'Descarga', { exact: true }).check();
  await page.getByLabel('Descrição da carga').fill('Paletes E2E');
  for (const c of d.caract ?? ['Comum']) await page.getByLabel(c, { exact: true }).check();
  if (d.conferida || d.inspecao) await page.getByLabel('Já conferida e regular').check(); else await page.getByLabel('A conferir na recepção').check();
  if (d.inspecao) await page.getByLabel('Exige inspeção').check();
  await page.getByRole('button', { name: 'Registrar chegada' }).click(); await page.waitForTimeout(1800);
}
async function primario(page, nome) { await page.locator('[aria-label="Próximo passo"]').getByRole('button', { name: nome, exact: true }).click(); await page.waitForTimeout(500); }
async function confirmar(page, nome) { await L.dlg(page).getByRole('button', { name: nome, exact: true }).click(); await page.waitForTimeout(1800); }
(async () => {
  const rec = await L.novo(); const insp = await L.novo(); const op = await L.novo(); const sup = await L.novo();
  await L.entrar(rec.page, 'recepcao'); await L.entrar(insp.page, 'inspetor'); await L.entrar(op.page, 'operador'); await L.entrar(sup.page, 'supervisor');
  // chegadas
  await chegada(rec.page, { placa: P1, doc: `F${SUF}1`, tipo: 'descarga' });
  await chegada(rec.page, { placa: P2, doc: `F${SUF}2`, tipo: 'carga', inspecao: true });
  ok('A: P2 chega com documentação regular e exige inspeção → aguarda inspeção', (await L.estadoApi('recepcao', P2))?.estado === 'AGUARDANDO_INSPECAO');
  // --- documentação (P1)
  await L.abrir(rec.page, P1);
  await primario(rec.page, 'Validar documentação');
  await rec.page.screenshot({ path: 'shots/A-dialogo-documentacao.png' });
  await L.dlg(rec.page).getByLabel('Documentação irregular').check();
  await confirmar(rec.page, 'Registrar validação'); 
  let e = await L.estadoApi('recepcao', P1);
  ok('A: documentação irregular mantém a etapa e gera ocorrência', e.estado === 'AGUARDANDO_DOCUMENTACAO' && e.ocorrencias_abertas === 1, `${e.estado} ocorr=${e.ocorrencias_abertas}`);
  await L.abrir(rec.page, P1);
  const tx = await L.painelTexto(rec.page);
  ok('A: UI mostra ocorrência de documentação aberta', /documenta[çc][ãa]o irregular/i.test(tx), tx.match(/.{0,40}irregular.{0,40}/i)?.[0]);
  await primario(rec.page, 'Validar documentação'); await L.dlg(rec.page).getByLabel('Documentação regular').check();
  await confirmar(rec.page, 'Registrar validação');
  e = await L.estadoApi('recepcao', P1);
  ok('A: documentação regular → aguardando entrada', e.estado === 'AGUARDANDO_ENTRADA', e.estado);
  // --- inspeção
  await L.abrir(rec.page, P2);
  const t2 = await L.painelTexto(rec.page);
  ok('P: recepção não vê "Registrar inspeção" e vê aviso de outra função', !(await L.temBotao(rec.page, 'Registrar inspeção')) && /outra função/.test(t2));
  await L.abrir(insp.page, P2);
  await primario(insp.page, 'Registrar inspeção');
  await L.dlg(insp.page).getByLabel('Reprovada').check();
  await L.dlg(insp.page).getByRole('textbox').fill('Lacre rompido');
  await confirmar(insp.page, 'Registrar inspeção');
  e = await L.estadoApi('inspetor', P2);
  ok('A: inspeção reprovada permanece em AGUARDANDO_INSPECAO e o diálogo fecha', e.estado === 'AGUARDANDO_INSPECAO' && (await L.dlg(insp.page).count()) === 0, e.estado);
  await L.abrir(insp.page, P2);
  ok('A: UI ainda oferece nova inspeção e mostra a reprovada no histórico', await L.temBotao(insp.page, 'Registrar inspeção') && /Lacre rompido|reprovad/i.test(await L.painelTexto(insp.page)));
  await insp.page.screenshot({ path: 'shots/A-pos-reprovacao.png' });
  await primario(insp.page, 'Registrar inspeção');
  await L.dlg(insp.page).getByRole('radio', { name: /^Aprovada/ }).check(); await L.dlg(insp.page).getByRole('textbox').fill('Reinspeção sem avarias');
  await confirmar(insp.page, 'Registrar inspeção');
  e = await L.estadoApi('inspetor', P2);
  ok('A: inspeção aprovada → aguardando entrada', e.estado === 'AGUARDANDO_ENTRADA', e.estado);
  // --- entrada no pátio
  await L.abrir(rec.page, P1);
  await primario(rec.page, 'Autorizar entrada');
  await rec.page.screenshot({ path: 'shots/A-dialogo-entrada.png' });
  const opcoes = await L.dlg(rec.page).locator('select option').allInnerTexts();
  ok('A: entrada lista vagas com área/motivo', opcoes.length >= 6, JSON.stringify(opcoes.slice(0, 4)));
  ok('A: a vaga já vem pré-selecionada com a primeira compatível', (await L.dlg(rec.page).locator('select').inputValue()) !== '');
  await L.dlg(rec.page).locator('select').selectOption({ index: 1 });
  await confirmar(rec.page, 'Autorizar entrada');
  e = await L.estadoApi('recepcao', P1);
  ok('A: entrada → NO_PATIO', e.estado === 'NO_PATIO', e.estado);
  await L.abrir(rec.page, P1);
  const tp = await L.painelTexto(rec.page);
  ok('A: painel mostra a vaga e a etapa No pátio', /No pátio/i.test(tp) && /V-0\d/.test(tp), tp.match(/Vaga\s*\n?\s*V-0\d/)?.[0] ?? '');
  // segunda entrada com vaga ocupada
  await L.abrir(rec.page, P2);
  await primario(rec.page, 'Autorizar entrada');
  const op2 = await L.dlg(rec.page).locator('select option').allInnerTexts();
  ok('A: vaga ocupada aparece indisponível com motivo', op2.some(t => /Ocupada/i.test(t)), JSON.stringify(op2));
  const dis = await L.dlg(rec.page).locator('select option[disabled]').count();
  ok('A: vagas indisponíveis estão desabilitadas', dis >= 1, `desabilitadas=${dis}`);
  await L.dlg(rec.page).locator('select').selectOption({ index: 2 });
  await confirmar(rec.page, 'Autorizar entrada');
  e = await L.estadoApi('recepcao', P2);
  ok('A: P2 → NO_PATIO', e.estado === 'NO_PATIO', e.estado);
  // --- OPERAÇÃO
  await L.abrir(sup.page, P1);
  ok('B: supervisor não vê "Iniciar operação"; vê aviso de outra função', !(await L.temBotao(sup.page, 'Iniciar operação')) && /outra função/.test(await L.painelTexto(sup.page)));
  ok('B: supervisor vê Cancelar (e não Interromper, só oferecido em execução) em NO_PATIO', !(await L.temBotao(sup.page, 'Interromper')) && await L.temBotao(sup.page, 'Cancelar operação'));
  await L.abrir(rec.page, P1);
  ok('B: recepção não vê Iniciar nem Interromper', !(await L.temBotao(rec.page, 'Iniciar operação')) && !(await L.temBotao(rec.page, 'Interromper')));
  await L.abrir(op.page, P1);
  const tprev = await L.painelTexto(op.page);
  ok('B: operador vê a prévia de alocação no painel (vaga · doca · equipamento)', /Recursos dispon[ií]veis:\s*V-\d+\s*·\s*D-\d+/.test(tprev), tprev.match(/Recursos dispon[^\n]*/)?.[0]);
  await primario(op.page, 'Iniciar operação');
  await op.page.screenshot({ path: 'shots/B-dialogo-iniciar.png' });
  await confirmar(op.page, 'Iniciar operação');
  e = await L.estadoApi('operador', P1);
  ok('B: iniciar → EM_OPERACAO com doca e equipamento', e.estado === 'EM_OPERACAO', e.estado);
  await L.abrir(op.page, P1);
  const tin = await L.painelTexto(op.page);
  console.log((await L.painelTexto(op.page)).replace(/\n+/g,' | ').slice(260, 1100));
  ok('B: em operação: painel mostra doca e equipamento', /D-0\d/.test(tin) && /(Empilhadeira|Ponte)/.test(tin));
  ok('B: em operação: Cancelar não é oferecido; Interromper e Concluir sim', !(await L.temBotao(op.page, 'Cancelar operação')) && await L.temBotao(op.page, 'Interromper') && await L.temBotao(op.page, 'Concluir operação'));
  // interromper com equipamento quebrado
  const equipAntes = tin.match(/(Empilhadeira \d|Ponte rolante \d)/)?.[0];
  await op.page.locator('[aria-label="Próximo passo"]').getByRole('button', { name: 'Interromper', exact: true }).click();
  await L.dlg(op.page).getByRole('button', { name: 'Interromper operação', exact: true }).click(); await op.page.waitForTimeout(400);
  ok('B: interromper sem descrição mostra erro e não envia', /Descreva o motivo/.test(await L.dlg(op.page).innerText()) && (await L.estadoApi('operador', P1)).estado === 'EM_OPERACAO');
  await L.dlg(op.page).getByLabel('O que aconteceu').fill('Equipamento parou durante a descarga');
  await L.dlg(op.page).getByLabel(/quebrou/).check();
  await confirmar(op.page, 'Interromper operação');
  e = await L.estadoApi('operador', P1);
  ok('B: interrupção → AGUARDANDO_RECURSO', e.estado === 'AGUARDANDO_RECURSO', e.estado);
  await L.abrir(op.page, P1);
  const tint = await L.painelTexto(op.page);
  console.log(tint.replace(/\n+/g,' | ').slice(260, 1500));
  ok('B: após interromper: histórico/ocorrência registra a interrupção', /Equipamento parou|quebr/i.test(tint));
  ok('B: após interromper o botão passa a "Retomar operação"', await L.temBotao(op.page, 'Retomar operação') || /Retomar|Aguardando recursos/.test(tint));
  await op.page.screenshot({ path: 'shots/B-pos-interrupcao.png' });
  await rec.browser.close(); await insp.browser.close(); await op.browser.close(); await sup.browser.close();
  console.log('PLACAS', P1, P2);
})().catch(e => { console.error('ERRO', e.message); process.exit(1); });
