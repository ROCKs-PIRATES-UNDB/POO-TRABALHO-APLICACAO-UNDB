const P = require('./perm-lib.js');
(async () => { const ops = (await P.call('supervisor', 'GET', '/operations')).body; for (const o of ops) await P.limparOp(o.id);
  const o2 = (await P.call('supervisor', 'GET', '/operations')).body; const rs = (await P.call('supervisor', 'GET', '/resources')).body;
  console.log('ativas', o2.map(o => o.estado + ':' + o.placa).join(' ') || '(nenhuma)'); console.log(rs.vagas.map(v => v.codigo + ':' + v.estado).join(' '), '|', rs.equipamentos.map(e => e.nome + ':' + e.estado).join(' ')); })();
