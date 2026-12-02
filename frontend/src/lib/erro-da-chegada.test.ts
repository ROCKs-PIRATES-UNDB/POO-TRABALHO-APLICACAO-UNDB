import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { ErroApi } from "@/api/erros";
import { erroDaChegada, mensagemVigenteDaChegada } from "./erro-da-chegada";

const PADRAO = "Não foi possível registrar a chegada. Tente novamente.";
const ATIVA = "Já existe uma operação ativa para esta placa.";

describe("erroDaChegada", () => {
  test("conflito de placa fica ligado à placa enviada, na forma normalizada", () => {
    const e = erroDaChegada(new ErroApi(409, "REGRA_VIOLADA", ATIVA), "abc-1d23", PADRAO);
    assert.deepEqual(e, { mensagem: ATIVA, placa: "ABC1D23" });
  });
  test("erro que não é conflito não depende da placa", () => {
    assert.deepEqual(erroDaChegada(new ErroApi(0, "INDISPONIVEL", "Sem conexão."), "ABC1D23", PADRAO), {
      mensagem: "Sem conexão.",
      placa: null,
    });
    assert.deepEqual(erroDaChegada(new Error("x"), "ABC1D23", PADRAO), { mensagem: PADRAO, placa: null });
  });
});

describe("mensagemVigenteDaChegada", () => {
  const ligado = { mensagem: ATIVA, placa: "ABC1D23" };
  test("sem erro, sem mensagem", () => {
    assert.equal(mensagemVigenteDaChegada(null, "ABC1D23"), null);
  });
  test("a mensagem continua enquanto a placa é a mesma, mesmo com outra grafia", () => {
    assert.equal(mensagemVigenteDaChegada(ligado, "ABC1D23"), ATIVA);
    assert.equal(mensagemVigenteDaChegada(ligado, "abc-1d23"), ATIVA);
  });
  test("trocar a placa limpa a mensagem; voltar à placa original não a ressuscita como outra placa", () => {
    assert.equal(mensagemVigenteDaChegada(ligado, "ABC1D24"), null);
    assert.equal(mensagemVigenteDaChegada(ligado, ""), null);
  });
  test("erro sem placa associada permanece até o próximo envio", () => {
    assert.equal(mensagemVigenteDaChegada({ mensagem: "Sem conexão.", placa: null }, "QUALQUER1"), "Sem conexão.");
  });
});
