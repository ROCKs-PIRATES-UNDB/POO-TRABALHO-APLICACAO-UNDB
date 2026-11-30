import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, test } from "node:test";
import { ErroApi } from "../erros";
import { guardarSessao, reiniciarSessaoParaTestes } from "../sessao";
import { instalarJanela, simularFetch } from "../../testes/ambiente";
import { listarDescricoesDeCarga, opcoesDeEntrada, preverAlocacao } from "./operacoes";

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

describe("opcoesDeEntrada", () => {
  const corpo = {
    vagas: [
      { vaga_id: "v-1", codigo: "V-01", area: "Pátio A", disponivel: true, motivo: null },
      { vaga_id: "v-2", codigo: "V-02", area: "Câmara fria", disponivel: false, motivo: "Ocupada" },
    ],
  };

  test("GET /operations/{id}/yard-entry-options com token, sem corpo e sem query", async () => {
    const s = simularFetch(() => ({ status: 200, corpo }));
    restaurar = s.restaurar;
    const r = await opcoesDeEntrada("op/1");
    const c = s.chamadas[0];
    assert.equal(c.metodo, "GET");
    assert.equal(c.url.pathname, "/api/v1/operations/op%2F1/yard-entry-options");
    assert.equal(c.url.search, "");
    assert.equal(c.cabecalhos.Authorization, "Bearer tok-9");
    assert.deepEqual(r, corpo);
  });

  test("repassa o AbortSignal ao fetch, para a consulta poder ser cancelada", async () => {
    const original = globalThis.fetch;
    let recebido: AbortSignal | null | undefined;
    globalThis.fetch = (async (_url: RequestInfo | URL, init?: RequestInit) => {
      recebido = init?.signal;
      return new Response(JSON.stringify(corpo), { status: 200, headers: { "Content-Type": "application/json" } });
    }) as typeof fetch;
    restaurar = () => {
      globalThis.fetch = original;
    };
    const controle = new AbortController();
    await opcoesDeEntrada("op-1", controle.signal);
    assert.equal(recebido, controle.signal);
  });

  for (const [status, codigo, detail] of [
    [403, "SEM_PERMISSAO", "Função sem permissão."],
    [404, "NAO_ENCONTRADO", "Operação não encontrada."],
    [409, "ERRO_DE_DOMINIO", "Operação não está liberada para entrada."],
  ] as const) {
    test(`${status} vira ErroApi com a mensagem do servidor`, async () => {
      const s = simularFetch(() => ({ status, corpo: { codigo, detail } }));
      restaurar = s.restaurar;
      await assert.rejects(
        () => opcoesDeEntrada("op-1"),
        (e: unknown) => e instanceof ErroApi && e.status === status && e.message === detail,
      );
    });
  }
});

describe("preverAlocacao", () => {
  const previa = { completa: true, faltando: [], vaga: null, doca: null, equipamento: null };

  test("GET /operations/{id}/allocation-preview com token, sem corpo e sem query", async () => {
    const s = simularFetch(() => ({ status: 200, corpo: previa }));
    restaurar = s.restaurar;
    assert.deepEqual(await preverAlocacao("op/1"), previa);
    const c = s.chamadas[0];
    assert.equal(c.metodo, "GET");
    assert.equal(c.url.pathname, "/api/v1/operations/op%2F1/allocation-preview");
    assert.equal(c.url.search, "");
    assert.equal(c.cabecalhos.Authorization, "Bearer tok-9");
  });

  test("repassa o AbortSignal ao fetch e abortar rejeita com AbortError (não com ErroApi)", async () => {
    const original = globalThis.fetch;
    let recebido: AbortSignal | null | undefined;
    globalThis.fetch = ((_url: RequestInfo | URL, init?: RequestInit) => {
      recebido = init?.signal;
      return new Promise<Response>((_res, rej) => {
        init?.signal?.addEventListener("abort", () => rej(new DOMException("Aborted", "AbortError")));
      });
    }) as typeof fetch;
    restaurar = () => {
      globalThis.fetch = original;
    };
    const controle = new AbortController();
    const pendente = preverAlocacao("op-1", controle.signal);
    assert.equal(recebido, controle.signal);
    controle.abort();
    await assert.rejects(
      () => pendente,
      (e: unknown) => e instanceof DOMException && e.name === "AbortError" && !(e instanceof ErroApi),
    );
  });
});
