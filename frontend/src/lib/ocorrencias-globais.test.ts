import assert from "node:assert/strict";
import { test } from "node:test";
import type { OcorrenciaGlobalResposta, OcorrenciasResposta } from "@/api/contrato";
import { ocorrencia } from "../testes/fabrica";
import {
  LIMITE_INICIAL,
  LIMITE_MAXIMO,
  MENSAGEM_VAZIA,
  ROTULO_TIPO_RECURSO,
  acharOcorrencia,
  atingiuOLimite,
  consultaDoFiltro,
  contagemDaAba,
  haMaisParaMostrar,
  lerFiltroEstado,
  operacaoFinalizada,
  proximoLimite,
  rotuloDaOperacao,
} from "./ocorrencias-globais";

const item = (id: string, estadoOp: OcorrenciaGlobalResposta["operacao"]["estado"] = "FINALIZADO", cancelada = false): OcorrenciaGlobalResposta => ({
  ocorrencia: ocorrencia({ id }),
  operacao: { id: `op-${id}`, placa: "ABC1D23", transportadora: "Rota Sul", tipo: "descarga", estado: estadoOp, cancelada },
});
const pagina = (itens: OcorrenciaGlobalResposta[], extra: Partial<OcorrenciasResposta> = {}): OcorrenciasResposta => ({
  itens,
  total: itens.length,
  abertas: itens.length,
  resolvidas: 0,
  limite: 100,
  deslocamento: 0,
  ...extra,
});

test("o filtro vem da URL e qualquer valor desconhecido vira 'abertas'", () => {
  assert.equal(lerFiltroEstado(undefined), "ABERTA");
  assert.equal(lerFiltroEstado("ABERTA"), "ABERTA");
  assert.equal(lerFiltroEstado("RESOLVIDA"), "RESOLVIDA");
  assert.equal(lerFiltroEstado("todas"), "todas");
  assert.equal(lerFiltroEstado("aberta"), "ABERTA");
  assert.equal(lerFiltroEstado("<script>"), "ABERTA");
});

test("a consulta usa o estado da aba e não manda estado em 'todas'", () => {
  assert.deepEqual(consultaDoFiltro("ABERTA", LIMITE_INICIAL), { estado: "ABERTA", limite: 50 });
  assert.deepEqual(consultaDoFiltro("RESOLVIDA", 100), { estado: "RESOLVIDA", limite: 100 });
  assert.deepEqual(consultaDoFiltro("todas", 50), { estado: undefined, limite: 50 });
});

test("o limite cresce de 50 em 50 e nunca passa do máximo do servidor", () => {
  assert.equal(proximoLimite(50), 100);
  assert.equal(proximoLimite(450), 500);
  assert.equal(proximoLimite(LIMITE_MAXIMO), LIMITE_MAXIMO);
});

test("contadores das abas: abertas, resolvidas e a soma em 'todas'", () => {
  const p = { abertas: 3, resolvidas: 5 };
  assert.equal(contagemDaAba(p, "ABERTA"), 3);
  assert.equal(contagemDaAba(p, "RESOLVIDA"), 5);
  assert.equal(contagemDaAba(p, "todas"), 8);
});

test("há mais para mostrar só quando o total passa do que veio", () => {
  assert.equal(haMaisParaMostrar(pagina([item("a")], { total: 3 })), true);
  assert.equal(haMaisParaMostrar(pagina([item("a")])), false);
  assert.equal(atingiuOLimite(pagina([item("a")], { total: 900 }), 100), false);
  assert.equal(atingiuOLimite(pagina([item("a")], { total: 900 }), LIMITE_MAXIMO), true);
  assert.equal(atingiuOLimite(pagina([item("a")]), LIMITE_MAXIMO), false);
});

test("operação finalizada não tem painel na Fila; as demais têm", () => {
  assert.equal(operacaoFinalizada({ estado: "FINALIZADO" }), true);
  assert.equal(operacaoFinalizada({ estado: "NO_PATIO" }), false);
  assert.equal(operacaoFinalizada({ estado: "AGUARDANDO_LIBERACAO" }), false);
});

test("rótulo da operação usa as etapas do fluxo e avisa quando foi cancelada", () => {
  assert.equal(rotuloDaOperacao({ estado: "FINALIZADO", cancelada: false }), "Finalizado");
  assert.equal(rotuloDaOperacao({ estado: "FINALIZADO", cancelada: true }), "Finalizado (cancelada)");
  assert.equal(rotuloDaOperacao({ estado: "NO_PATIO", cancelada: false }), "No pátio");
});

test("acha a ocorrência selecionada pelo id da ocorrência, não da operação", () => {
  const p = pagina([item("a"), item("b")]);
  assert.equal(acharOcorrencia(p, "b")?.operacao.id, "op-b");
  assert.equal(acharOcorrencia(p, "op-b"), undefined);
  assert.equal(acharOcorrencia(p, undefined), undefined);
  assert.equal(acharOcorrencia(null, "a"), undefined);
});

test("cada aba tem mensagem própria para lista vazia", () => {
  assert.match(MENSAGEM_VAZIA.ABERTA, /Nenhuma ocorrência aberta/);
  assert.match(MENSAGEM_VAZIA.RESOLVIDA, /Nenhuma ocorrência resolvida/);
  assert.match(MENSAGEM_VAZIA.todas, /Nenhuma ocorrência registrada/);
});

test("todo tipo de recurso do contrato tem rótulo", () => {
  assert.deepEqual(Object.keys(ROTULO_TIPO_RECURSO).sort(), ["area", "doca", "equipment", "vaga"]);
});
