// Interface por papel: navegação, rota protegida por permissão, botões do painel da operação, recursos e funcionários.
const P = require('./perm-lib.js');
const { ok } = P;
const PAPEIS = { recepcao: 'RECEPCAO', inspetor: 'INSPETOR', operador: 'OPERADOR', supervisor: 'SUPERVISOR', admin: 'ADMINISTRADOR' };
// o que cada papel DEVE ver (derivado da matriz do contrato, seção 3)
const ESPERADO = {
  recepcao:   { func: false, iniciar: false, previa: false, entrada: true,  doc: true,  insp: false, cancelar: true,  manut: false, interd: false, resolver: false, ocorr: true },
  inspetor:   { func: false, iniciar: false, previa: false, entrada: false, doc: false, insp: true,  cancelar: false, manut: false, interd: false, resolver: false, ocorr: true },
  operador:   { func: false, iniciar: true,  previa: true,  entrada: false, doc: false, insp: false, cancelar: false, manut: false, interd: false, resolver: false, ocorr: true },
  supervisor: { func: false, iniciar: false, previa: false, entrada: true,  doc: true,  insp: true,  cancelar: true,  manut: true,  interd: true,  resolver: true,  ocorr: true },
  admin:      { func: true,  iniciar: false, previa: false, entrada: true,  doc: true,  insp: true,  cancelar: true,  manut: true,  interd: true,  resolver: true,  ocorr: true },
};
(async () => {
  const doc = await P.chegada({ documentacao_regular: false });            // AGUARDANDO_DOCUMENTACAO
  const insp = await P.chegada({ exige_inspecao: true });                  // AGUARDANDO_INSPECAO
  const ent = await P.chegada();                                           // AGUARDANDO_ENTRADA
  const pat = await P.noPatio();                                           // NO_PATIO
  console.log('estados:', doc.estado, insp.estado, ent.estado, pat.estado);
  const rs = (await P.call('supervisor', 'GET', '/resources')).body; const vaga = rs.vagas.find(v => v.estado === 'LIVRE');
  for (const login of Object.keys(PAPEIS)) {
    const E = ESPERADO[login]; const { browser, page, erros } = await P.novo(); const nome = PAPEIS[login].padEnd(13);
    await P.entrar(page, login);
    const nav = await page.locator('nav a').allInnerTexts();
    ok(`${nome} menu ${E.func ? 'mostra' : 'não mostra'} "Funcionários"`, nav.some(x => /Funcion/.test(x)) === E.func, nav.join(' | ').replace(/\n/g, ' '));
    await page.goto(P.BASE + '/funcionarios'); await page.waitForTimeout(1800);
    const corpo = await page.locator('body').innerText();
    const vendoLista = /Novo funcion|Adicionar funcion|E2E Administrador|Redefinir senha/i.test(corpo);
    ok(`${nome} /funcionarios ${E.func ? 'abre a lista' : 'bloqueada'}`, vendoLista === E.func, E.func ? '' : corpo.replace(/\s+/g, ' ').match(/(sem permiss|não tem|acesso|restrit|permiss)[^.]*\./i)?.[0] ?? corpo.replace(/\s+/g, ' ').slice(0, 90));
    // painel por estado
    const botoes = async (placa) => { await P.abrir(page, placa); return (await page.getByRole('button').allInnerTexts()).map(s => s.trim()); };
    let b = await botoes(doc.placa);
    ok(`${nome} documentação (AGUARDANDO_DOCUMENTACAO) ${E.doc ? 'oferece' : 'não oferece'} ação`, b.some(x => /documenta/i.test(x)) === E.doc || (await page.locator('[aria-label="Próximo passo"]').innerText()).match(/documenta/i) && E.doc, b.filter(x => /documenta|Validar/i.test(x)).join(','));
    b = await botoes(insp.placa);
    ok(`${nome} inspeção ${E.insp ? 'oferece' : 'não oferece'} ação`, b.some(x => /inspe/i.test(x) && !/Cancelar/.test(x)) === E.insp, b.filter(x => /inspe/i.test(x)).join(','));
    b = await botoes(ent.placa);
    ok(`${nome} entrada no pátio ${E.entrada ? 'oferece' : 'não oferece'} ação`, b.some(x => /entrada|pátio/i.test(x) && !/Registrar/.test(x)) === E.entrada, b.filter(x => /entrada|pátio/i.test(x)).join(','));
    ok(`${nome} cancelar ${E.cancelar ? 'disponível' : 'indisponível'} (AGUARDANDO_ENTRADA)`, b.includes('Cancelar operação') === E.cancelar, b.filter(x => /Cancelar/.test(x)).join(','));
    b = await botoes(pat.placa); const txt = await P.painelTexto(page);
    ok(`${nome} "Iniciar operação" ${E.iniciar ? 'visível' : 'oculto'} (NO_PATIO)`, b.includes('Iniciar operação') === E.iniciar, b.filter(x => /Iniciar/.test(x)).join(','));
    ok(`${nome} prévia de alocação ${E.previa ? 'exibida' : 'oculta'}`, /Recursos dispon[ií]veis/.test(txt) === E.previa);
    ok(`${nome} registrar ocorrência disponível`, b.some(x => /Registrar ocorrência/.test(x)) === E.ocorr, b.filter(x => /ocorr/i.test(x)).join(','));
    // recursos
    await page.goto(`${P.BASE}/patio?recurso=vaga:${vaga.id}`); await page.waitForTimeout(1500);
    const b2 = (await page.getByRole('button').allInnerTexts()).map(s => s.trim());
    ok(`${nome} manutenção de recurso ${E.manut ? 'oferecida' : 'oculta'}`, b2.some(x => /manuten/i.test(x)) === E.manut, b2.filter(x => /manuten/i.test(x)).join(','));
    ok(`${nome} interdição de área ${E.interd ? 'oferecida' : 'oculta'}`, b2.some(x => /Interditar área/.test(x)) === E.interd, b2.filter(x => /Interditar/.test(x)).join(','));
    ok(`${nome} sem erros de console`, erros.length === 0, erros.slice(0, 2).join(' | '));
    await browser.close();
  }
  for (const x of [doc, insp, ent, pat]) await P.limparOp(x.id);
  const falhas = P.resultados.filter(x => !x.ok); console.log(`\n${P.resultados.length - falhas.length}/${P.resultados.length} ok`);
})();
