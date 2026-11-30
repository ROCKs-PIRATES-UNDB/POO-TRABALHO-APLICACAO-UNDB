import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import type { BuscaDeMotoristaResposta, TransportadorasDoMotoristaResposta } from "../contrato";
import { ErroApi } from "../erros";
import { guardarSessao, reiniciarSessaoParaTestes } from "../sessao";
import { instalarJanela, simularFetch } from "../../testes/ambiente";
import { buscarMotoristaPorDocumento, listarTransportadorasDoMotorista } from "./motoristas";

let restaurar: () => void = () => {};
beforeEach(() => {
  instalarJanela();
  reiniciarSessaoParaTestes();
  guardarSessao({ token: "tok-9", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
});
afterEach(() => restaurar());

const achado: BuscaDeMotoristaResposta = {
  motorista: { id: "m-1", nome: "Maria da Silva", documento: "12345678909" },
};

test("GET /drivers/lookup com token e o documento como veio, sem montar na mão", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: achado }));
  restaurar = s.restaurar;
  const r = await buscarMotoristaPorDocumento("123.456.789-09");
  const c = s.chamadas[0];
  assert.equal(c.metodo, "GET");
  assert.equal(c.url.pathname, "/api/v1/drivers/lookup");
  assert.deepEqual([...c.url.searchParams.entries()], [["documento", "123.456.789-09"]]);
  assert.equal(c.cabecalhos.Authorization, "Bearer tok-9");
  assert.equal(r.motorista?.nome, "Maria da Silva");
});

test("documento com caracteres especiais vai codificado", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: { motorista: null } }));
  restaurar = s.restaurar;
  await buscarMotoristaPorDocumento("ab&c=1 2");
  assert.equal(s.chamadas[0].url.searchParams.get("documento"), "ab&c=1 2");
  assert.equal([...s.chamadas[0].url.searchParams.keys()].length, 1);
});

test("documento sem cadastro: 200 com motorista nulo, sem erro", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: { motorista: null } }));
  restaurar = s.restaurar;
  const r = await buscarMotoristaPorDocumento("999");
  assert.equal(r.motorista, null);
});

test("sem permissão (403) vira ErroApi", async () => {
  const s = simularFetch(() => ({ status: 403, corpo: { codigo: "SEM_PERMISSAO", detail: "Função sem permissão." } }));
  restaurar = s.restaurar;
  await assert.rejects(
    () => buscarMotoristaPorDocumento("123"),
    (e: unknown) => e instanceof ErroApi && e.status === 403,
  );
});

const sugeridas: TransportadorasDoMotoristaResposta = {
  transportadoras: [
    { id: "t-1", nome: "Rota Sul", ocorrencias: 3 },
    { id: "t-2", nome: "Beta Cargas", ocorrencias: 1 },
  ],
};

test("GET /drivers/{id}/carriers com token, o id na rota e sem query", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: sugeridas }));
  restaurar = s.restaurar;
  const r = await listarTransportadorasDoMotorista("0400f9ab-faf6-4c71-9f3e-b2b8cd8fc03b");
  const c = s.chamadas[0];
  assert.equal(c.metodo, "GET");
  assert.equal(c.url.pathname, "/api/v1/drivers/0400f9ab-faf6-4c71-9f3e-b2b8cd8fc03b/carriers");
  assert.equal(c.url.search, "");
  assert.equal(c.cabecalhos.Authorization, "Bearer tok-9");
  assert.deepEqual(
    r.transportadoras.map((t) => [t.nome, t.ocorrencias]),
    [
      ["Rota Sul", 3],
      ["Beta Cargas", 1],
    ],
  );
});

test("o id vai codificado na rota (nada do id escapa do caminho)", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: { transportadoras: [] } }));
  restaurar = s.restaurar;
  await listarTransportadorasDoMotorista("a/b?c=1");
  assert.equal(s.chamadas[0].url.pathname, "/api/v1/drivers/a%2Fb%3Fc%3D1/carriers");
  assert.equal(s.chamadas[0].url.search, "");
});

test("sem histórico: 200 com lista vazia, sem erro", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: { transportadoras: [] } }));
  restaurar = s.restaurar;
  const r = await listarTransportadorasDoMotorista("m-9");
  assert.deepEqual(r.transportadoras, []);
});

test("transportadoras: sem permissão (403) vira ErroApi", async () => {
  const s = simularFetch(() => ({ status: 403, corpo: { codigo: "SEM_PERMISSAO", detail: "Função sem permissão." } }));
  restaurar = s.restaurar;
  await assert.rejects(
    () => listarTransportadorasDoMotorista("m-1"),
    (e: unknown) => e instanceof ErroApi && e.status === 403,
  );
});
