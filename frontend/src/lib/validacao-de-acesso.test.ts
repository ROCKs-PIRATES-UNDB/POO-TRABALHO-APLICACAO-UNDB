import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { MAXIMO_SENHA, MINIMO_SENHA, errosDeAcesso, primeiroCampoComErro } from "./validacao-de-acesso";

const SENHA_OK = "a".repeat(MINIMO_SENHA);

describe("errosDeAcesso", () => {
  test("criar acesso: login vazio e senha curta são recusados com as mensagens da tela", () => {
    const e = errosDeAcesso({ login: "  ", senha: "curta" }, { login: true, senha: true });
    assert.equal(e.login, "Informe o login.");
    assert.equal(e.senha, `A senha deve ter de ${MINIMO_SENHA} a ${MAXIMO_SENHA} caracteres.`);
  });
  test("campos que o formulário não tem não são validados (redefinir senha não pede login)", () => {
    assert.deepEqual(errosDeAcesso({ senha: SENHA_OK }, { senha: true }), {});
    assert.deepEqual(errosDeAcesso({ login: "", senha: "curta" }, { senha: true }).login, undefined);
  });
  test("senha nos limites é aceita; acima do máximo, recusada", () => {
    assert.deepEqual(errosDeAcesso({ senha: "a".repeat(MAXIMO_SENHA) }, { senha: true }), {});
    assert.ok(errosDeAcesso({ senha: "a".repeat(MAXIMO_SENHA + 1) }, { senha: true }).senha);
  });
  test("cadastro: nome vazio é recusado", () => {
    assert.equal(errosDeAcesso({ nome: " ", login: "x", senha: SENHA_OK }, { nome: true, login: true, senha: true }).nome, "Informe o nome.");
  });
});

describe("primeiroCampoComErro", () => {
  test("segue a ordem do formulário, não a da validação", () => {
    assert.equal(primeiroCampoComErro({ senha: "x", login: "y" }), "login");
    assert.equal(primeiroCampoComErro({ senha: "x", nome: "z", login: "y" }), "nome");
  });
  test("só a senha inválida: o foco vai para a senha", () => {
    assert.equal(primeiroCampoComErro({ senha: "x" }), "senha");
  });
  test("sem erro, nenhum campo", () => {
    assert.equal(primeiroCampoComErro({}), null);
  });
});
