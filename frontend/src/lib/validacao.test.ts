import assert from "node:assert/strict";
import { test } from "node:test";
import { normalizarPlaca, primeiroErro, validarNovaOperacao } from "./validacao";

const valida = {
  placa: "ABC-1D23",
  nome_motorista: "João",
  documento_motorista: "123.456",
  transportadora: "T1",
  descricao_carga: "Paletes",
  caracteristicas: ["comum" as const],
  tipo: "descarga" as const,
  documentacao_regular: true,
  exige_inspecao: false,
};

test("placa canônica: maiúsculas e sem separadores (B-13)", () => {
  assert.equal(normalizarPlaca("abc-1d23"), "ABC1D23");
  assert.equal(normalizarPlaca(" ab.c_1 d23 "), "ABC1D23");
});

test("dados válidos não geram erro", () => {
  assert.deepEqual(validarNovaOperacao(valida), {});
});

test("placa fora de 5 a 8 letras/dígitos é recusada antes de ir ao servidor", () => {
  assert.match(validarNovaOperacao({ ...valida, placa: "AB-1" }).placa ?? "", /5 a 8/);
  assert.match(validarNovaOperacao({ ...valida, placa: "ABCDEFGHI" }).placa ?? "", /5 a 8/);
  assert.equal(validarNovaOperacao({ ...valida, placa: "abc 1d23" }).placa, undefined);
});

test("campos obrigatórios e características", () => {
  const e = validarNovaOperacao({ ...valida, nome_motorista: " ", tipo: "", caracteristicas: [] });
  assert.ok(e.nome_motorista && e.tipo && e.caracteristicas);
  assert.equal(primeiroErro(e), e.nome_motorista);
});
