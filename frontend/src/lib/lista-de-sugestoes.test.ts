import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { filtrarSugestoes, paraBusca, reagirATecla, sugestoesVisiveis } from "./lista-de-sugestoes";

const NOMES = ["Rota Sul", "Transportadora Ágil", "Beta Cargas", "SUL Express"];

describe("filtro local", () => {
  test("campo vazio mostra todas, na ordem recebida", () => {
    assert.deepEqual(filtrarSugestoes(NOMES, ""), NOMES);
    assert.deepEqual(filtrarSugestoes(NOMES, "   "), NOMES);
  });

  test("correspondência parcial pelo conteúdo, em qualquer posição do nome", () => {
    assert.deepEqual(filtrarSugestoes(NOMES, "sul"), ["Rota Sul", "SUL Express"]);
    assert.deepEqual(filtrarSugestoes(NOMES, "carg"), ["Beta Cargas"]);
    assert.deepEqual(filtrarSugestoes(NOMES, "ta s"), ["Rota Sul"]);
  });

  test("não diferencia maiúsculas de minúsculas", () => {
    assert.deepEqual(filtrarSugestoes(NOMES, "ROTA"), ["Rota Sul"]);
    assert.deepEqual(filtrarSugestoes(NOMES, "express"), ["SUL Express"]);
  });

  test("não diferencia acentos, em nenhum dos lados", () => {
    assert.deepEqual(filtrarSugestoes(NOMES, "agil"), ["Transportadora Ágil"]);
    assert.deepEqual(filtrarSugestoes(NOMES, "ÁGIL"), ["Transportadora Ágil"]);
    assert.deepEqual(filtrarSugestoes(["Logística São José"], "sao jose"), ["Logística São José"]);
    assert.deepEqual(filtrarSugestoes(["Logistica Sao Jose"], "logística"), ["Logistica Sao Jose"]);
  });

  test("espaços repetidos ou nas pontas não atrapalham", () => {
    assert.deepEqual(filtrarSugestoes(NOMES, "  rota   sul "), ["Rota Sul"]);
  });

  test("nenhuma correspondência: lista vazia, e o texto digitado não é tocado", () => {
    assert.deepEqual(filtrarSugestoes(NOMES, "zzz"), []);
    assert.equal(paraBusca("  Ágil  Sul "), "agil sul");
  });
});

describe("o que a lista mostra", () => {
  test("campo vazio: as sugestões (até as 5 recebidas)", () => {
    assert.deepEqual(sugestoesVisiveis(NOMES, ""), NOMES);
  });

  test("sem sugestões (motorista sem histórico): nada", () => {
    assert.deepEqual(sugestoesVisiveis([], ""), []);
    assert.deepEqual(sugestoesVisiveis([], "qualquer"), []);
  });

  test("sem correspondência: a lista some (a transportadora nova segue livre)", () => {
    assert.deepEqual(sugestoesVisiveis(NOMES, "Transportes Nova Ltda"), []);
  });

  test("texto igual à única sugestão que sobra: some, não há o que completar", () => {
    assert.deepEqual(sugestoesVisiveis(NOMES, "Beta Cargas"), []);
    assert.deepEqual(sugestoesVisiveis(NOMES, "beta  cargas"), []);
    assert.deepEqual(sugestoesVisiveis(["Rota Sul"], "ROTA SUL"), []);
  });

  test("texto igual a uma sugestão mas que casa com outras: continua oferecendo", () => {
    assert.deepEqual(sugestoesVisiveis(["Rota", "Rota Sul"], "Rota"), ["Rota", "Rota Sul"]);
  });

  test("texto parcial de uma única sugestão: ainda oferece a sugestão", () => {
    assert.deepEqual(sugestoesVisiveis(NOMES, "beta"), ["Beta Cargas"]);
  });
});

describe("teclado", () => {
  const aberta = { aberta: true, total: 3, destaque: null as number | null };

  test("↓ destaca a primeira, depois a seguinte, e volta ao início (circular)", () => {
    let r = reagirATecla("ArrowDown", aberta);
    assert.equal(r.destaque, 0);
    assert.equal(r.impedirPadrao, true);
    r = reagirATecla("ArrowDown", { ...aberta, destaque: 0 });
    assert.equal(r.destaque, 1);
    r = reagirATecla("ArrowDown", { ...aberta, destaque: 2 });
    assert.equal(r.destaque, 0);
  });

  test("↑ destaca a última, depois a anterior, e volta ao fim (circular)", () => {
    assert.equal(reagirATecla("ArrowUp", aberta).destaque, 2);
    assert.equal(reagirATecla("ArrowUp", { ...aberta, destaque: 2 }).destaque, 1);
    assert.equal(reagirATecla("ArrowUp", { ...aberta, destaque: 0 }).destaque, 2);
    assert.equal(reagirATecla("ArrowUp", aberta).impedirPadrao, true);
  });

  test("Enter com opção destacada seleciona essa opção, fecha e não envia o formulário", () => {
    const r = reagirATecla("Enter", { ...aberta, destaque: 1 });
    assert.equal(r.selecionar, 1);
    assert.equal(r.fechar, true);
    assert.equal(r.impedirPadrao, true);
  });

  test("Enter SEM destaque não faz nada aqui: o formulário segue o comportamento normal", () => {
    const r = reagirATecla("Enter", aberta);
    assert.equal(r.selecionar, null);
    assert.equal(r.impedirPadrao, false);
    assert.equal(r.fechar, false);
  });

  test("Enter com a lista fechada nunca seleciona, mesmo com destaque antigo", () => {
    const r = reagirATecla("Enter", { aberta: false, total: 3, destaque: 1 });
    assert.equal(r.selecionar, null);
    assert.equal(r.impedirPadrao, false);
  });

  test("Esc fecha a lista sem selecionar e NÃO sobe para o painel", () => {
    const r = reagirATecla("Escape", { ...aberta, destaque: 1 });
    assert.equal(r.fechar, true);
    assert.equal(r.selecionar, null);
    assert.equal(r.destaque, null);
    assert.equal(r.pararPropagacao, true);
    assert.equal(r.impedirPadrao, true);
  });

  test("Esc com a lista já fechada não é tratado (o painel decide)", () => {
    const r = reagirATecla("Escape", { aberta: false, total: 3, destaque: null });
    assert.equal(r.pararPropagacao, false);
    assert.equal(r.impedirPadrao, false);
    assert.equal(r.fechar, false);
  });

  test("Tab fecha sem selecionar, mesmo com opção destacada, e deixa o foco seguir", () => {
    const r = reagirATecla("Tab", { ...aberta, destaque: 1 });
    assert.equal(r.fechar, true);
    assert.equal(r.selecionar, null);
    assert.equal(r.impedirPadrao, false);
    assert.equal(r.pararPropagacao, false);
  });

  test("↓ com a lista fechada por Esc (e ainda com opções) a reabre no primeiro item", () => {
    const r = reagirATecla("ArrowDown", { aberta: false, total: 3, destaque: null });
    assert.equal(r.abrir, true);
    assert.equal(r.destaque, 0);
  });

  test("sem opções visíveis, as setas não fazem nada e o texto fica livre", () => {
    const vazia = { aberta: false, total: 0, destaque: null as number | null };
    for (const tecla of ["ArrowDown", "ArrowUp", "Enter", "Escape", "Tab"]) {
      const r = reagirATecla(tecla, vazia);
      assert.equal(r.impedirPadrao, false, tecla);
      assert.equal(r.selecionar, null, tecla);
      assert.equal(r.abrir, false, tecla);
    }
  });

  test("letras, Backspace, Home, End e ←/→ ficam com o campo de texto", () => {
    for (const tecla of ["a", "Backspace", "Delete", "Home", "End", "ArrowLeft", "ArrowRight", " "]) {
      const r = reagirATecla(tecla, { ...aberta, destaque: 1 });
      assert.equal(r.impedirPadrao, false, tecla);
      assert.equal(r.fechar, false, tecla);
      assert.equal(r.selecionar, null, tecla);
    }
  });
});
