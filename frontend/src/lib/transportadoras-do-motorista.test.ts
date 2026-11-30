import assert from "node:assert/strict";
import { describe, test } from "node:test";
import type { TransportadorasDoMotoristaResposta } from "@/api/contrato";
import {
  CarregadorDeTransportadoras,
  motoristaIdDaPlaca,
  nomesDoMotorista,
  type SugestoesDoMotorista,
} from "./transportadoras-do-motorista";

const resposta = (...nomes: string[]): TransportadorasDoMotoristaResposta => ({
  transportadoras: nomes.map((nome, i) => ({ id: `t-${i}`, nome, ocorrencias: nomes.length - i })),
});

function pendente() {
  let resolver!: (r: TransportadorasDoMotoristaResposta) => void;
  let rejeitar!: (e: unknown) => void;
  const promessa = new Promise<TransportadorasDoMotoristaResposta>((res, rej) => {
    resolver = res;
    rejeitar = rej;
  });
  return { promessa, resolver, rejeitar };
}

/** Deixa as promessas já resolvidas entregarem seus resultados. */
const assentar = () => new Promise<void>((r) => setImmediate(r));

function montar(respostas: Array<ReturnType<typeof pendente>>) {
  const chamadas: Array<{ motoristaId: string; signal: AbortSignal }> = [];
  const concluidos: SugestoesDoMotorista[] = [];
  const carregador = new CarregadorDeTransportadoras(
    (motoristaId, signal) => {
      chamadas.push({ motoristaId, signal });
      const p = respostas[chamadas.length - 1];
      assert.ok(p, "consulta inesperada");
      return p.promessa;
    },
    (s) => concluidos.push(s),
  );
  return { carregador, chamadas, concluidos };
}

describe("sugestões vinculadas ao motorista", () => {
  const maria: SugestoesDoMotorista = { motoristaId: "m-1", nomes: ["Rota Sul", "Beta"] };

  test("valem para o motorista que as originou", () => {
    assert.deepEqual(nomesDoMotorista(maria, "m-1"), ["Rota Sul", "Beta"]);
  });

  test("não valem para outro motorista, nem sem motorista, nem sem sugestões", () => {
    assert.deepEqual(nomesDoMotorista(maria, "m-2"), []);
    assert.deepEqual(nomesDoMotorista(maria, null), []);
    assert.deepEqual(nomesDoMotorista(null, "m-1"), []);
  });
});

describe("motorista conhecido pela placa", () => {
  const conhecido = { motorista: { id: "m-1", documento: "123.456.789-09" } };

  test("o id vem do caminhão quando o documento do formulário é o dele (qualquer grafia)", () => {
    assert.equal(motoristaIdDaPlaca(conhecido, "12345678909"), "m-1");
    assert.equal(motoristaIdDaPlaca(conhecido, "123.456.789-09"), "m-1");
    assert.equal(motoristaIdDaPlaca({ motorista: { id: "m-3", documento: "ab123" } }, "AB-123"), "m-3");
  });

  test("documento diferente no formulário: o motorista da placa não é o do formulário", () => {
    assert.equal(motoristaIdDaPlaca(conhecido, "99999999999"), null);
  });

  test("documento vazio, ou sem caminhão conhecido: nenhum motorista", () => {
    assert.equal(motoristaIdDaPlaca(conhecido, ""), null);
    assert.equal(motoristaIdDaPlaca(conhecido, " - . "), null);
    assert.equal(motoristaIdDaPlaca(null, "12345678909"), null);
  });
});

describe("carregamento por motorista", () => {
  test("carrega pelo id do motorista e entrega os nomes, vinculados a ele", async () => {
    const r = pendente();
    const { carregador, chamadas, concluidos } = montar([r]);
    carregador.carregar("m-1");
    assert.equal(chamadas.length, 1);
    assert.equal(chamadas[0].motoristaId, "m-1");
    r.resolver(resposta("Rota Sul", "Beta Cargas"));
    await assentar();
    assert.deepEqual(concluidos, [{ motoristaId: "m-1", nomes: ["Rota Sul", "Beta Cargas"] }]);
  });

  test("motorista sem histórico: entrega lista vazia (sem dropdown, sem erro)", async () => {
    const r = pendente();
    const { carregador, concluidos } = montar([r]);
    carregador.carregar("m-1");
    r.resolver(resposta());
    await assentar();
    assert.deepEqual(concluidos, [{ motoristaId: "m-1", nomes: [] }]);
  });

  test("o mesmo motorista não repete a consulta (em andamento ou já carregado)", async () => {
    const r = pendente();
    const { carregador, chamadas } = montar([r]);
    carregador.carregar("m-1");
    carregador.carregar("m-1"); // placa e documento apontando para o mesmo motorista
    r.resolver(resposta("A"));
    await assentar();
    carregador.carregar("m-1");
    assert.equal(chamadas.length, 1);
  });

  test("motorista novo aborta a consulta anterior e descarta a resposta atrasada", async () => {
    const velha = pendente();
    const nova = pendente();
    const { carregador, chamadas, concluidos } = montar([velha, nova]);
    carregador.carregar("m-1");
    carregador.carregar("m-2");
    assert.equal(chamadas[0].signal.aborted, true);
    assert.equal(chamadas[1].signal.aborted, false);
    nova.resolver(resposta("Do Joao"));
    await assentar();
    velha.resolver(resposta("Da Maria")); // chega depois, fora de ordem
    await assentar();
    assert.deepEqual(concluidos, [{ motoristaId: "m-2", nomes: ["Do Joao"] }]);
  });

  test("resposta atrasada que chega ANTES da nova também não vale", async () => {
    const velha = pendente();
    const nova = pendente();
    const { carregador, concluidos } = montar([velha, nova]);
    carregador.carregar("m-1");
    carregador.carregar("m-2");
    velha.resolver(resposta("Da Maria"));
    await assentar();
    assert.deepEqual(concluidos, []);
    nova.resolver(resposta("Do Joao"));
    await assentar();
    assert.deepEqual(concluidos, [{ motoristaId: "m-2", nomes: ["Do Joao"] }]);
  });

  test("invalidar (documento alterado) aborta e descarta o que estava a caminho", async () => {
    const r = pendente();
    const { carregador, chamadas, concluidos } = montar([r]);
    carregador.carregar("m-1");
    carregador.invalidar();
    assert.equal(chamadas[0].signal.aborted, true);
    r.resolver(resposta("Da Maria"));
    await assentar();
    assert.deepEqual(concluidos, []);
  });

  test("depois de invalidar, o mesmo motorista pode ser carregado de novo", async () => {
    const a = pendente();
    const b = pendente();
    const { carregador, chamadas, concluidos } = montar([a, b]);
    carregador.carregar("m-1");
    carregador.invalidar();
    carregador.carregar("m-1");
    assert.equal(chamadas.length, 2);
    a.resolver(resposta("Antiga"));
    b.resolver(resposta("Atual"));
    await assentar();
    assert.deepEqual(concluidos, [{ motoristaId: "m-1", nomes: ["Atual"] }]);
  });

  test("falha não entrega nada, não lança e libera nova tentativa", async () => {
    const falha = pendente();
    const ok = pendente();
    const { carregador, chamadas, concluidos } = montar([falha, ok]);
    carregador.carregar("m-1");
    falha.rejeitar(new Error("rede"));
    await assentar();
    assert.deepEqual(concluidos, []);
    carregador.carregar("m-1");
    assert.equal(chamadas.length, 2);
    ok.resolver(resposta("Rota Sul"));
    await assentar();
    assert.deepEqual(concluidos, [{ motoristaId: "m-1", nomes: ["Rota Sul"] }]);
  });

  test("falha atrasada de um motorista antigo não derruba o carregamento do atual", async () => {
    const velha = pendente();
    const nova = pendente();
    const { carregador, chamadas, concluidos } = montar([velha, nova]);
    carregador.carregar("m-1");
    carregador.carregar("m-2");
    velha.rejeitar(new Error("abortada"));
    await assentar();
    carregador.carregar("m-2"); // ainda em andamento: não repete
    assert.equal(chamadas.length, 2);
    nova.resolver(resposta("Do Joao"));
    await assentar();
    assert.deepEqual(concluidos, [{ motoristaId: "m-2", nomes: ["Do Joao"] }]);
  });
});
