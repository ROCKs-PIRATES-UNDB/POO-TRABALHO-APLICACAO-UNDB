import assert from "node:assert/strict";
import { test } from "node:test";
import { normalizarPlaca, placaCombinaComBusca, primeiroErro, validarNovaOperacao } from "./validacao";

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

test("placaCombinaComBusca ignora caixa e hífen: as quatro grafias encontram a mesma placa", () => {
  for (const q of ["VIA1A01", "via1a01", "via-1a01", "VIA-1A01"]) {
    assert.equal(placaCombinaComBusca("VIA1A01", q), true, q);
  }
});

test("placaCombinaComBusca mantém a busca por trecho e não gera falsos positivos", () => {
  assert.equal(placaCombinaComBusca("VIA1A01", "via-1"), true);
  assert.equal(placaCombinaComBusca("VIA1A01", "1a01"), true);
  assert.equal(placaCombinaComBusca("VIA1A01", "UI1A001"), false); // placa inexistente
  assert.equal(placaCombinaComBusca("VIA1A01", "via-2"), false); // trecho que não pertence à placa
  assert.equal(placaCombinaComBusca("UI1A001", "via-1a01"), false); // outra placa não casa
});

test("placaCombinaComBusca: termo que não é placa (transportadora) não casa por engano", () => {
  assert.equal(placaCombinaComBusca("VIA1A01", "Transp Docker"), false);
  assert.equal(placaCombinaComBusca("VIA1A01", "zzz"), false);
});

test("placaCombinaComBusca: termo só com símbolos não vira filtro vazio que casa tudo", () => {
  assert.equal(placaCombinaComBusca("VIA1A01", "-"), false);
  assert.equal(placaCombinaComBusca("VIA-1A01", "-"), true); // literal, como antes
});
