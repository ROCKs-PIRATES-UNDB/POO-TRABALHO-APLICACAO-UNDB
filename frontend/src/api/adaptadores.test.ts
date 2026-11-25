import assert from "node:assert/strict";
import { test } from "node:test";
import { adaptarFila, adaptarOperacao, adaptarPainel, adaptarRecursos, adaptarTempos, reunirOcorrencias, temposMinutos } from "./adaptadores";
import type { VagaProposta } from "@/types/terminal-proposto";
import { itemFila, ocorrencia, operacao, painel, recursos, relatorio } from "../testes/fabrica";

const agora = new Date("2026-11-25T12:00:00Z");

test("a operação usa a transportadora da viagem e o motorista da operação", () => {
  const r = adaptarRecursos(recursos());
  const op = adaptarOperacao(operacao(), r, agora);
  assert.equal(op.caminhao.transportadora.nome, "Transportadora da viagem");
  assert.equal(op.caminhao.motorista.documento, "123456");
  assert.equal(op.caminhao.placa, "ABC1D23");
});

test("recursos aninhados na operação são as mesmas instâncias de /resources", () => {
  const r = adaptarRecursos(recursos());
  const op = adaptarOperacao(operacao(), r, agora);
  assert.equal(op.vaga, r.vagas.find((v) => v.id === "v2"));
  assert.equal(op.doca, r.docas.find((d) => d.id === "d1"));
  assert.equal(op.equipamento, r.equipamentos.find((e) => e.id === "e1"));
  assert.equal(op.vaga?.estado, "OCUPADO");
});

test("acoes_permitidas vêm do servidor e nada é inventado", () => {
  const op = adaptarOperacao(operacao({ acoes_permitidas: ["release"] }), adaptarRecursos(recursos()), agora);
  assert.deepEqual(op.acoes_permitidas, ["release"]);
  assert.equal(op.duracao_estimada_minutos, null);
});

test("recurso que não está em /resources ainda aparece (sem inventar estado de área)", () => {
  const op = adaptarOperacao(operacao({ vaga: { id: "vx", codigo: "VX", area_id: "ax", area_nome: "Área X", area_refrigerada: true } }), adaptarRecursos(recursos()), agora);
  assert.equal((op.vaga as VagaProposta).codigo, "VX");
  assert.equal(op.vaga?.area.refrigerada, true);
});

test("áreas trazem o motivo da interdição", () => {
  const r = adaptarRecursos(recursos({ areas: [{ id: "area-1", nome: "Pátio A", autorizada_carga_perigosa: false, refrigerada: false, interditada: true, motivo_interdicao: "Piso danificado" }] }));
  assert.equal(r.vagas[0].area.motivo_interdicao, "Piso danificado");
  assert.equal(r.docas[0].interrupcao, null);
  assert.equal(r.docas[0].restricao, null);
});

test("tempos: espera até iniciar e operação até agora", () => {
  const t = temposMinutos({ chegada_em: "2026-11-25T09:00:00Z", iniciada_em: "2026-11-25T09:30:00Z", finalizada_em: null }, agora);
  assert.deepEqual(t, { espera: 30, operacao: 150 });
  assert.deepEqual(temposMinutos({ chegada_em: "2026-11-25T11:00:00Z", iniciada_em: null, finalizada_em: null }, agora), { espera: 60, operacao: 0 });
});

test("ocorrências: das operações, mais graves primeiro e, no empate, as mais antigas", () => {
  const r = adaptarRecursos(recursos());
  const ops = [
    adaptarOperacao(operacao({ id: "a", ocorrencias: [ocorrencia({ id: "1", severidade: "media", criada_em: "2026-11-25T10:00:00Z" })] }), r, agora),
    adaptarOperacao(operacao({ id: "b", ocorrencias: [ocorrencia({ id: "2", severidade: "critica" }), ocorrencia({ id: "3", severidade: "media", criada_em: "2026-11-25T08:00:00Z" })] }), r, agora),
  ];
  const lista = reunirOcorrencias(ops);
  assert.deepEqual(lista.map((o) => o.id), ["2", "3", "1"]);
  assert.equal(lista[0].operacao_id, "b");
  assert.equal(lista[0].metrica_impacto, null);
});

test("fila: fatores de característica e de espera; o servidor define a ordem", () => {
  const fila = adaptarFila([itemFila(), itemFila({ posicao: 2 })], new Map());
  assert.equal(fila[0].placa, "XYZ9K88");
  assert.deepEqual(fila[0].fatores, [
    { tipo: "caracteristica", caracteristica: "frágil", peso: 20 },
    { tipo: "tempo_espera", minutos: 40, pontos: 20 },
  ]);
  assert.equal(fila[0].motivo_espera, null);
  assert.deepEqual(fila.map((i) => i.posicao), [1, 2]);
});

test("painel: contagens do servidor, finalizados vêm do relatório do dia", () => {
  const d = adaptarPainel(painel(), 4);
  assert.equal(d.por_estado.NO_PATIO, 2);
  assert.equal(d.por_estado.AGUARDANDO_DOCUMENTACAO, 0);
  assert.equal(d.por_estado.FINALIZADO, 4);
  assert.equal(d.finalizados_hoje, 4);
  assert.equal(d.total_operacoes, 7);
  assert.deepEqual(d.recursos.vagas, { LIVRE: 1, DISPONIVEL: 0, OCUPADO: 1, EM_MANUTENCAO: 1 });
  assert.equal(d.etapas.length, 8);
  assert.equal(d.etapas.every((e) => e.media_minutos === null), true);
});

test("tempos do relatório mantêm null quando não há amostra", () => {
  const t = adaptarTempos(relatorio());
  assert.equal(t.media_espera_minutos, 25.5);
  assert.equal(t.media_operacao_minutos, null);
});
