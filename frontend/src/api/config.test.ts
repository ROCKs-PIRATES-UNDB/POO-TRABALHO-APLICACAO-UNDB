import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { URL_PADRAO_DE_DESENVOLVIMENTO, resolverUrlDaApi } from "./config";

describe("resolverUrlDaApi", () => {
  test("em desenvolvimento, sem a variável, usa o servidor local padrão", () => {
    assert.equal(resolverUrlDaApi(undefined, false), URL_PADRAO_DE_DESENVOLVIMENTO);
    assert.equal(resolverUrlDaApi("   ", false), URL_PADRAO_DE_DESENVOLVIMENTO);
  });

  test("em produção, sem a variável, o build falha com mensagem clara", () => {
    assert.throws(() => resolverUrlDaApi(undefined, true), /NEXT_PUBLIC_API_URL não está definida/);
    assert.throws(() => resolverUrlDaApi("", true), /no momento do `next build`/);
  });

  test("a variável definida vale em qualquer ambiente e perde as barras finais", () => {
    assert.equal(resolverUrlDaApi("https://api.exemplo.com/api/v1/", true), "https://api.exemplo.com/api/v1");
    assert.equal(resolverUrlDaApi(" http://127.0.0.1:9000/api/v1 ", false), "http://127.0.0.1:9000/api/v1");
  });

  test("recusa valor que não seja URL absoluta http/https", () => {
    assert.throws(() => resolverUrlDaApi("api/v1", false), /inválida/);
    assert.throws(() => resolverUrlDaApi("ftp://exemplo.com/api", true), /http ou https/);
  });
});
