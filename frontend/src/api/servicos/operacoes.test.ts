import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { ErroApi } from "../erros";
import { guardarSessao, reiniciarSessaoParaTestes } from "../sessao";
import { instalarJanela, simularFetch } from "../../testes/ambiente";
import { listarDescricoesDeCarga } from "./operacoes";

let restaurar: () => void = () => {};
beforeEach(() => {
  instalarJanela();
  reiniciarSessaoParaTestes();
  guardarSessao({ token: "tok-9", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
});
afterEach(() => restaurar());

test("GET /operations/cargo-descriptions com token, sem corpo e sem query", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: { descricoes: ["Soja a granel", "Milho"] } }));
  restaurar = s.restaurar;
  const r = await listarDescricoesDeCarga();
  const c = s.chamadas[0];
  assert.equal(c.metodo, "GET");
  assert.equal(c.url.pathname, "/api/v1/operations/cargo-descriptions");
  assert.equal(c.url.search, "");
  assert.equal(c.cabecalhos.Authorization, "Bearer tok-9");
  assert.deepEqual(r.descricoes, ["Soja a granel", "Milho"]);
  assert.equal(s.chamadas.length, 1);
});

test("sem histórico: 200 com lista vazia, sem erro", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: { descricoes: [] } }));
  restaurar = s.restaurar;
  assert.deepEqual((await listarDescricoesDeCarga()).descricoes, []);
});

test("sem permissão (403) vira ErroApi", async () => {
  const s = simularFetch(() => ({ status: 403, corpo: { codigo: "SEM_PERMISSAO", detail: "Função sem permissão." } }));
  restaurar = s.restaurar;
  await assert.rejects(
    () => listarDescricoesDeCarga(),
    (e: unknown) => e instanceof ErroApi && e.status === 403,
  );
});

test("falha do servidor (500) vira ErroApi", async () => {
  const s = simularFetch(() => ({ status: 500, corpo: { detail: "erro" } }));
  restaurar = s.restaurar;
  await assert.rejects(
    () => listarDescricoesDeCarga(),
    (e: unknown) => e instanceof ErroApi && e.status === 500,
  );
});
