import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import type { OcorrenciasResposta } from "../contrato";
import { ErroApi } from "../erros";
import { guardarSessao, reiniciarSessaoParaTestes } from "../sessao";
import { instalarJanela, simularFetch } from "../../testes/ambiente";
import { contagemFinalizadas, ocorrencia } from "../../testes/fabrica";
import { consultarFinalizadas, listarOcorrencias } from "./gestao";

let restaurar: () => void = () => {};
beforeEach(() => {
  instalarJanela();
  reiniciarSessaoParaTestes();
  guardarSessao({ token: "tok-9", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
});
afterEach(() => restaurar());

const resposta: OcorrenciasResposta = {
  itens: [
    {
      ocorrencia: ocorrencia({ id: "oc-9", tipo: "ACIDENTE", severidade: "alta" }),
      operacao: { id: "op-9", placa: "ABC1D23", transportadora: "Rota Sul", tipo: "carga", estado: "FINALIZADO", cancelada: false },
    },
  ],
  total: 1,
  abertas: 1,
  resolvidas: 0,
  limite: 50,
  deslocamento: 0,
};

test("GET /occurrences com token e sem parâmetros vazios", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: resposta }));
  restaurar = s.restaurar;
  const r = await listarOcorrencias();
  const c = s.chamadas[0];
  assert.equal(c.metodo, "GET");
  assert.equal(c.url.pathname, "/api/v1/occurrences");
  assert.equal(c.url.search, "");
  assert.equal(c.cabecalhos.Authorization, "Bearer tok-9");
  assert.equal(r.itens[0].operacao.estado, "FINALIZADO");
});

test("os filtros viram os nomes do contrato (operacao_id, limite, deslocamento…)", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: resposta }));
  restaurar = s.restaurar;
  await listarOcorrencias({
    estado: "RESOLVIDA",
    tipo: "ATRASO",
    severidade: "critica",
    operacaoId: "op-1",
    placa: "abc-1d23",
    limite: 50,
    deslocamento: 50,
  });
  const q = s.chamadas[0].url.searchParams;
  assert.deepEqual(Object.fromEntries(q.entries()), {
    estado: "RESOLVIDA",
    tipo: "ATRASO",
    severidade: "critica",
    operacao_id: "op-1",
    placa: "abc-1d23",
    limite: "50",
    deslocamento: "50",
  });
});

test("401 derruba a sessão; 422 e falha de rede chegam como ErroApi com mensagem pronta", async () => {
  let s = simularFetch(() => ({ status: 401, corpo: { codigo: "NAO_AUTENTICADO", detail: "Sessão inválida." } }));
  restaurar = s.restaurar;
  await assert.rejects(listarOcorrencias(), (e: unknown) => e instanceof ErroApi && e.naoAutenticado);
  restaurar();

  guardarSessao({ token: "tok-9", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
  s = simularFetch(() => ({ status: 422, corpo: { detail: [{ type: "less_than_equal", loc: ["query", "limite"], msg: "Input should be less than or equal to 500" }] } }));
  restaurar = s.restaurar;
  await assert.rejects(listarOcorrencias({ limite: 9999 }), (e: unknown) => e instanceof ErroApi && e.status === 422);
});

test("GET /reports/finalized-count envia só de e ate, com token, e devolve { de, ate, finalizadas }", async () => {
  const corpo = contagemFinalizadas({ finalizadas: 7 });
  const s = simularFetch(() => ({ status: 200, corpo }));
  restaurar = s.restaurar;
  const r = await consultarFinalizadas("2026-11-25T03:00:00.000Z", "2026-11-25T12:01:00.000Z");
  const c = s.chamadas[0];
  assert.equal(c.metodo, "GET");
  assert.equal(c.url.pathname, "/api/v1/reports/finalized-count");
  assert.deepEqual(Object.fromEntries(c.url.searchParams.entries()), {
    de: "2026-11-25T03:00:00.000Z",
    ate: "2026-11-25T12:01:00.000Z",
  });
  assert.equal(c.cabecalhos.Authorization, "Bearer tok-9");
  assert.deepEqual(r, corpo);
});
