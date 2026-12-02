import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { recursos } from "@/testes/fabrica";
import type { CapacidadeResposta } from "@/api/contrato";
import {
  candidatosDoGrupo,
  contagemDoGrupo,
  descreverContagem,
  escolhaVigente,
  grupoFeminino,
  validarQuantidade,
} from "./capacidade";

const c = (total: number, livres: number, ocupados: number, em_manutencao: number, interditados = 0) => ({ total, livres, ocupados, em_manutencao, interditados });
const capacidade: CapacidadeResposta = {
  vagas: c(3, 1, 1, 1),
  docas: c(2, 1, 1, 0),
  empilhadeiras: c(1, 0, 1, 0),
  guindastes: c(0, 0, 0, 0),
  outros_equipamentos: c(1, 1, 0, 0),
  limites: { maximo_por_pedido: 50, maximo_ativos_por_tipo: 200 },
};

describe("capacidade · contagem", () => {
  it("escolhe a contagem do grupo, incluindo equipamentos sem categoria", () => {
    assert.equal(contagemDoGrupo(capacidade, "vagas").total, 3);
    assert.equal(contagemDoGrupo(capacidade, "empilhadeiras").ocupados, 1);
    assert.equal(contagemDoGrupo(capacidade, "outros").total, 1);
  });

  it("descreve a situação com concordância de gênero e sempre em texto", () => {
    assert.equal(descreverContagem(capacidade.vagas, true), "1 livre · 1 ocupada · 1 em manutenção");
    assert.equal(descreverContagem(c(5, 3, 2, 0), true), "3 livres · 2 ocupadas · 0 em manutenção");
    assert.equal(descreverContagem(c(5, 3, 2, 0), false), "3 livres · 2 ocupados · 0 em manutenção");
    assert.equal(grupoFeminino("vagas"), true);
    assert.equal(grupoFeminino("guindastes"), false);
  });
});

describe("capacidade · recursos interditados", () => {
  it("mostra os interditados à parte, só quando existem, e a soma fecha com o total", () => {
    const vagas = c(6, 2, 1, 1, 2);
    assert.equal(vagas.livres + vagas.ocupados + vagas.em_manutencao + vagas.interditados, vagas.total);
    assert.equal(descreverContagem(vagas, true), "2 livres · 1 ocupada · 1 em manutenção · 2 interditadas");
    assert.equal(descreverContagem(c(4, 2, 1, 0, 1), true), "2 livres · 1 ocupada · 0 em manutenção · 1 interditada");
    assert.equal(descreverContagem(c(4, 2, 1, 0, 1), false), "2 livres · 1 ocupado · 0 em manutenção · 1 interditado");
  });

  it("não menciona interdição quando não há recurso interditado", () => {
    assert.doesNotMatch(descreverContagem(c(3, 3, 0, 0), true), /interditad/);
  });
});

describe("capacidade · escolha depois da atualização da lista (409)", () => {
  it("mantém a escolha enquanto o recurso continua livre na lista relida", () => {
    const livre = candidatosDoGrupo(recursos(), "vagas")[0];
    assert.equal(livre.bloqueio, null);
    assert.equal(escolhaVigente(candidatosDoGrupo(recursos(), "vagas"), livre.id)?.id, livre.id);
  });

  it("descarta a escolha quando o recurso ficou ocupado ou em manutenção desde a leitura", () => {
    const antes = candidatosDoGrupo(recursos(), "vagas");
    const escolhido = antes.find((x) => !x.bloqueio)!;
    // o servidor recusou (409): a releitura traz o mesmo recurso agora ocupado
    const r = recursos();
    r.vagas = r.vagas.map((v) => (v.id === escolhido.id ? { ...v, estado: "OCUPADO", operacao_id: "op-9" } : v));
    const depois = candidatosDoGrupo(r, "vagas");
    assert.ok(depois.find((x) => x.id === escolhido.id)?.bloqueio, "o recurso passou a ter bloqueio");
    assert.equal(escolhaVigente(depois, escolhido.id), null);
  });

  it("descarta a escolha quando a área do recurso foi interditada", () => {
    const antes = candidatosDoGrupo(recursos(), "vagas");
    const escolhido = antes.find((x) => !x.bloqueio)!;
    const r = recursos();
    r.areas = r.areas.map((a) => ({ ...a, interditada: true, motivo_interdicao: "Piso" }));
    assert.equal(escolhaVigente(candidatosDoGrupo(r, "vagas"), escolhido.id), null);
  });

  it("descarta a escolha de um recurso que já saiu da lista (desativado) e sem escolha devolve null", () => {
    const antes = candidatosDoGrupo(recursos(), "vagas");
    const escolhido = antes.find((x) => !x.bloqueio)!;
    const r = recursos();
    r.vagas = r.vagas.filter((v) => v.id !== escolhido.id);
    assert.equal(escolhaVigente(candidatosDoGrupo(r, "vagas"), escolhido.id), null);
    assert.equal(escolhaVigente(antes, null), null);
  });
});

describe("capacidade · candidatos à desativação", () => {
  it("lista os livres primeiro e explica por que os demais não podem ser escolhidos", () => {
    const lista = candidatosDoGrupo(recursos(), "vagas");
    assert.deepEqual(lista.map((x) => x.rotulo), ["Vaga V01", "Vaga V02", "Vaga V10"]);
    assert.equal(lista[0].bloqueio, null);
    assert.match(lista[1].bloqueio ?? "", /Em uso por uma operação/);
    assert.match(lista[2].bloqueio ?? "", /Em manutenção/);
  });

  it("bloqueia recurso de área interditada", () => {
    const r = recursos();
    r.areas = r.areas.map((a) => (a.id === "area-1" ? { ...a, interditada: true, motivo_interdicao: "Piso" } : a));
    const [livre] = candidatosDoGrupo(r, "vagas");
    assert.match(livre.bloqueio ?? "", /Área interditada/);
  });

  it("separa equipamentos por categoria e deixa os sem categoria em 'outros'", () => {
    const r = recursos();
    assert.deepEqual(candidatosDoGrupo(r, "empilhadeiras").map((x) => x.rotulo), ["EQ-01"]);
    assert.deepEqual(candidatosDoGrupo(r, "outros").map((x) => x.rotulo), ["EQ-02"]);
    assert.deepEqual(candidatosDoGrupo(r, "guindastes"), []);
  });
});

describe("capacidade · quantidade", () => {
  it("aceita só inteiro dentro do limite informado pelo servidor", () => {
    assert.deepEqual(validarQuantidade(" 3 ", 50), { valor: 3 });
    assert.deepEqual(validarQuantidade("50", 50), { valor: 50 });
    for (const ruim of ["", "0", "51", "-1", "2,5", "2.5", "dois", "1e2"]) {
      assert.ok("erro" in validarQuantidade(ruim, 50), `deveria recusar ${JSON.stringify(ruim)}`);
    }
  });
});
