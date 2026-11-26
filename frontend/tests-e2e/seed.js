// cenário de teste: várias operações em estados distintos + ocorrência aberta + equipamento em manutenção
const P = require('./perm-lib.js');
(async () => {
  const out = {};
  out.doc = await P.chegada({ documentacao_regular: false, transportadora: 'Transp Alfa' });
  out.insp = await P.chegada({ exige_inspecao: true, transportadora: 'Transp Beta', caracteristicas: ['frágil'] });
  out.ent = await P.chegada({ transportadora: 'Transp Alfa', caracteristicas: ['prioritária'] });
  out.fria = await P.chegada({ caracteristicas: ['refrigerada'], transportadora: 'Transp Gama' });
  out.pat = await P.noPatio();
  out.pat2 = await P.noPatio();
  out.op = await P.emOperacao();
  console.log('op em operação:', out.op.estado, out.op.r.status);
  await P.call('supervisor', 'POST', `/operations/${out.ent.id}/occurrences`, { tipo: 'CARGA_DIVERGENTE', descricao: 'Divergência de volumes (seed E2E)', severidade: 'alta', impacto: 'operacao' });
  await P.call('supervisor', 'POST', `/operations/${out.op.id}/occurrences`, { tipo: 'ATRASO', descricao: 'Atraso no cais (seed E2E)', severidade: 'baixa', impacto: 'operacao' });
  console.log(JSON.stringify(Object.fromEntries(Object.entries(out).map(([k, v]) => [k, v.placa]))));
  require('fs').writeFileSync('seed.json', JSON.stringify(Object.fromEntries(Object.entries(out).map(([k, v]) => [k, { id: v.id, placa: v.placa }]))));
})();
