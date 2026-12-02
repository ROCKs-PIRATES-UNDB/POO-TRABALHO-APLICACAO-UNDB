import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { EstadoDasOpcoes } from "@/lib/opcoes-de-entrada";
import { vagaMarcada } from "@/lib/opcoes-de-entrada";
import type { OpcaoVaga } from "@/types/terminal-proposto";
import { CampoDeVaga } from "./campo-de-vaga";

const v = (codigo: string, motivo: string | null = null, area = "Pátio A"): OpcaoVaga => ({
  vaga_id: `id-${codigo}`,
  codigo,
  area,
  disponivel: motivo === null,
  motivo,
});

function html(estado: EstadoDasOpcoes, escolhida = "") {
  const vagas = estado.status === "pronto" ? estado.vagas : [];
  return renderToStaticMarkup(
    createElement(CampoDeVaga, {
      estado,
      vagaId: vagaMarcada(vagas, escolhida),
      aoEscolher: () => {},
      aoTentarNovamente: () => {},
    }),
  );
}

/** A vaga na lista: a tag do `<input>` radio (estado) e o texto do rótulo que o envolve. */
const vaga = (marcacao: string, codigo: string) => {
  const rotulo = [...marcacao.matchAll(/<label[^>]*>(.*?)<\/label>/g)].find((m) => m[1].includes(`value="id-${codigo}"`));
  assert.ok(rotulo, `vaga ${codigo} não encontrada`);
  return {
    entrada: rotulo[1].match(/<input[^>]*>/)![0],
    texto: rotulo[1].replace(/<input[^>]*>/, "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim(),
  };
};
const desabilitada = (m: string, c: string) => /\sdisabled=""/.test(vaga(m, c).entrada);
const marcada = (m: string, c: string) => /\schecked=""/.test(vaga(m, c).entrada);

describe("CampoDeVaga · pronto", () => {
  const estado: EstadoDasOpcoes = {
    status: "pronto",
    vagas: [v("V-01"), v("V-02"), v("V-04", "Área sem refrigeração", "Câmara fria"), v("V-05", "Ocupada", "Câmara fria"), v("V-06", "Área interditada", "Pátio B")],
  };

  test("todas as vagas aparecem: compatíveis habilitadas, indisponíveis desabilitadas e com o motivo escrito", () => {
    const h = html(estado);
    assert.equal((h.match(/type="radio"/g) ?? []).length, 5);
    assert.equal(desabilitada(h, "V-01"), false);
    assert.equal(desabilitada(h, "V-02"), false);
    for (const [cod, motivo] of [
      ["V-04", "Indisponível: Área sem refrigeração"],
      ["V-05", "Indisponível: Ocupada"],
      ["V-06", "Indisponível: Área interditada"],
    ]) {
      assert.equal(desabilitada(h, cod), true, cod);
      assert.ok(vaga(h, cod).texto.includes(motivo), motivo);
      assert.ok(vaga(h, cod).texto.endsWith("Indisponível"), "situação também em texto");
    }
    assert.equal(vaga(h, "V-01").texto, "V-01 Pátio A Compatível");
  });

  test("a primeira compatível vem marcada e o aviso de 'nenhuma vaga' não aparece", () => {
    const h = html(estado);
    assert.equal(marcada(h, "V-01"), true);
    assert.equal(marcada(h, "V-02"), false);
    assert.equal(marcada(h, "V-04"), false);
    assert.equal(h.includes("Nenhuma vaga compatível"), false);
    assert.ok(h.includes("2 vagas compatíveis de 5."));
  });

  test("a escolha da pessoa se mantém enquanto serve", () => {
    assert.equal(marcada(html(estado, "id-V-02"), "V-02"), true);
  });

  test("escolha que virou incompatível não fica marcada", () => {
    const h = html(estado, "id-V-04");
    assert.equal(marcada(h, "V-04"), false);
    assert.equal(marcada(h, "V-01"), true);
  });

  test("grupo com legenda 'Vaga no pátio' (fieldset)", () => {
    assert.match(html(estado), /<fieldset[^>]*>\s*<legend[^>]*>Vaga no pátio<\/legend>/);
  });
});

describe("CampoDeVaga · nenhuma vaga compatível", () => {
  const estado: EstadoDasOpcoes = {
    status: "pronto",
    vagas: [v("V-01", "Área sem refrigeração"), v("V-02", "Ocupada")],
  };

  test("mostra as vagas com seus motivos, todas desabilitadas, e a mensagem", () => {
    const h = html(estado);
    for (const cod of ["V-01", "V-02"]) assert.equal(desabilitada(h, cod), true);
    assert.ok(h.includes("Indisponível: Área sem refrigeração") && h.includes("Indisponível: Ocupada"));
    assert.ok(h.includes("Nenhuma vaga compatível disponível no momento."));
    assert.match(h, /role="status"/);
  });

  test("nada marcado", () => {
    const h = html(estado);
    assert.equal(marcada(h, "V-01") || marcada(h, "V-02"), false);
  });
});

describe("CampoDeVaga · carregando e erro", () => {
  test("carregando: aviso, sem lista (nada de opções antigas)", () => {
    const h = html({ status: "carregando" });
    assert.ok(h.includes("Consultando as vagas compatíveis com a carga"));
    assert.equal(h.includes("<input"), false);
    assert.match(h, /role="status"/);
  });

  test("erro: mensagem e 'Tentar novamente', sem lista e sem vagas liberadas", () => {
    const h = html({ status: "erro", mensagem: "Não foi possível consultar as vagas." });
    assert.ok(h.includes("Não foi possível consultar as vagas."));
    assert.ok(h.includes("Tentar novamente"));
    assert.equal(h.includes("<input"), false);
    assert.match(h, /role="alert"/);
  });
});
