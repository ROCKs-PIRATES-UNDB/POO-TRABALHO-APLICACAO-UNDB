import assert from "node:assert/strict";
import { test } from "node:test";
import { montarHref } from "@/lib/terminal-contexto";
import {
  ROTULO_RESULTADO,
  placaParaHistorico,
  resultadoAnterior,
  rotuloEsperaAnterior,
} from "./historico";

test("placaParaHistorico normaliza placas nos formatos Mercosul e antigo", () => {
  assert.equal(placaParaHistorico("abc1d23"), "ABC1D23");
  assert.equal(placaParaHistorico(" abc-1d23 "), "ABC1D23");
  assert.equal(placaParaHistorico("ABC-1234"), "ABC1234");
  assert.equal(placaParaHistorico("abc 1234"), "ABC1234");
});

test("termos genéricos não disparam consulta de histórico", () => {
  for (const termo of [
    "",
    "  ",
    "ABC",
    "Rota Sul",
    "João da Silva",
    "12345",
    "ABCDE",
    "ABC12345X",
    "!!",
  ]) {
    assert.equal(placaParaHistorico(termo), null, termo);
  }
});

test("resultadoAnterior diferencia concluída, cancelada antes e cancelada depois do início", () => {
  assert.equal(
    resultadoAnterior({
      cancelada: false,
      iniciada_em: "2026-11-20T13:25:00Z",
    }),
    "concluida",
  );
  assert.equal(
    resultadoAnterior({ cancelada: true, iniciada_em: null }),
    "cancelada_antes",
  );
  assert.equal(
    resultadoAnterior({ cancelada: true, iniciada_em: "2026-11-20T13:25:00Z" }),
    "cancelada_depois",
  );
  assert.equal(ROTULO_RESULTADO.cancelada_antes, "Cancelada antes do início");
});

test("espera: formatada quando houve início; texto (nunca 0 min) quando não houve", () => {
  assert.equal(rotuloEsperaAnterior(25), "25 min");
  assert.equal(rotuloEsperaAnterior(95), "1h35");
  assert.equal(rotuloEsperaAnterior(null), "Não iniciada");
});

test("a busca preserva q e identifica a operação selecionada na URL", () => {
  assert.equal(
    montarHref("/fila", { operacao: "ant-1", q: "ABC1D23" }),
    "/fila?operacao=ant-1&q=ABC1D23",
  );
  assert.equal(montarHref("/fila", { q: "ABC1D23" }), "/fila?q=ABC1D23"); // fechar o painel
  assert.equal(
    montarHref("/fila", { caminhao: "ABC1D23", q: "ABC1D23" }),
    "/fila?caminhao=ABC1D23&q=ABC1D23",
  );
});
