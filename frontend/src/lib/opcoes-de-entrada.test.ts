import assert from "node:assert/strict";
import { describe, test } from "node:test";
import type { OpcaoVaga } from "@/types/terminal-proposto";
import {
  CarregadorDeOpcoesDeEntrada,
  MOTIVO_PADRAO,
  detalheDaVaga,
  resumoDasVagas,
  vagaMarcada,
  type EstadoDasOpcoes,
} from "./opcoes-de-entrada";

const vaga = (codigo: string, motivo: string | null = null, area = "Pátio A"): OpcaoVaga => ({
  vaga_id: `id-${codigo}`,
  codigo,
  area,
  disponivel: motivo === null,
  motivo,
});

const V01 = vaga("V-01");
const V02 = vaga("V-02");
const V04 = vaga("V-04", "Área sem refrigeração", "Câmara fria");
const V05 = vaga("V-05", "Ocupada", "Câmara fria");

describe("detalheDaVaga", () => {
  test("compatível: a área, sem mensagem extra", () => {
    assert.equal(detalheDaVaga(V01), "Pátio A");
  });
  test("incompatível: o motivo do servidor", () => {
    assert.equal(detalheDaVaga(V04), "Indisponível: Área sem refrigeração");
    assert.equal(detalheDaVaga(V05), "Indisponível: Ocupada");
  });
  test("indisponível sem motivo nunca fica em branco nem vira 'null'", () => {
    for (const motivo of [null, "", "   "]) {
      assert.equal(detalheDaVaga({ ...V04, motivo }), `Indisponível: ${MOTIVO_PADRAO}`);
    }
  });
});

describe("vagaMarcada", () => {
  test("sem escolha: a primeira vaga compatível, não a primeira da lista", () => {
    assert.equal(vagaMarcada([V04, V05, V02, V01], ""), "id-V-02");
  });
  test("mantém a escolha enquanto ela serve", () => {
    assert.equal(vagaMarcada([V01, V02], "id-V-02"), "id-V-02");
  });
  test("escolha que deixou de servir (ou sumiu) cai na primeira compatível", () => {
    assert.equal(vagaMarcada([V04, V01], "id-V-04"), "id-V-01");
    assert.equal(vagaMarcada([V01], "id-de-outra-operacao"), "id-V-01");
  });
  test("nenhuma compatível: nada marcado (nunca uma vaga desabilitada)", () => {
    assert.equal(vagaMarcada([V04, V05], ""), "");
    assert.equal(vagaMarcada([V04, V05], "id-V-04"), "");
    assert.equal(vagaMarcada([], ""), "");
  });
});

test("resumoDasVagas conta no singular e no plural", () => {
  assert.equal(resumoDasVagas([V01, V04, V05]), "1 vaga compatível de 3.");
  assert.equal(resumoDasVagas([V01, V02, V04]), "2 vagas compatíveis de 3.");
  assert.equal(resumoDasVagas([V04]), "0 vagas compatíveis de 1.");
});

describe("CarregadorDeOpcoesDeEntrada", () => {
  interface Pendente {
    operacaoId: string;
    signal: AbortSignal;
    resolver: (v: OpcaoVaga[]) => void;
    rejeitar: (e: unknown) => void;
  }
  function montar() {
    const pendentes: Pendente[] = [];
    const eventos: Array<[string, EstadoDasOpcoes]> = [];
    const c = new CarregadorDeOpcoesDeEntrada(
      (operacaoId, signal) =>
        new Promise<OpcaoVaga[]>((resolver, rejeitar) => pendentes.push({ operacaoId, signal, resolver, rejeitar })),
      (id, estado) => eventos.push([id, estado]),
      (e) => `erro: ${(e as Error).message}`,
    );
    const fim = () => new Promise((r) => setImmediate(r));
    return { c, pendentes, eventos, fim };
  }

  test("carregar: informa 'carregando' e depois as vagas", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.carregar("op-1");
    pendentes[0].resolver([V01]);
    await fim();
    assert.deepEqual(eventos, [
      ["op-1", { status: "carregando" }],
      ["op-1", { status: "pronto", vagas: [V01] }],
    ]);
  });

  test("falha vira 'erro' com a mensagem, e uma nova tentativa funciona", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.carregar("op-1");
    pendentes[0].rejeitar(new Error("rede"));
    await fim();
    assert.deepEqual(eventos.at(-1), ["op-1", { status: "erro", mensagem: "erro: rede" }]);
    c.carregar("op-1");
    pendentes[1].resolver([V01, V04]);
    await fim();
    assert.deepEqual(eventos.at(-1), ["op-1", { status: "pronto", vagas: [V01, V04] }]);
    assert.equal(pendentes.length, 2);
  });

  test("trocar de operação cancela a consulta anterior e descarta a resposta tardia", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.carregar("op-1");
    c.carregar("op-2");
    assert.equal(pendentes[0].signal.aborted, true);
    assert.equal(pendentes[1].signal.aborted, false);
    pendentes[1].resolver([V02]);
    pendentes[0].resolver([V01]); // chega depois e é da operação antiga
    await fim();
    const prontos = eventos.filter(([, e]) => e.status === "pronto");
    assert.deepEqual(prontos, [["op-2", { status: "pronto", vagas: [V02] }]]);
  });

  test("falha da consulta antiga não vira erro da nova", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.carregar("op-1");
    c.carregar("op-2");
    pendentes[0].rejeitar(new Error("abortada"));
    pendentes[1].resolver([V01]);
    await fim();
    assert.equal(eventos.some(([, e]) => e.status === "erro"), false);
  });

  test("cancelar (formulário fechado) aborta e não entrega mais nada", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.carregar("op-1");
    c.cancelar();
    assert.equal(pendentes[0].signal.aborted, true);
    pendentes[0].resolver([V01]);
    await fim();
    assert.deepEqual(eventos, [["op-1", { status: "carregando" }]]);
  });

  test("silencioso não volta a 'carregando' e troca as vagas pelas novas", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.carregar("op-1");
    pendentes[0].resolver([V01, V02]);
    await fim();
    c.carregar("op-1", { silencioso: true });
    pendentes[1].resolver([V01, vaga("V-02", "Ocupada")]);
    await fim();
    assert.deepEqual(eventos.map(([, e]) => e.status), ["carregando", "pronto", "pronto"]);
    assert.equal((eventos.at(-1)![1] as { vagas: OpcaoVaga[] }).vagas[1].disponivel, false);
  });

  test("falha numa releitura silenciosa mantém o que está na tela", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.carregar("op-1");
    pendentes[0].resolver([V01]);
    await fim();
    c.carregar("op-1", { silencioso: true });
    pendentes[1].rejeitar(new Error("rede"));
    await fim();
    assert.deepEqual(eventos.map(([, e]) => e.status), ["carregando", "pronto"]);
  });

  test("atualizar só relê depois de mostrar a lista, sem 'carregando'", async () => {
    const { c, pendentes, eventos, fim } = montar();
    c.atualizar(); // nada carregado ainda
    c.carregar("op-1");
    c.atualizar(); // ainda carregando: não duplica a consulta
    assert.equal(pendentes.length, 1);
    pendentes[0].resolver([V01]);
    await fim();
    c.atualizar();
    assert.equal(pendentes.length, 2);
    pendentes[1].resolver([V01]);
    await fim();
    assert.equal(eventos.filter(([, e]) => e.status === "carregando").length, 1);
  });

  test("atualizar não relê depois de cancelar nem em estado de erro", async () => {
    const { c, pendentes, fim } = montar();
    c.carregar("op-1");
    pendentes[0].rejeitar(new Error("x"));
    await fim();
    c.atualizar();
    assert.equal(pendentes.length, 1);
    c.cancelar();
    c.atualizar();
    assert.equal(pendentes.length, 1);
  });
});
