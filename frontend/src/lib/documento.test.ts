import assert from "node:assert/strict";
import { test } from "node:test";
import { AVISO_CPF_INVALIDO, avisoDoDocumento, cpfValido, formatarDocumento } from "./documento";
import { chaveDoDocumento } from "./motorista-por-documento";

test("CPF válido é reconhecido em qualquer grafia", () => {
  assert.equal(cpfValido("529.982.247-25"), true);
  assert.equal(cpfValido("52998224725"), true);
  assert.equal(cpfValido(" 529 982 247 25 "), true);
});

test("CPF com dígitos repetidos é inválido", () => {
  for (const d of "0123456789") assert.equal(cpfValido(d.repeat(11)), false, d);
});

test("CPF com dígito verificador incorreto, tamanho errado ou letras é inválido", () => {
  assert.equal(cpfValido("52998224735"), false);
  assert.equal(cpfValido("52998224726"), false);
  assert.equal(cpfValido("5299822472"), false);
  assert.equal(cpfValido("529982247250"), false);
  assert.equal(cpfValido("A2998224725"), false);
});

test("máscara só para CPF válido; o resto volta exatamente como veio", () => {
  assert.equal(formatarDocumento("52998224725"), "529.982.247-25");
  assert.equal(formatarDocumento("529.982.247-25"), "529.982.247-25");
  for (const outro of ["52998224735", "12345678900", "AB123456", "123.456", "", "11111111111"]) {
    assert.equal(formatarDocumento(outro), outro, outro);
  }
});

test("a máscara não muda a identidade do documento (chaveDoDocumento)", () => {
  assert.equal(chaveDoDocumento(formatarDocumento("52998224725")), "52998224725");
  assert.equal(chaveDoDocumento("529.982.247-25"), chaveDoDocumento("52998224725"));
});

test("aviso não bloqueante: só para 11 dígitos que não fecham como CPF", () => {
  assert.equal(avisoDoDocumento("12345678900"), AVISO_CPF_INVALIDO);
  assert.equal(AVISO_CPF_INVALIDO, "Se for CPF, confira os números. Se for CNH, pode seguir.");
  assert.equal(avisoDoDocumento("529.982.247-25"), null);
  assert.equal(avisoDoDocumento("AB123456"), null);
  assert.equal(avisoDoDocumento("123456"), null);
  assert.equal(avisoDoDocumento(""), null);
});
