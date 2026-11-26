const L = require('./lib'); const { ok } = L;
(async () => {
  const { browser, ctx, page, erros } = await L.novo();
  // rota protegida sem sessão
  await page.goto(L.BASE + '/fila'); await page.waitForURL(/login/);
  ok('rota protegida sem sessão redireciona ao login com ?proximo', /proximo=%2Ffila/.test(page.url()), page.url());
  // campos obrigatórios
  await page.getByRole('button', { name: /^Entrar/ }).click();
  ok('login: campos obrigatórios mostram erro', await page.getByText('Informe o login.').isVisible() && await page.getByText('Informe a senha.').isVisible());
  // credencial inválida
  await page.getByLabel('Login').fill('recepcao'); await page.getByLabel('Senha').fill('errada-errada-1');
  await page.getByRole('button', { name: /^Entrar/ }).click(); await page.waitForTimeout(1200);
  const alerta = await page.getByRole('alert').first().innerText().catch(() => '');
  ok('login inválido: mensagem do servidor e senha limpa', /inválid/i.test(alerta) && (await page.getByLabel('Senha').inputValue()) === '', alerta);
  await page.screenshot({ path: 'shots/auth-login-invalido.png' });
  // login válido com destino
  await page.getByLabel('Login').fill('recepcao'); await page.getByLabel('Senha').fill(L.SENHA);
  await page.getByRole('button', { name: /^Entrar/ }).click(); await page.waitForURL(/\/fila/, { timeout: 15000 });
  ok('login válido volta ao destino original (/fila)', page.url().endsWith('/fila'));
  const tk = await page.evaluate(() => sessionStorage.getItem('terminal-portuario:sessao'));
  ok('sessão guardada em sessionStorage sem senha', tk && !tk.includes(L.SENHA) && JSON.parse(tk).token, '');
  ok('localStorage sem token', (await page.evaluate(() => JSON.stringify(localStorage))).indexOf('token') < 0);
  // reload restaura
  await page.reload(); await page.waitForTimeout(2000);
  ok('recarregar restaura a sessão', page.url().endsWith('/fila') && await page.getByRole('button', { name: 'Menu do usuário' }).isVisible());
  // /login estando autenticado
  await page.goto(L.BASE + '/login'); await page.waitForTimeout(1500);
  ok('/login autenticado redireciona', !page.url().includes('/login'), page.url());
  // menu do usuário
  await page.getByRole('button', { name: 'Menu do usuário' }).click();
  ok('menu mostra nome e função', await page.getByText('Rita Recepção').first().isVisible() && await page.getByText(/Recepção/).first().isVisible());
  // trocar senha: validações
  await page.getByRole('menuitem', { name: 'Trocar senha' }).click();
  await page.getByRole('button', { name: /Trocar senha|Salvar|Alterar/ }).last().click().catch(() => {});
  await page.waitForTimeout(500);
  await page.screenshot({ path: 'shots/auth-troca-vazia.png' });
  const dlg = page.getByRole('dialog');
  await dlg.getByLabel('Senha atual').fill('errada-errada-1'); await dlg.getByLabel('Nova senha', { exact: true }).fill('Nova-Senha-E2E-2026!'); await dlg.getByLabel('Confirmar nova senha').fill('Nova-Senha-E2E-2026!');
  await dlg.getByRole('button', { name: /Trocar senha|Salvar|Alterar/ }).last().click(); await page.waitForTimeout(1200);
  ok('senha atual errada: mensagem, diálogo aberto, sessão mantida', await dlg.isVisible() && (await dlg.innerText()).match(/senha atual|incorret|inválid/i) && !page.url().includes('/login'), (await dlg.innerText()).replace(/\n/g,' | ').slice(0,200));
  await dlg.getByLabel('Senha atual').fill(L.SENHA); await dlg.getByLabel('Confirmar nova senha').fill('diferente-diferente');
  await dlg.getByRole('button', { name: /Trocar senha|Salvar|Alterar/ }).last().click(); await page.waitForTimeout(600);
  ok('confirmação diferente é recusada no cliente', /não confere|iguais|coincid/i.test(await dlg.innerText()), (await dlg.innerText()).replace(/\n/g,' | ').slice(0,160));
  await dlg.getByLabel('Confirmar nova senha').fill('Nova-Senha-E2E-2026!');
  await dlg.getByRole('button', { name: /Trocar senha|Salvar|Alterar/ }).last().click(); await page.waitForTimeout(1500);
  ok('troca de senha ok: diálogo fecha e continua logada', !(await dlg.isVisible().catch(() => false)) && !page.url().includes('/login'));
  ok('nova senha vale no servidor; antiga não', !!(await L.apiLogin('recepcao', 'Nova-Senha-E2E-2026!')) && !(await L.apiLogin('recepcao', L.SENHA)));
  // desfaz
  const t2 = await L.apiLogin('recepcao', 'Nova-Senha-E2E-2026!');
  await L.api(t2.access_token, 'POST', '/auth/change-password', { senha_atual: 'Nova-Senha-E2E-2026!', nova_senha: L.SENHA });
  // token da sessão do navegador morreu → próxima ação leva ao login
  await page.reload(); await page.waitForTimeout(2500);
  ok('após troca por outro meio, token antigo (401) leva ao login', page.url().includes('/login'), page.url());
  // logout
  await L.entrar(page, 'recepcao');
  await page.getByRole('button', { name: 'Menu do usuário' }).click(); await page.getByRole('menuitem', { name: 'Sair' }).click(); await page.waitForURL(/login/);
  ok('logout limpa a sessão', (await page.evaluate(() => sessionStorage.getItem('terminal-portuario:sessao'))) === null);
  await page.goto(L.BASE + '/patio'); await page.waitForURL(/login/);
  ok('após logout, rota protegida exige login', true);
  await page.goBack().catch(()=>{}); await page.waitForTimeout(800);
  ok('botão voltar após logout não expõe dados', page.url().includes('/login'), page.url());
  // token adulterado
  await L.entrar(page, 'recepcao');
  await page.evaluate(() => { const s = JSON.parse(sessionStorage.getItem('terminal-portuario:sessao')); s.token = s.token.slice(0, -4) + 'xxxx'; sessionStorage.setItem('terminal-portuario:sessao', JSON.stringify(s)); });
  await page.reload(); await page.waitForTimeout(2500);
  ok('token inválido: volta ao login e limpa a sessão', page.url().includes('/login') && (await page.evaluate(() => sessionStorage.getItem('terminal-portuario:sessao'))) === null, page.url());
  // sessão vencida (expiraEm no passado)
  await L.entrar(page, 'recepcao');
  await page.evaluate(() => { const s = JSON.parse(sessionStorage.getItem('terminal-portuario:sessao')); s.expiraEm = new Date(Date.now() - 1000).toISOString(); sessionStorage.setItem('terminal-portuario:sessao', JSON.stringify(s)); });
  await page.reload(); await page.waitForTimeout(2000);
  ok('sessão vencida localmente: volta ao login', page.url().includes('/login'));
  // destino malicioso
  await page.goto(L.BASE + '/login?proximo=//evil.example'); await page.getByLabel('Login').fill('recepcao'); await page.getByLabel('Senha').fill(L.SENHA);
  await page.getByRole('button', { name: /^Entrar/ }).click(); await page.waitForURL(u => !u.pathname.startsWith('/login'), { timeout: 15000 });
  ok('?proximo externo é ignorado', page.url().startsWith(L.BASE + '/dashboard'), page.url());
  ok('console sem erros (auth)', erros.filter(e => !/401|Failed to load resource/.test(e)).length === 0, JSON.stringify(erros.slice(0, 3)));
  await browser.close();
  require('fs').writeFileSync('res-auth.json', JSON.stringify(L.resultados, null, 1));
})().catch(e => { console.error('ERRO DE EXECUÇÃO', e); process.exit(1); });
