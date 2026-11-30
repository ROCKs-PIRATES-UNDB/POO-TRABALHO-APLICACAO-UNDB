import assert from "node:assert/strict";
import { test } from "node:test";
import {
  LIMITES_TEXTO,
  dicaDaPlaca,
  normalizarPlaca,
  normalizarPlacaEstrita,
  placaCombinaComBusca,
  primeiroErro,
  validarNovaOperacao,
} from "./validacao";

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

test("placa estrita (M4): só espaço, ponto, sublinhado e hífen saem; outros símbolos ficam para serem recusados", () => {
  assert.equal(normalizarPlacaEstrita(" ab.c_1 d-23 "), "ABC1D23");
  assert.equal(normalizarPlacaEstrita("ABC#1D23"), "ABC#1D23");
  // a forma tolerante da busca continua removendo qualquer símbolo
  assert.equal(normalizarPlaca("ABC#1D23"), "ABC1D23");
});

test("placa: aceita as grafias válidas, inclusive estrangeira de 5 a 8", () => {
  for (const placa of ["abc-1d23", "ABC 1D23", "ABC.1D23", "AB123", "ABCD1234"]) {
    assert.equal(validarNovaOperacao({ ...valida, placa }).placa, undefined, placa);
  }
});

test("placa: recusa símbolo, só números, só letras e fora de 5 a 8 canônicos", () => {
  for (const placa of ["ABC#1D23", "ABC/1D23", "1234567", "ABCDEFG", "AB-1", "ABCD12345", "ABC-1D23-XY"]) {
    assert.match(validarNovaOperacao({ ...valida, placa }).placa ?? "", /Placa inválida/, placa);
  }
});

test("placa: o limite de digitação é 10 e a dica conta a placa canônica", () => {
  assert.equal(LIMITES_TEXTO.placa, 10);
  assert.match(dicaDaPlaca("abc-1d23"), /^7\/8 caracteres: de 5 a 8/);
  assert.match(dicaDaPlaca(""), /^0\/8/);
});

test("busca tolerante da Fila continua aceitando símbolos e trechos", () => {
  assert.equal(placaCombinaComBusca("VIA1A01", "via#1a"), true);
  assert.equal(placaCombinaComBusca("VIA1A01", "VIA-1A01"), true);
});

test("documento: CPF inválido ou CNH nunca bloqueia o formulário", () => {
  for (const documento_motorista of ["529.982.247-25", "52998224700", "12345678900", "AB123456", "123.456"]) {
    assert.deepEqual(validarNovaOperacao({ ...valida, documento_motorista }), {}, documento_motorista);
  }
});

test("placa: canônica válida mas com excesso de separadores passa do limite de digitação", () => {
  assert.match(validarNovaOperacao({ ...valida, placa: "ABC--1D23---X" }).placa ?? "", /no máximo 10/);
});
