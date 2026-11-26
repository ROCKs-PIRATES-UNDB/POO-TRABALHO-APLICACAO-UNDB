const L = require('./lib.js');
const S = Date.now().toString(36).toUpperCase().slice(-4);
let n = 0;
const tok = {};
async function t(l) { return (tok[l] ??= (await L.apiLogin(l)).access_token); }
const call = async (login, m, p, b) => L.api(await t(login), m, p, b);
async function chegada(extra = {}) {
  const placa = `P${S}${(n++).toString(36).toUpperCase()}`.slice(0, 7);
  const r = await call('recepcao', 'POST', '/operations', { placa, tipo: 'descarga', transportadora: 'Transp Perm', descricao_carga: 'carga teste perm', caracteristicas: ['comum'], documentacao_regular: true, exige_inspecao: false, motorista: { nome: 'Motorista Perm', documento: 'PERM' + S + n }, ...extra });
  return { id: r.body.id, placa, estado: r.body.estado, r };
}
async function vaga() { const rs = (await call('operador', 'GET', '/resources')).body; return rs.vagas.find(v => v.estado === 'LIVRE' && !v.area_refrigerada)?.id; }
async function noPatio() { const c = await chegada(); const v = await vaga(); const r = await call('recepcao', 'POST', `/operations/${c.id}/yard-entry`, { vaga_id: v }); return { ...c, estado: r.body.estado, r }; }
async function emOperacao() { const c = await noPatio(); const r = await call('operador', 'POST', `/operations/${c.id}/start`); return { ...c, estado: r.body?.operacao?.estado ?? r.body?.estado, r }; }
async function limparOp(id) {
  for (let i = 0; i < 4; i++) {
    const o = (await call('supervisor', 'GET', `/operations/${id}`)).body; const ac = o.acoes_permitidas ?? [];
    if (o.estado === 'FINALIZADO') return;
    if (o.estado === 'EM_OPERACAO') await call('supervisor', 'POST', `/operations/${id}/finish`);
    else if (o.estado === 'AGUARDANDO_LIBERACAO') await call('supervisor', 'POST', `/operations/${id}/release`);
    else if (ac.includes('cancel')) await call('supervisor', 'POST', `/operations/${id}/cancel`, { motivo: 'limpeza' });
    else return;
  }
}
module.exports = { limparOp, ...L, S, call, chegada, noPatio, emOperacao, vaga };
