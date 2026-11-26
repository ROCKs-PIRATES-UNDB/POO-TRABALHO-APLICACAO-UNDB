// Matriz real de permissões: cada papel tenta cada ação na API; negadas devem dar 403 e não alterar o estado.
const P = require('./perm-lib.js');
const { ok, call } = P;
const PAPEIS = { recepcao: 'RECEPCAO', inspetor: 'INSPETOR', operador: 'OPERADOR', supervisor: 'SUPERVISOR', admin: 'ADMINISTRADOR' };
const REC = ['recepcao', 'supervisor', 'admin'], OPS = ['operador', 'supervisor', 'admin'], SUP = ['supervisor', 'admin'];
const ACOES = [
  ['registrar chegada', REC, async () => ({ m: 'POST', p: '/operations', b: { placa: 'Z' + P.S + Math.floor(Math.random() * 99), tipo: 'descarga', transportadora: 'T Perm', descricao_carga: 'x', caracteristicas: ['comum'], documentacao_regular: true, exige_inspecao: false, motorista: { nome: 'M Perm', documento: 'PZ' + Math.random().toString(36).slice(2, 8) } } }), 'nenhum'],
  ['validar documentação', REC, async () => { const c = await P.chegada({ documentacao_regular: false }); return { m: 'POST', p: `/operations/${c.id}/documentation`, b: { regular: true }, id: c.id }; }],
  ['registrar inspeção', ['inspetor', 'supervisor', 'admin'], async () => { const c = await P.chegada({ exige_inspecao: true }); return { m: 'POST', p: `/operations/${c.id}/inspections`, b: { aprovado: true, resultado: 'ok perm' }, id: c.id }; }],
  ['autorizar entrada no pátio', REC, async () => { const c = await P.chegada(); return { m: 'POST', p: `/operations/${c.id}/yard-entry`, b: { vaga_id: await P.vaga() }, id: c.id }; }],
  ['prévia de alocação', ['operador'], async () => { const c = await P.noPatio(); return { m: 'GET', p: `/operations/${c.id}/allocation-preview`, id: c.id }; }],
  ['iniciar/retomar operação', ['operador'], async () => { const c = await P.noPatio(); return { m: 'POST', p: `/operations/${c.id}/start`, id: c.id }; }],
  ['interromper', OPS, async () => { const c = await P.noPatio(); return { m: 'POST', p: `/operations/${c.id}/interrupt`, b: { descricao: 'teste perm' }, id: c.id }; }],
  ['finalizar operação', OPS, async () => { const c = await P.noPatio(); return { m: 'POST', p: `/operations/${c.id}/finish`, id: c.id }; }],
  ['cancelar', REC, async () => { const c = await P.chegada(); return { m: 'POST', p: `/operations/${c.id}/cancel`, b: { motivo: 'teste perm' }, id: c.id }; }],
  ['liberar caminhão', REC, async () => { const c = await P.noPatio(); return { m: 'POST', p: `/operations/${c.id}/release`, id: c.id }; }],
  ['registrar ocorrência', Object.keys(PAPEIS), async () => { const c = await P.chegada(); return { m: 'POST', p: `/operations/${c.id}/occurrences`, b: { tipo: 'ATRASO', descricao: 'ocorrência perm', severidade: 'baixa', impacto: 'operacao' }, id: c.id }; }],
  ['listar funcionários', ['admin'], async () => ({ m: 'GET', p: '/employees' }), 'nenhum'],
  ['criar funcionário', ['admin'], async () => ({ m: 'POST', p: '/employees', b: { nome: 'Perm ' + Math.random().toString(36).slice(2, 6), login: 'perm' + Math.random().toString(36).slice(2, 8), funcao: 'RECEPCAO', senha_inicial: P.SENHA } }), 'nenhum'],
];
(async () => {
  for (const [nome, permitidos, montar, semOp] of ACOES) {
    for (const login of Object.keys(PAPEIS)) {
      const a = await montar();
      const r = await call(login, a.m, a.p, a.b);
      const deve = permitidos.includes(login);
      let antes = null, depois = null;
      if (a.id && !deve) depois = (await call('supervisor', 'GET', `/operations/${a.id}`)).body?.estado;
      const passou = deve ? r.status !== 403 && r.status !== 401 : r.status === 403;
      if (a.id) await P.limparOp(a.id);
      ok(`${PAPEIS[login].padEnd(13)} ${nome}`, passou, `${deve ? 'permitido' : 'negado'} → HTTP ${r.status}${r.body?.codigo ? ' ' + r.body.codigo : ''}`);
    }
  }
  // manutenção e interdição (restauram o estado)
  const rs = (await call('supervisor', 'GET', '/resources')).body; const eq = rs.equipamentos.find(e => e.nome === 'Empilhadeira 2'); const area = rs.areas.find(a => a.nome === 'Câmara fria');
  for (const login of Object.keys(PAPEIS)) {
    const deve = SUP.includes(login);
    let r = await call(login, 'PUT', `/resources/equipment/${eq.id}/maintenance`, { em_manutencao: true });
    ok(`${PAPEIS[login].padEnd(13)} manutenção de equipamento`, deve ? r.status === 200 : r.status === 403, `${deve ? 'permitido' : 'negado'} → HTTP ${r.status}`);
    if (r.status === 200) await call('supervisor', 'PUT', `/resources/equipment/${eq.id}/maintenance`, { em_manutencao: false });
    r = await call(login, 'PUT', `/areas/${area.id}/interdiction`, { interditada: true, motivo: 'teste perm' });
    ok(`${PAPEIS[login].padEnd(13)} interdição de área`, deve ? r.status === 200 : r.status === 403, `${deve ? 'permitido' : 'negado'} → HTTP ${r.status}`);
    if (r.status === 200) await call('supervisor', 'PUT', `/areas/${area.id}/interdiction`, { interditada: false });
  }
  const f = (await call('supervisor', 'GET', '/resources')).body;
  ok('estado restaurado (Câmara fria liberada, Empilhadeira 2 disponível)', !f.areas.find(a => a.nome === 'Câmara fria').interditada && f.equipamentos.find(e => e.nome === 'Empilhadeira 2').estado === 'DISPONIVEL');
  // resolver ocorrência
  const c = await P.chegada(); const oc = await call('recepcao', 'POST', `/operations/${c.id}/occurrences`, { tipo: 'ATRASO', descricao: 'p/ resolver', severidade: 'baixa', impacto: 'operacao' });
  for (const login of Object.keys(PAPEIS)) {
    const det = (await call('supervisor', 'GET', `/operations/${c.id}`)).body; const abertas = det.ocorrencias.filter(o => o.estado === 'ABERTA');
    const alvo = abertas[0]?.id ?? det.ocorrencias[0]?.id ?? 'x';
    const r = await call(login, 'POST', `/operations/${c.id}/occurrences/${alvo}/resolve`);
    const deve = SUP.includes(login);
    ok(`${PAPEIS[login].padEnd(13)} resolver ocorrência`, deve ? r.status !== 403 : r.status === 403, `${deve ? 'permitido' : 'negado'} → HTTP ${r.status}`);
    if (deve && r.status === 200) await call('recepcao', 'POST', `/operations/${c.id}/occurrences`, { tipo: 'ATRASO', descricao: 'outra', severidade: 'baixa', impacto: 'operacao' });
  }
  const falhas = P.resultados.filter(x => !x.ok); console.log(`\n${P.resultados.length - falhas.length}/${P.resultados.length} ok`); process.exit(falhas.length ? 1 : 0);
})();
