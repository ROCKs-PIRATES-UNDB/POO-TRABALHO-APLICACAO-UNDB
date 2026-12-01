import assert from "node:assert/strict";
import { test } from "node:test";
import { ErroApi, erroDaResposta, erroIndisponivel, mensagemDeErro } from "./erros";

test("usa codigo e detail do servidor", () => {
  const e = erroDaResposta(409, { codigo: "REGRA_VIOLADA", detail: "Interrompa antes de cancelar." });
  assert.equal(e.status, 409);
  assert.equal(e.codigo, "REGRA_VIOLADA");
  assert.equal(e.message, "Interrompa antes de cancelar.");
  assert.ok(e.conflito);
  assert.ok(!e.semPermissao && !e.naoAutenticado);
});

test("403 é falta de permissão e 401 é sessão", () => {
  assert.ok(erroDaResposta(403, { codigo: "PERMISSAO_NEGADA", detail: "Sua função não tem permissão para esta ação." }).semPermissao);
  const e401 = erroDaResposta(401, { codigo: "NAO_AUTENTICADO", detail: "Login ou senha inválidos." });
  assert.ok(e401.naoAutenticado);
  assert.equal(e401.message, "Login ou senha inválidos.");
});

test("422 de validação junta as mensagens e não ecoa valores", () => {
  const e = erroDaResposta(422, { detail: [{ type: "missing", loc: ["body", "placa"], msg: "Field required" }, { msg: "Outro" }] });
  assert.equal(e.message, "Dados inválidos: Field required; Outro.");
});

test("sem corpo usa mensagem padrão por status", () => {
  assert.equal(erroDaResposta(401, null).codigo, "NAO_AUTENTICADO");
  assert.match(erroDaResposta(403, null).message, /permissão/);
  assert.match(erroDaResposta(500, "texto").message, /servidor/);
});

test("código desconhecido não quebra", () => {
  assert.equal(erroDaResposta(418, { codigo: "OUTRO", detail: "x" }).codigo, "DESCONHECIDO");
});

test("503 com o banco fora do ar: usa o código e a mensagem do servidor e conta como indisponível", () => {
  const e = erroDaResposta(503, {
    codigo: "BANCO_INDISPONIVEL",
    detail: "Banco de dados indisponível no momento. Tente novamente em instantes.",
  });
  assert.equal(e.status, 503);
  assert.equal(e.codigo, "BANCO_INDISPONIVEL");
  assert.equal(e.message, "Banco de dados indisponível no momento. Tente novamente em instantes.");
  assert.ok(e.indisponivel);
  assert.ok(!e.conflito && !e.naoAutenticado && !e.semPermissao);
});

test("servidor inalcançável", () => {
  const e = erroIndisponivel();
  assert.ok(e.indisponivel);
  assert.equal(e.codigo, "INDISPONIVEL");
});

test("mensagemDeErro usa a do ErroApi e o padrão para outros erros", () => {
  assert.equal(mensagemDeErro(new ErroApi(409, "REGRA_VIOLADA", "Conflito."), "padrão"), "Conflito.");
  assert.equal(mensagemDeErro(new Error("interno"), "padrão"), "padrão");
});
