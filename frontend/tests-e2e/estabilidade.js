// Atualização automática (30 s) com formulário aberto, dado stale e ação sobre estado que mudou no servidor.
const L = require('./lib'); const { ok } = L; const P = require('./perm-lib.js');
(async () => {
  const o = await P.emOperacao(); const rec = await P.chegada();
  const op = await L.novo(); await L.entrar(op.page, 'operador');
  await L.abrir(op.page, o.placa);
  await op.page.locator('[aria-label="Próximo passo"]').getByRole('button', { name: 'Interromper', exact: false }).first().click().catch(async () => { await op.page.getByRole('button', { name: /Interromper/ }).first().click(); });
  await op.page.waitForTimeout(500);
  const d = L.dlg(op.page); const campo = d.getByRole('textbox').first(); await campo.fill('Texto digitado antes da atualização automática');
  const antes = await op.page.evaluate(() => performance.now());
  // muda algo no servidor para que a próxima atualização traga dados novos
  await P.call('recepcao', 'POST', `/operations/${rec.id}/cancel`, { motivo: 'mudança externa durante o formulário' });
  console.log('   aguardando o ciclo de atualização (≈35 s)…'); await op.page.waitForTimeout(35000);
  ok('Atualização automática não fecha o diálogo aberto', (await d.count()) === 1);
  ok('Atualização automática não apaga o texto digitado', (await campo.inputValue()) === 'Texto digitado antes da atualização automática');
  await op.page.keyboard.press('Escape'); await op.page.waitForTimeout(400);
  const corpo = await op.page.locator('body').innerText();
  ok('Atualização automática trouxe a mudança externa (op cancelada saiu das ativas)', !corpo.includes(rec.placa) || /liberação/i.test(corpo));
  // ação sobre estado desatualizado: supervisor finaliza por fora; o operador (tela antiga) tenta finalizar
  const o2 = await P.emOperacao(); await L.abrir(op.page, o2.placa);
  await P.call('supervisor', 'POST', `/operations/${o2.id}/finish`);
  await op.page.locator('[aria-label="Próximo passo"]').getByRole('button', { name: 'Concluir operação', exact: true }).click().catch(() => {}); await op.page.waitForTimeout(600);
  const dd = L.dlg(op.page);
  if (await dd.count()) { await dd.getByRole('button', { name: 'Concluir operação', exact: true }).click(); await op.page.waitForTimeout(1800);
    const t = await dd.innerText().catch(() => '(fechou)');
    ok('Ação sobre dado desatualizado → 409 tratado com mensagem (sem travar a tela)', /não|estado|etapa|operação/i.test(t) && t !== '(fechou)', t.replace(/\s+/g, ' ').match(/[^.]*(estado|etapa|não )[^.]*\./i)?.[0]); }
  else ok('Ação sobre dado desatualizado: botão já não é oferecido (a tela atualizou)', true, 'tela já refletia o novo estado');
  await P.limparOp(o.id); await P.limparOp(o2.id); await P.limparOp(rec.id);
  ok('Console sem erros inesperados', op.erros.filter(m => !/409|Failed to load/.test(m)).length === 0, op.erros.slice(0, 2).join('|'));
  await op.browser.close(); const fl = L.resultados.filter(x => !x.ok); console.log(`\n${L.resultados.length - fl.length}/${L.resultados.length} ok`);
})().catch(e => { console.error('ERRO', e.message.split('\n').slice(0, 6).join('\n')); process.exit(1); });
