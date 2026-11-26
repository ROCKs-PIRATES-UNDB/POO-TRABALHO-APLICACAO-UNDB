import assert from "node:assert/strict";
import { test } from "node:test";
import { ROTULO_SEVERIDADE, numeroDoRecurso } from "./terminal";

test("o texto da severidade é o da API: média e alta não se confundem", () => {
  assert.deepEqual(ROTULO_SEVERIDADE, { baixa: "Baixa", media: "Média", alta: "Alta", critica: "Crítica" });
  assert.equal(new Set(Object.values(ROTULO_SEVERIDADE)).size, 4);
});

test("número curto do recurso aceita o código real do servidor (V-01) e o formato sem hífen", () => {
  assert.equal(numeroDoRecurso("V-01"), "01");
  assert.equal(numeroDoRecurso("D-12"), "12");
  assert.equal(numeroDoRecurso("V03"), "03");
  assert.equal(numeroDoRecurso("Pátio"), "Pátio");
});
