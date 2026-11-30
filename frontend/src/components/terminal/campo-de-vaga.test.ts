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

const opcao = (marcacao: string, codigo: string) => {
  const m = marcacao.match(new RegExp(`<option[^>]*value="id-${codigo}"[^>]*>[^<]*</option>`));
  assert.ok(m, `opção ${codigo} não encontrada`);
  return m[0];
};

describe("CampoDeVaga · pronto", () => {
  const estado: EstadoDasOpcoes = {
    status: "pronto",
    vagas: [v("V-01"), v("V-02"), v("V-04", "Área sem refrigeração", "Câmara fria"), v("V-05", "Ocupada", "Câmara fria"), v("V-06", "Área interditada", "Pátio B")],
  };

  test("compatíveis habilitadas, incompatíveis desabilitadas com o motivo no texto", () => {
    const h = html(estado);
    assert.doesNotMatch(opcao(h, "V-01"), /disabled/);
    assert.doesNotMatch(opcao(h, "V-02"), /disabled/);
    for (const [cod, texto] of [
      ["V-04", "V-04 · Área sem refrigeração"],
      ["V-05", "V-05 · Ocupada"],
      ["V-06", "V-06 · Área interditada"],
    ]) {
      assert.match(opcao(h, cod), /disabled/);
      assert.ok(opcao(h, cod).includes(texto), texto);
    }
    assert.ok(opcao(h, "V-01").includes("V-01 · Pátio A"));
  });

  test("a primeira compatível vem marcada e a lista não tem opção neutra", () => {
    const h = html(estado);
    assert.match(opcao(h, "V-01"), /selected/);
    assert.doesNotMatch(opcao(h, "V-04"), /selected/);
    assert.equal(h.includes("Nenhuma vaga compatível"), false);
    assert.ok(h.includes("2 vagas compatíveis de 5."));
  });

  test("a escolha da pessoa se mantém enquanto serve", () => {
    assert.match(opcao(html(estado, "id-V-02"), "V-02"), /selected/);
  });

  test("escolha que virou incompatível não fica marcada", () => {
    const h = html(estado, "id-V-04");
    assert.doesNotMatch(opcao(h, "V-04"), /selected/);
    assert.match(opcao(h, "V-01"), /selected/);
  });

  test("seletor rotulado e com ajuda ligada por aria-describedby", () => {
    const h = html(estado);
    assert.match(h, /<label[^>]*for="([^"]+)"[^>]*>Vaga no pátio<\/label>/);
    const id = h.match(/<select[^>]*id="([^"]+)"/)![1];
    assert.match(h, new RegExp(`<label[^>]*for="${id}"`));
    assert.match(h, new RegExp(`aria-describedby="${id}-dica"`));
  });
});

describe("CampoDeVaga · nenhuma vaga compatível", () => {
  const estado: EstadoDasOpcoes = {
    status: "pronto",
    vagas: [v("V-01", "Área sem refrigeração"), v("V-02", "Ocupada")],
  };

  test("mostra as vagas com seus motivos, todas desabilitadas, e a mensagem", () => {
    const h = html(estado);
    for (const cod of ["V-01", "V-02"]) assert.match(opcao(h, cod), /disabled/);
    assert.ok(h.includes("V-01 · Área sem refrigeração") && h.includes("V-02 · Ocupada"));
    assert.ok(h.includes("Nenhuma vaga compatível disponível no momento."));
    assert.match(h, /role="status"/);
  });

  test("nada marcado: a opção neutra (valor vazio, desabilitada) é a exibida", () => {
    const h = html(estado);
    assert.match(h, /<option[^>]*value=""[^>]*disabled[^>]*>Nenhuma vaga compatível<\/option>/);
    assert.doesNotMatch(opcao(h, "V-01"), /selected/);
    assert.match(h, /<select[^>]*value=""|<option[^>]*value=""[^>]*selected/);
  });
});

describe("CampoDeVaga · carregando e erro", () => {
  test("carregando: aviso, sem seletor (nada de opções antigas)", () => {
    const h = html({ status: "carregando" });
    assert.ok(h.includes("Consultando as vagas compatíveis com a carga"));
    assert.equal(h.includes("<select"), false);
    assert.match(h, /role="status"/);
  });

  test("erro: mensagem e 'Tentar novamente', sem seletor e sem vagas liberadas", () => {
    const h = html({ status: "erro", mensagem: "Não foi possível consultar as vagas." });
    assert.ok(h.includes("Não foi possível consultar as vagas."));
    assert.ok(h.includes("Tentar novamente"));
    assert.equal(h.includes("<select"), false);
    assert.equal(h.includes("<option"), false);
    assert.match(h, /role="alert"/);
  });
});
