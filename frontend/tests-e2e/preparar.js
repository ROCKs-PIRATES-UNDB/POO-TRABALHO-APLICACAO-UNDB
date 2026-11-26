// Cria (se faltarem) os funcionários de teste usados pelos roteiros E2E. Só para um banco de TESTE.
// Uso: E2E_ADMIN_LOGIN=admin E2E_ADMIN_SENHA=... node preparar.js
const L = require('./lib.js');
const FUNCIONARIOS = [
  ['recepcao', 'Rita Recepção', 'RECEPCAO', []],
  ['inspetor', 'Igor Inspetor', 'INSPETOR', []],
  ['operador', 'Otávio Operador', 'OPERADOR', ['carga', 'descarga']],
  ['operador2', 'Olga Operadora (só descarga)', 'OPERADOR', ['descarga']],
  ['supervisor', 'Sônia Supervisora', 'SUPERVISOR', []],
];
(async () => {
  const adm = await L.apiLogin(process.env.E2E_ADMIN_LOGIN ?? 'admin', process.env.E2E_ADMIN_SENHA);
  if (!adm) { console.error('Login do administrador falhou (E2E_ADMIN_LOGIN / E2E_ADMIN_SENHA).'); process.exit(1); }
  const existentes = (await L.api(adm.access_token, 'GET', '/employees')).body.map((f) => f.nome);
  for (const [login, nome, funcao, habilitacoes] of FUNCIONARIOS) {
    if (existentes.includes(nome)) { console.log('já existe:', nome); continue; }
    const r = await L.api(adm.access_token, 'POST', '/employees', { nome, login, funcao, habilitacoes, senha_inicial: L.SENHA });
    console.log(r.status === 201 ? 'criado:' : `erro ${r.status}:`, nome, r.body?.detail ?? '');
  }
  console.log('O administrador de teste deve ter login "admin" e a senha E2E_SENHA (padrão do lib.js) para os roteiros de permissão.');
})();
