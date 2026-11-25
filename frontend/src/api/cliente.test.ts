import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { api } from "./cliente";
import { ErroApi } from "./erros";
import { guardarSessao, lerSessao, reiniciarSessaoParaTestes } from "./sessao";
import { falharRede, instalarJanela, simularFetch } from "../testes/ambiente";

let restaurar: () => void = () => {};
beforeEach(() => {
  instalarJanela();
  reiniciarSessaoParaTestes();
  guardarSessao({ token: "tok-123", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
});
afterEach(() => restaurar());

test("envia Authorization Bearer e o corpo em JSON", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: { ok: true } }));
  restaurar = s.restaurar;
  await api.post("/operations", { placa: "ABC1D23" });
  const c = s.chamadas[0];
  assert.equal(c.metodo, "POST");
  assert.equal(c.url.pathname, "/api/v1/operations");
  assert.equal(c.cabecalhos.Authorization, "Bearer tok-123");
  assert.equal(c.cabecalhos["Content-Type"], "application/json");
  assert.deepEqual(c.corpo, { placa: "ABC1D23" });
});

test("rota pública não envia o token", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: {} }));
  restaurar = s.restaurar;
  await api.post("/auth/login", { login: "a", senha: "b" }, { publica: true });
  assert.equal(s.chamadas[0].cabecalhos.Authorization, undefined);
});

test("estado repetível vira vários parâmetros", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: [] }));
  restaurar = s.restaurar;
  await api.get("/operations", { consulta: { estado: ["NO_PATIO", "EM_OPERACAO"], vazio: undefined } });
  assert.deepEqual(s.chamadas[0].url.searchParams.getAll("estado"), ["NO_PATIO", "EM_OPERACAO"]);
  assert.equal(s.chamadas[0].url.searchParams.has("vazio"), false);
});

test("401 descarta a sessão e reporta NAO_AUTENTICADO", async () => {
  const s = simularFetch(() => ({ status: 401, corpo: { codigo: "NAO_AUTENTICADO", detail: "Sessão inválida." } }));
  restaurar = s.restaurar;
  await assert.rejects(api.get("/dashboard"), (e: unknown) => e instanceof ErroApi && e.naoAutenticado);
  assert.equal(lerSessao(), null);
});

test("401 de login não mexe na sessão existente e mostra a mensagem do servidor", async () => {
  const s = simularFetch(() => ({ status: 401, corpo: { codigo: "NAO_AUTENTICADO", detail: "Login ou senha inválidos." } }));
  restaurar = s.restaurar;
  await assert.rejects(api.post("/auth/login", {}, { publica: true }), /Login ou senha inválidos/);
  assert.equal(lerSessao()?.token, "tok-123");
});

test("403 e 409 preservam a mensagem e não derrubam a sessão", async () => {
  let status = 403;
  const s = simularFetch(() => ({ status, corpo: { codigo: status === 403 ? "PERMISSAO_NEGADA" : "REGRA_VIOLADA", detail: `msg ${status}` } }));
  restaurar = s.restaurar;
  await assert.rejects(api.post("/operations/x/start"), (e: unknown) => e instanceof ErroApi && e.semPermissao && e.message === "msg 403");
  status = 409;
  await assert.rejects(api.post("/operations/x/start"), (e: unknown) => e instanceof ErroApi && e.conflito && e.message === "msg 409");
  assert.equal(lerSessao()?.token, "tok-123");
});

test("204 devolve null", async () => {
  const s = simularFetch(() => ({ status: 204 }));
  restaurar = s.restaurar;
  assert.equal(await api.post("/employees/1/access", {}), null);
});

test("sem sessão nem chega ao servidor", async () => {
  reiniciarSessaoParaTestes();
  instalarJanela();
  const s = simularFetch(() => ({ status: 200, corpo: {} }));
  restaurar = s.restaurar;
  await assert.rejects(api.get("/dashboard"), (e: unknown) => e instanceof ErroApi && e.naoAutenticado);
  assert.equal(s.chamadas.length, 0);
});

test("servidor fora do ar vira INDISPONIVEL", async () => {
  restaurar = falharRede();
  await assert.rejects(api.get("/dashboard"), (e: unknown) => e instanceof ErroApi && e.indisponivel && e.codigo === "INDISPONIVEL");
  assert.equal(lerSessao()?.token, "tok-123");
});
