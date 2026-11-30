import assert from "node:assert/strict";
import { test } from "node:test";
import {
  HREF_TODAS_OCORRENCIAS,
  LIMITE_ATENCAO_AGORA,
  destaquesDeAtencao,
  seloDeAtencao,
} from "./atencao-agora";

const ocorrencias = (...severidades: string[]) => severidades.map((severidade, i) => ({ id: `o${i}`, severidade }));

test("mostra no máximo 5, preservando a ordem recebida", () => {
  const todas = ocorrencias(...Array(34).fill("alta"));
  const d = destaquesDeAtencao(todas);
  assert.equal(LIMITE_ATENCAO_AGORA, 5);
  assert.deepEqual(d.exibidas.map((o) => o.id), ["o0", "o1", "o2", "o3", "o4"]);
  assert.equal(d.total, 34);
  assert.equal(d.temOcultas, true);
});

test("as mais graves ficam na frente e a baixa só completa a lista", () => {
  const todas = ocorrencias("critica", "alta", "media", "baixa", "baixa", "baixa", "baixa");
  const d = destaquesDeAtencao(todas);
  assert.deepEqual(d.exibidas.map((o) => o.severidade), ["critica", "alta", "media", "baixa", "baixa"]);
});

test("com 5 ou mais graves, nenhuma baixa entra", () => {
  const d = destaquesDeAtencao(ocorrencias("alta", "alta", "media", "media", "media", "baixa", "baixa"));
  assert.ok(d.exibidas.every((o) => o.severidade !== "baixa"));
});

test("com 5 ou menos ocorrências, mostra todas e não há ocultas", () => {
  const cinco = destaquesDeAtencao(ocorrencias("alta", "media", "baixa", "baixa", "baixa"));
  assert.equal(cinco.exibidas.length, 5);
  assert.equal(cinco.temOcultas, false);
  const duas = destaquesDeAtencao(ocorrencias("alta", "baixa"));
  assert.equal(duas.exibidas.length, 2);
  assert.equal(duas.temOcultas, false);
});

test("lista vazia", () => {
  const d = destaquesDeAtencao([]);
  assert.deepEqual(d, { exibidas: [], total: 0, temOcultas: false });
});

test("não altera a lista recebida", () => {
  const todas = ocorrencias("alta", "alta", "alta", "alta", "alta", "baixa");
  destaquesDeAtencao(todas);
  assert.equal(todas.length, 6);
});

test("selo: exibidas em relação ao total, ou só a contagem quando tudo cabe", () => {
  assert.equal(seloDeAtencao(5, 34), "5 de 34 abertas");
  assert.equal(seloDeAtencao(5, 6), "5 de 6 abertas");
  assert.equal(seloDeAtencao(5, 5), "5 abertas");
  assert.equal(seloDeAtencao(1, 1), "1 aberta");
  assert.equal(seloDeAtencao(0, 0), "0 abertas");
});

test("o link leva à tela global de ocorrências", () => {
  assert.equal(HREF_TODAS_OCORRENCIAS, "/ocorrencias");
});
