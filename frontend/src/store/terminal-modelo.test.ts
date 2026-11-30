import assert from "node:assert/strict";
import { test } from "node:test";
import type { PendenciasFinalizadas } from "@/lib/pendencias-finalizadas";
import { montarContexto } from "@/lib/terminal-contexto";
import { montarTerminal } from "./terminal-modelo";
import { contagemFinalizadas, itemFila, ocorrencia, operacao, painel, recursos } from "../testes/fabrica";

const agora = new Date("2026-11-25T12:00:00Z");

const base = () => ({
  recursos: recursos(),
  painel: painel(),
  fila: [itemFila()],
  operacoes: [
    operacao({ ocorrencias: [ocorrencia()] }),
    operacao({ id: "op-3", estado: "AGUARDANDO_ENTRADA", vaga: null, doca: null, equipamento: null, iniciada_em: null, acoes_permitidas: ["yard-entry", "cancel"], caminhao: { id: "c3", placa: "QWE4R56", transportadora: { id: "t", nome: "T" } } }),
  ],
  finalizadas: contagemFinalizadas(),
  funcionarios: [{ id: "u-1", nome: "Marina", funcao: "RECEPCAO" as const }],
  pendenciasFinalizadas: { situacao: "ok", quantidade: 0, parcial: false } as PendenciasFinalizadas,
});

test("monta o terminal a partir das respostas da API", () => {
  const t = montarTerminal(base(), agora);
  assert.equal(t.operacoes.length, 2);
  assert.equal(t.ocorrencias.length, 1);
  assert.equal(t.fila[0].placa, "XYZ9K88");
  assert.equal(t.dashboard.finalizados_hoje, 4);
  assert.deepEqual(t.compativeis, []);
  assert.equal(t.funcionarios[0].nome, "Marina");
});

test("entrada: lista as vagas com fatos do estado atual, sem decidir compatibilidade", () => {
  const t = montarTerminal(base(), agora);
  assert.equal(t.entrada.length, 1);
  assert.equal(t.entrada[0].operacao_id, "op-3");
  const vagas = t.entrada[0].vagas;
  assert.deepEqual(vagas.map((v) => v.codigo), ["V01", "V02", "V10"]);
  assert.deepEqual(vagas.map((v) => [v.disponivel, v.motivo]), [[true, null], [false, "Ocupada"], [false, "Em manutenção"]]);
});

test("vaga livre em área interditada aparece como indisponível", () => {
  const r = base();
  r.recursos = recursos({ areas: [{ id: "area-1", nome: "Pátio A", autorizada_carga_perigosa: false, refrigerada: false, interditada: true, motivo_interdicao: "Piso" }] });
  const v = montarTerminal(r, agora).entrada[0].vagas.find((x) => x.codigo === "V01")!;
  assert.deepEqual([v.disponivel, v.motivo], [false, "Área interditada"]);
});

test("a fila usa a carga da operação quando conhecida", () => {
  const r = base();
  r.operacoes.push(operacao({ id: "op-2", estado: "NO_PATIO", carga: { descricao: "Bebidas", caracteristicas: ["frágil"] } }));
  assert.equal(montarTerminal(r, agora).fila[0].carga.descricao, "Bebidas");
});

test("pendências de operações finalizadas ficam à parte: não entram nas ocorrências operacionais", () => {
  const sem = montarTerminal(base(), agora);
  const estados: PendenciasFinalizadas[] = [
    { situacao: "ok", quantidade: 7, parcial: false },
    { situacao: "ok", quantidade: 7, parcial: true },
    { situacao: "ok", quantidade: 0, parcial: true },
  ];
  for (const pend of estados) {
    const r = base();
    r.pendenciasFinalizadas = pend;
    const com = montarTerminal(r, agora);
    assert.deepEqual(com.pendenciasFinalizadas, pend);
    assert.equal(com.ocorrencias.length, sem.ocorrencias.length, "a lista de 'Atenção agora' não muda");
    assert.equal(
      montarContexto(com, agora).abertas.length,
      montarContexto(sem, agora).abertas.length,
      "o contador principal de 'Atenção agora' não muda",
    );
  }
});

test("pendências indisponíveis chegam como indisponíveis, não como zero", () => {
  const r = base();
  r.pendenciasFinalizadas = { situacao: "indisponivel" };
  assert.deepEqual(montarTerminal(r, agora).pendenciasFinalizadas, { situacao: "indisponivel" });
});
