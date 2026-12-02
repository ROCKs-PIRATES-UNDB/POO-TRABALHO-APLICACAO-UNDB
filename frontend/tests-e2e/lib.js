const { chromium } = require('playwright');
const BASE = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:3000', API = process.env.E2E_API_URL ?? 'http://127.0.0.1:8000/api/v1';
const SENHA = process.env.E2E_SENHA ?? 'Senha-E2E-2026!!'; // senha dos funcionários de teste criados por `preparar.js`
require('fs').mkdirSync('shots', { recursive: true });
const resultados = [];
const ok = (nome, cond, nota = '') => { resultados.push({ nome, ok: !!cond, nota }); console.log((cond ? 'OK   ' : 'FALHA'), nome, nota); };
async function novo(opts = {}) {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, ...opts });
  const page = await ctx.newPage();
  const erros = [];
  page.on('console', m => { if (m.type() === 'error') erros.push(m.text()); });
  page.on('pageerror', e => erros.push('PAGEERROR ' + e.message));
  return { browser, ctx, page, erros };
}
async function entrar(page, login, senha = SENHA, destino = '/dashboard') {
  await page.goto(BASE + '/login');
  await page.getByLabel('Login').fill(login);
  await page.getByLabel('Senha').fill(senha);
  await page.getByRole('button', { name: /^Entrar/ }).click();
  await page.waitForURL(u => !u.pathname.startsWith('/login'), { timeout: 15000 });
  await page.waitForTimeout(1500);
}
async function apiLogin(login, senha = SENHA) {
  const r = await fetch(API + '/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ login, senha }) });
  return r.ok ? (await r.json()) : null;
}
async function api(token, method, path, body) {
  const r = await fetch(API + path, { method, headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token }, body: body ? JSON.stringify(body) : undefined });
  let j = null; try { j = await r.json(); } catch {}
  return { status: r.status, body: j };
}
module.exports = { chromium, BASE, API, SENHA, ok, novo, entrar, apiLogin, api, resultados };
// ---- helpers de UI ----
module.exports.abrir = async (page, placa) => { await page.goto(`${BASE}/fila?caminhao=${placa}`); await page.waitForSelector('[aria-label="Próximo passo"]', { timeout: 15000 }).catch(() => {}); await page.waitForTimeout(800); };
module.exports.painelTexto = async (page) => (await page.locator('body').innerText());
module.exports.temBotao = async (page, nome) => (await page.getByRole('button', { name: nome, exact: true }).count()) > 0;
module.exports.dlg = (page) => page.getByRole('dialog');
// Lista de vagas da autorização de entrada: um botão de rádio por vaga (as indisponíveis ficam desabilitadas).
module.exports.vagasTextos = async (page) => (await page.getByRole('dialog').locator('label:has(input[name="vaga"])').allInnerTexts()).map((t) => t.replace(/\s+/g, ' ').trim());
module.exports.escolherVaga = (page, n) => page.getByRole('dialog').locator('input[name="vaga"]:not(:disabled)').nth(n).check();
module.exports.escolherVagaPorTexto = (page, texto) => page.getByRole('dialog').locator('label:has(input[name="vaga"]:not(:disabled))').filter({ hasText: texto }).first().locator('input').check();
module.exports.estadoApi = async (login, placa) => { const t = await apiLogin(login); const r = await api(t.access_token, 'GET', '/operations'); return (r.body ?? []).find(o => o.placa === placa); };
