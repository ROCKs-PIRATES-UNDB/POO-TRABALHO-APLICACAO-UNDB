const L = require('./lib'); const { ok } = L;
const SUF = Date.now().toString(36).slice(-4).toUpperCase();
const placaA = `E2A${SUF}`.slice(0, 8), placaB = `E2B${SUF}`.slice(0, 8);
async function chegada(page, d) {
  await page.getByRole('link', { name: 'Registrar chegada' }).first().click();
  const f = page.locator('aside, [role=complementary], form').filter({ hasText: 'Registrar chegada' }).last();
  await page.getByRole('textbox', { name: 'Placa', exact: true }).fill(d.placa);
  await page.getByLabel('Motorista', { exact: true }).fill(d.motorista ?? 'Motorista E2E');
  await page.getByLabel('Documento do motorista').fill(d.doc);
  await page.getByLabel('Transportadora').fill(d.transp ?? 'Transportadora E2E');
  await page.getByLabel(d.tipo === 'carga' ? 'Carga' : 'Descarga', { exact: true }).check();
  await page.getByLabel('Descrição da carga').fill(d.desc ?? 'Paletes E2E');
  for (const c of d.caract ?? ['Comum']) await page.getByLabel(c, { exact: true }).check();
  if (d.conferida || d.inspecao) await page.getByLabel('Já conferida e regular').check(); else await page.getByLabel('A conferir na recepção').check();
  if (d.inspecao) await page.getByLabel('Exige inspeção').check();
}
async function enviar(page) { await page.getByRole('button', { name: 'Registrar chegada' }).click(); await page.waitForTimeout(1500); }
(async () => {
  const { browser, page, erros } = await L.novo();
  await L.entrar(page, 'recepcao');
  // validação com formulário vazio
  await page.getByRole('link', { name: 'Registrar chegada' }).first().click();
  await page.getByRole('button', { name: 'Registrar chegada' }).click(); await page.waitForTimeout(500);
  const txt = await page.locator('body').innerText();
  ok('chegada: submit vazio mostra erros de campo', /obrigat|Informe/i.test(txt), txt.match(/.{0,30}(obrigat|Informe).{0,60}/i)?.[0]);
  await page.screenshot({ path: 'shots/A-chegada-vazia.png' });
  // placa inválida
  await page.getByRole('textbox', { name: 'Placa', exact: true }).fill('AB'); await page.getByRole('button', { name: 'Registrar chegada' }).click(); await page.waitForTimeout(400);
  ok('chegada: placa curta é rejeitada no cliente', /placa/i.test((await page.locator('body').innerText()).match(/.{0,50}(5 a 8|inválid|letras).{0,60}/i)?.[0] ?? ''), (await page.locator('body').innerText()).match(/.{0,50}(5 a 8|inválid|letras).{0,60}/i)?.[0]);
  await page.goto(L.BASE + '/dashboard');
  // chegada completa (documentação a conferir + exige inspeção)
  await chegada(page, { placa: placaA, doc: `D${SUF}1`, tipo: 'descarga' });
  await page.getByRole('button', { name: 'Registrar chegada' }).dblclick(); await page.waitForTimeout(2500);
  await page.screenshot({ path: 'shots/A-chegada-registrada.png' });
  const body = await page.locator('body').innerText();
  ok('chegada: confirmação exibida', /Chegada registrada/i.test(body), body.match(/.{0,40}Chegada registrada.{0,60}/i)?.[0]);
  // duplo envio: só uma operação para a placa
  const t = await L.apiLogin('recepcao'); const ops = await L.api(t.access_token, 'GET', '/operations');
  const dessa = (ops.body ?? []).filter(o => o.placa === placaA);
  ok('chegada: duplo clique gera uma única operação', dessa.length === 1, `ops=${dessa.length}`);
  ok('chegada: placa canônica, estado inicial AGUARDANDO_DOCUMENTACAO', dessa[0]?.estado === 'AGUARDANDO_DOCUMENTACAO', dessa[0]?.estado);
  // mesma placa de novo -> operação ativa
  await page.goto(L.BASE + '/dashboard');
  await chegada(page, { placa: placaA.toLowerCase().replace(/^(...)/, '$1-'), doc: `D${SUF}2`, tipo: 'descarga' });
  await enviar(page);
  const b2 = await page.locator('body').innerText();
  ok('chegada: caminhão com operação ativa é recusado com mensagem', /ativa|já (existe|possui|está)/i.test(b2), b2.match(/.{0,60}(ativa|já (existe|possui|está)).{0,80}/i)?.[0]);
  await page.screenshot({ path: 'shots/A-chegada-ativa.png' });
  await page.goto(L.BASE + '/patio?caminhao=' + placaA); await page.waitForTimeout(2000);
  await page.screenshot({ path: 'shots/A-caminhao-aberto.png' });
  console.log((await page.locator('body').innerText()).replace(/\n+/g, ' | ').slice(0, 1200));
  ok('console (fluxo A parte 1)', erros.filter(e => !/status of 4\d\d/.test(e)).length === 0, JSON.stringify(erros.slice(0, 3)));
  await browser.close();
})().catch(e => { console.error('ERRO', e.message); process.exit(1); });
