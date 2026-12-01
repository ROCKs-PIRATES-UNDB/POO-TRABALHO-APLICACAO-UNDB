import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { FuncionarioResposta } from "@/api";
import { FILTROS_VAZIOS, filtrarFuncionarios, temFiltroAtivo, type FiltrosFuncionarios } from "./filtrar-funcionarios";

const f = (id: string, nome: string, funcao: FuncionarioResposta["funcao"], habilitacoes: FuncionarioResposta["habilitacoes"], ativo = true): FuncionarioResposta => ({
  id,
  nome,
  funcao,
  habilitacoes,
  ativo,
});

const LISTA = [
  f("1", "José Álvares", "OPERADOR", ["carga", "descarga"]),
  f("2", "Maria da Conceição", "OPERADOR", ["carga"], false),
  f("3", "Ana Beatriz", "INSPETOR", []),
  f("4", "Joana Pereira", "RECEPCAO", []),
  f("5", "Carlos Supervisor", "SUPERVISOR", ["descarga"]),
  f("6", "Admin", "ADMINISTRADOR", [], false),
];
const com = (p: Partial<FiltrosFuncionarios>) => ({ ...FILTROS_VAZIOS, ...p });
const ids = (l: FuncionarioResposta[]) => l.map((x) => x.id);

describe("filtrarFuncionarios", () => {
  it("sem filtros devolve todos, na ordem, e uma cópia", () => {
    const r = filtrarFuncionarios(LISTA, FILTROS_VAZIOS);
    assert.deepEqual(ids(r), ["1", "2", "3", "4", "5", "6"]);
    assert.notEqual(r, LISTA);
  });

  it("busca por nome é parcial, sem diferenciar caixa nem acento", () => {
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "jo" }))), ["1", "4"]); // José, Joana
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "JOSE" }))), ["1"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "alvares" }))), ["1"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "conceicao" }))), ["2"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "Álvares" }))), ["1"]);
  });

  it("espaços nas pontas ou repetidos não atrapalham; só espaços não filtra", () => {
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "  maria   da  " }))), ["2"]);
    assert.equal(filtrarFuncionarios(LISTA, com({ nome: "   " })).length, 6);
  });

  it("filtra por função", () => {
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ funcao: "OPERADOR" }))), ["1", "2"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ funcao: "ADMINISTRADOR" }))), ["6"]);
  });

  it("filtra por habilitação: carga, descarga e sem habilitação", () => {
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ habilitacao: "carga" }))), ["1", "2"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ habilitacao: "descarga" }))), ["1", "5"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ habilitacao: "nenhuma" }))), ["3", "4", "6"]);
  });

  it("filtra por situação", () => {
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ situacao: "ativos" }))), ["1", "3", "4", "5"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ situacao: "inativos" }))), ["2", "6"]);
  });

  it("combina todos os filtros por AND", () => {
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "maria", funcao: "OPERADOR", habilitacao: "carga", situacao: "inativos" }))), ["2"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ nome: "maria", situacao: "ativos" }))), []);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ funcao: "OPERADOR", habilitacao: "descarga" }))), ["1"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, com({ habilitacao: "nenhuma", situacao: "inativos" }))), ["6"]);
  });

  it("lista vazia e nenhum resultado", () => {
    assert.deepEqual(filtrarFuncionarios([], com({ nome: "x" })), []);
    assert.deepEqual(filtrarFuncionarios(LISTA, com({ nome: "zzz" })), []);
  });
});

describe("temFiltroAtivo", () => {
  it("falso sem filtros (inclusive nome só com espaços) e verdadeiro com qualquer um", () => {
    assert.equal(temFiltroAtivo(FILTROS_VAZIOS), false);
    assert.equal(temFiltroAtivo(com({ nome: "  " })), false);
    assert.equal(temFiltroAtivo(com({ nome: "a" })), true);
    assert.equal(temFiltroAtivo(com({ funcao: "INSPETOR" })), true);
    assert.equal(temFiltroAtivo(com({ habilitacao: "nenhuma" })), true);
    assert.equal(temFiltroAtivo(com({ situacao: "inativos" })), true);
  });
});

describe("limpar filtros (restaurar FILTROS_VAZIOS)", () => {
  it("devolve a lista completa, desliga o indicador e permite reaplicar filtros", () => {
    const aplicados = com({ nome: "jo", funcao: "OPERADOR", habilitacao: "carga", situacao: "ativos" });
    assert.equal(temFiltroAtivo(aplicados), true);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, aplicados)), ["1"]);
    assert.equal(temFiltroAtivo(FILTROS_VAZIOS), false);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, FILTROS_VAZIOS)), ["1", "2", "3", "4", "5", "6"]);
    assert.deepEqual(ids(filtrarFuncionarios(LISTA, aplicados)), ["1"]);
  });
});
