import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { assinarSessao, guardarSessao, lerSessao, limparSessao, reiniciarSessaoParaTestes } from "./sessao";
import { instalarJanela, type ArmazenamentoFalso } from "../testes/ambiente";

let armazenamento: ArmazenamentoFalso;
beforeEach(() => {
  armazenamento = instalarJanela();
  reiniciarSessaoParaTestes();
});

const futuro = () => new Date(Date.now() + 3_600_000).toISOString();

test("guarda só token e expiração, nunca senha", () => {
  guardarSessao({ token: "abc", expiraEm: futuro() });
  const bruto = JSON.parse(armazenamento.getItem("terminal-portuario:sessao")!) as Record<string, unknown>;
  assert.deepEqual(Object.keys(bruto).sort(), ["expiraEm", "token"]);
});

test("restaura a sessão ao recarregar (cache vazio, armazenamento cheio)", () => {
  guardarSessao({ token: "abc", expiraEm: futuro() });
  reiniciarSessaoParaTestes();
  assert.equal(lerSessao()?.token, "abc");
});

test("token vencido é descartado", () => {
  guardarSessao({ token: "abc", expiraEm: new Date(Date.now() - 1000).toISOString() });
  assert.equal(lerSessao(), null);
  assert.equal(armazenamento.getItem("terminal-portuario:sessao"), null);
});

test("armazenamento corrompido vira sessão ausente", () => {
  armazenamento.setItem("terminal-portuario:sessao", "{não é json");
  assert.equal(lerSessao(), null);
  reiniciarSessaoParaTestes();
  armazenamento.setItem("terminal-portuario:sessao", JSON.stringify({ token: 1 }));
  assert.equal(lerSessao(), null);
});

test("limpar avisa os ouvintes uma vez", () => {
  guardarSessao({ token: "abc", expiraEm: futuro() });
  let n = 0;
  assinarSessao(() => n++);
  limparSessao();
  limparSessao();
  assert.equal(n, 1);
  assert.equal(lerSessao(), null);
});
