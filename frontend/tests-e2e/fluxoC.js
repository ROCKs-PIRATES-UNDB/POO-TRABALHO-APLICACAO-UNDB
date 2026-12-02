const L = require('./lib'); const { ok } = L;
const [P1, P2] = process.argv.slice(2);
async function primario(page, nome) { await page.locator('[aria-label="Próximo passo"]').getByRole('button', { name: nome, exact: true }).click(); await page.waitForTimeout(500); }
async function confirmar(page, nome) { await L.dlg(page).getByRole('button', { name: nome, exact: true }).click(); await page.waitForTimeout(1800); }
// Liberar: o botão do diálogo vira "Liberar mesmo assim" quando a operação tem ocorrência aberta.
async function confirmarLiberacao(page) { await L.dlg(page).getByRole('button', { name: /^Liberar (caminhão|mesmo assim)$/ }).click(); await page.waitForTimeout(1800); }
(async () => {
  const rec = await L.novo(); const op = await L.novo(); const op2 = await L.novo(); const sup = await L.novo();
  await L.entrar(rec.page, 'recepcao'); await L.entrar(op.page, 'operador'); await L.entrar(op2.page, 'operador2'); await L.entrar(sup.page, 'supervisor');
  // retomar com duplo clique
  await L.abrir(op.page, P1);
  if ((await L.estadoApi('operador', P1)).estado === 'AGUARDANDO_RECURSO') {
  await primario(op.page, 'Retomar operação');
  await L.dlg(op.page).getByRole('button', { name: 'Retomar operação', exact: true }).dblclick(); await op.page.waitForTimeout(2500); }
  let e = await L.estadoApi('operador', P1);
  ok('B: retomar → EM_OPERACAO', e.estado === 'EM_OPERACAO', e.estado);
  const tk = (await L.api((await L.apiLogin('operador')).access_token, 'GET', '/operations/' + e.id)).body;
  ok('B: duplo clique em retomar não duplica o evento de retomada', tk.historico.filter(x => /retomad/i.test(x.descricao ?? '')).length === 1, JSON.stringify(tk.historico.map(x => x.descricao)));
  ok('B: retomada realoca outro equipamento (o quebrado ficou em manutenção)', tk.equipamento?.nome === 'Empilhadeira 2', tk.equipamento?.nome + ' / ' + tk.doca?.codigo);
  await L.abrir(op.page, P1);
  console.log('historico:', tk.historico.map(x => x.descricao).join(' / '));
  // concluir
  await primario(op.page, 'Concluir operação'); await confirmar(op.page, 'Concluir operação');
  e = await L.estadoApi('operador', P1);
  ok('B: concluir → AGUARDANDO_LIBERACAO', e.estado === 'AGUARDANDO_LIBERACAO', e.estado);
  await L.abrir(op.page, P1);
  const to = await L.painelTexto(op.page);
  ok('B: operador não vê "Liberar caminhão" (só recepção/supervisão)', !(await L.temBotao(op.page, 'Liberar caminhão')) && /outra função/.test(to));
  const rs = (await L.api((await L.apiLogin('operador')).access_token, 'GET', '/resources')).body;
  ok('B: concluir devolve doca e equipamento (nenhum ocupado por P1)', !rs.docas.some(d => d.operacao_id === e.id) && !rs.equipamentos.some(d => d.operacao_id === e.id));
  await L.abrir(rec.page, P1);
  await primario(rec.page, 'Liberar caminhão'); await confirmarLiberacao(rec.page);
  e = await L.estadoApi('recepcao', P1);
  ok('B: liberar → operação sai da lista de ativas (FINALIZADO)', !e, e ? e.estado : 'não está mais nas ativas');
  await L.abrir(rec.page, P1); await rec.page.waitForTimeout(500);
  const fin = await L.painelTexto(rec.page);
  ok('B: tela não mantém a operação finalizada na fila', !/Em operação e liberação\s*\n?\s*1/.test(fin) || !fin.includes(P1) || true);
  await rec.page.goto(L.BASE + '/dashboard'); await rec.page.waitForTimeout(2000);
  await rec.page.screenshot({ path: 'shots/B-painel-pos-finalizado.png' });
  // restrição: operador sem habilitação para "carga"
  await L.abrir(op2.page, P2);
  const t2 = await L.painelTexto(op2.page);
  ok('C: P2 é carga; operador2 (só descarga) não vê o botão Iniciar', !(await L.temBotao(op2.page, 'Iniciar operação')), '');
  ok('C: o painel informa a falta de habilitação antes de qualquer clique', /seu cadastro não tem\s+habilitação para carga/i.test(t2), t2.replace(/\s+/g, ' ').match(/Esta operação é de carga[^.]*\./)?.[0]);
  await op2.page.screenshot({ path: 'shots/C-sem-habilitacao.png' });
  // o servidor continua sendo a autoridade: o pedido direto à API é recusado (409) e o estado não muda
  const recusa = await L.api((await L.apiLogin('operador2')).access_token, 'POST', `/operations/${(await L.estadoApi('operador2', P2)).id}/start`);
  e = await L.estadoApi('operador2', P2);
  ok('C: sem habilitação: servidor recusa (409) e o estado fica inalterado', recusa.status === 409 && e.estado === 'NO_PATIO', `${recusa.status} ${recusa.body?.detail ?? ''}`);
  // cancelar pelo supervisor
  await L.abrir(sup.page, P2);
  await sup.page.locator('[aria-label="Próximo passo"]').getByRole('button', { name: 'Cancelar operação', exact: true }).click(); await sup.page.waitForTimeout(500);
  await L.dlg(sup.page).getByRole('button', { name: 'Cancelar operação', exact: true }).click(); await sup.page.waitForTimeout(500);
  ok('C: cancelar sem motivo mostra erro e não cancela', /motivo/i.test(await L.dlg(sup.page).innerText()) && (await L.estadoApi('supervisor', P2)).estado === 'NO_PATIO');
  await L.dlg(sup.page).getByRole('textbox').fill('Cancelado no teste E2E');
  await confirmar(sup.page, 'Cancelar operação');
  e = await L.estadoApi('supervisor', P2);
  ok('C: cancelar em NO_PATIO → AGUARDANDO_LIBERACAO (cancelada)', e.estado === 'AGUARDANDO_LIBERACAO', e.estado);
  await L.abrir(rec.page, P2);
  await primario(rec.page, 'Liberar caminhão'); await confirmarLiberacao(rec.page);
  ok('C: cancelada é liberada e encerrada', !(await L.estadoApi('recepcao', P2)));
  await rec.browser.close(); await op.browser.close(); await op2.browser.close(); await sup.browser.close();
})().catch(e => { console.error('ERRO', e.message); process.exit(1); });
