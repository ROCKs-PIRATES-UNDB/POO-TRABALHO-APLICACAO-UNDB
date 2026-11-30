import assert from "node:assert/strict";
import { describe, test } from "node:test";
import type { DescricoesDeCargaResposta } from "@/api/contrato";
import { sugestoesVisiveis } from "./lista-de-sugestoes";
import { CarregadorDeDescricoes, MAXIMO_DE_SUGESTOES, sugestoesDeDescricao } from "./descricoes-de-carga";

const historico = [
  "Paletes de bebidas",
  "Soja a granel",
  "Café em grãos",
  "Milho",
  "Cimento ensacado",
  "Contêineres refrigerados",
  "Fertilizante",
];

describe("sugestoesDeDescricao", () => {
  test("campo vazio mostra as mais relevantes (as primeiras do servidor), no máximo 5", () => {
    assert.equal(MAXIMO_DE_SUGESTOES, 5);
    assert.deepEqual(sugestoesDeDescricao(historico, ""), historico.slice(0, 5));
    assert.deepEqual(sugestoesDeDescricao(historico, "   "), historico.slice(0, 5));
  });

  test("filtra por trecho, ignorando caixa e acentos, preservando a ordem do servidor", () => {
    assert.deepEqual(sugestoesDeDescricao(historico, "CAFE"), ["Café em grãos"]);
    assert.deepEqual(sugestoesDeDescricao(historico, "conte"), ["Contêineres refrigerados"]);
    assert.deepEqual(sugestoesDeDescricao(historico, "gra"), ["Soja a granel", "Café em grãos"]);
  });

  test("sem correspondência devolve vazio (o campo oculta a lista)", () => {
    assert.deepEqual(sugestoesDeDescricao(historico, "xyz"), []);
  });

  test("corta em 5 depois de filtrar", () => {
    const muitas = Array.from({ length: 12 }, (_, i) => `Carga ${i}`);
    assert.deepEqual(sugestoesDeDescricao(muitas, "carga"), muitas.slice(0, 5));
    assert.deepEqual(sugestoesDeDescricao(muitas, "carga 1"), ["Carga 1", "Carga 10", "Carga 11"]);
  });

  test("sem histórico não sugere nada", () => {
    assert.deepEqual(sugestoesDeDescricao([], ""), []);
    assert.deepEqual(sugestoesDeDescricao([], "milho"), []);
  });

  test("o corte é compatível com o filtro do campo (idempotente): o que o campo mostra é o mesmo", () => {
    for (const texto of ["", "a", "ca", "milho", "xyz", "Cimento ensacado"]) {
      const cortadas = sugestoesDeDescricao(historico, texto);
      assert.deepEqual(sugestoesVisiveis(cortadas, texto), sugestoesVisiveis(historico, texto).slice(0, 5));
    }
  });

  test("texto idêntico a uma única sugestão: nada a completar (herdado do campo)", () => {
    assert.deepEqual(sugestoesVisiveis(sugestoesDeDescricao(historico, "milho"), "milho"), []);
  });

  test("texto inédito não é alterado nem exige escolha", () => {
    const texto = "Carga totalmente nova";
    assert.deepEqual(sugestoesDeDescricao(historico, texto), []);
  });
});

const resposta = (...descricoes: string[]): DescricoesDeCargaResposta => ({ descricoes });

function pendente() {
  let resolver!: (r: DescricoesDeCargaResposta) => void;
  let rejeitar!: (e: unknown) => void;
  const promessa = new Promise<DescricoesDeCargaResposta>((res, rej) => {
    resolver = res;
    rejeitar = rej;
  });
  return { promessa, resolver, rejeitar };
}
const assentar = () => new Promise<void>((r) => setImmediate(r));

function montar(respostas: Array<ReturnType<typeof pendente>>) {
  const sinais: AbortSignal[] = [];
  const concluidos: string[][] = [];
  const carregador = new CarregadorDeDescricoes(
    (signal) => {
      sinais.push(signal);
      const p = respostas[sinais.length - 1];
      assert.ok(p, "consulta inesperada");
      return p.promessa;
    },
    (d) => concluidos.push(d),
  );
  return { carregador, sinais, concluidos };
}

describe("CarregadorDeDescricoes", () => {
  test("carrega uma vez e entrega as descrições", async () => {
    const a = pendente();
    const { carregador, sinais, concluidos } = montar([a]);
    carregador.iniciar();
    carregador.iniciar(); // não repete a consulta em andamento
    a.resolver(resposta("Soja", "Milho"));
    await assentar();
    carregador.iniciar(); // nem a concluída
    assert.equal(sinais.length, 1);
    assert.deepEqual(concluidos, [["Soja", "Milho"]]);
  });

  test("cancelar aborta a consulta e descarta a resposta tardia", async () => {
    const a = pendente();
    const { carregador, sinais, concluidos } = montar([a]);
    carregador.iniciar();
    carregador.cancelar();
    assert.equal(sinais[0].aborted, true);
    a.resolver(resposta("Soja"));
    await assentar();
    assert.deepEqual(concluidos, []);
  });

  test("falha é silenciosa, não entrega nada e permite nova tentativa", async () => {
    const a = pendente();
    const b = pendente();
    const { carregador, sinais, concluidos } = montar([a, b]);
    carregador.iniciar();
    a.rejeitar(new Error("rede"));
    await assentar();
    assert.deepEqual(concluidos, []);
    carregador.iniciar();
    assert.equal(sinais.length, 2);
    b.resolver(resposta("Milho"));
    await assentar();
    assert.deepEqual(concluidos, [["Milho"]]);
  });

  test("falha de uma consulta já cancelada não reabre a vigente", async () => {
    const a = pendente();
    const b = pendente();
    const { carregador, sinais, concluidos } = montar([a, b]);
    carregador.iniciar();
    carregador.cancelar();
    carregador.iniciar();
    a.rejeitar(new Error("abortada"));
    await assentar();
    carregador.iniciar(); // a vigente continua em andamento: não duplica
    assert.equal(sinais.length, 2);
    b.resolver(resposta("Soja"));
    await assentar();
    assert.deepEqual(concluidos, [["Soja"]]);
  });

  test("lista vazia do servidor é um resultado válido", async () => {
    const a = pendente();
    const { carregador, concluidos } = montar([a]);
    carregador.iniciar();
    a.resolver(resposta());
    await assentar();
    assert.deepEqual(concluidos, [[]]);
  });
});
