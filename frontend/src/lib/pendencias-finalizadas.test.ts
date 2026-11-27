import assert from "node:assert/strict";
import { test } from "node:test";
import type { EstadoCaminhao, EstadoOcorrencia, OcorrenciaGlobalResposta, OcorrenciasResposta } from "@/api/contrato";
import { ocorrencia } from "../testes/fabrica";
import { LIMITE_MAXIMO, consultaDoFiltro } from "./ocorrencias-globais";
import {
  CONSULTA_PENDENCIAS,
  HREF_PENDENCIAS,
  TEXTO_FORA_DO_FLUXO,
  TEXTO_NAO_CONFERIDAS,
  TEXTO_VERIFICACAO_INCOMPLETA,
  complementoPendencias,
  contarPendenciasFinalizadas,
  deveExibirIndicador,
  lerPendenciasFinalizadas,
  textoPendencias,
} from "./pendencias-finalizadas";

const item = (
  id: string,
  operacaoId: string,
  estadoOp: EstadoCaminhao,
  estado: EstadoOcorrencia = "ABERTA",
): OcorrenciaGlobalResposta => ({
  ocorrencia: ocorrencia({ id, estado }),
  operacao: { id: operacaoId, placa: "ABC1D23", transportadora: "Rota Sul", tipo: "descarga", estado: estadoOp, cancelada: false },
});

const resposta = (itens: OcorrenciaGlobalResposta[], extra: Partial<OcorrenciasResposta> = {}): OcorrenciasResposta => ({
  itens,
  total: itens.length,
  abertas: itens.length,
  resolvidas: 0,
  limite: LIMITE_MAXIMO,
  deslocamento: 0,
  ...extra,
});

test("sem ocorrências abertas em operações finalizadas: zero e o indicador não aparece", () => {
  const p = contarPendenciasFinalizadas(resposta([]));
  assert.deepEqual(p, { situacao: "ok", quantidade: 0, parcial: false });
  assert.equal(deveExibirIndicador(p), false);
});

test("com ocorrências abertas em operações finalizadas: conta e o indicador aparece", () => {
  const p = contarPendenciasFinalizadas(
    resposta([item("a", "op-1", "FINALIZADO"), item("b", "op-2", "FINALIZADO")]),
  );
  assert.deepEqual(p, { situacao: "ok", quantidade: 2, parcial: false });
  assert.equal(deveExibirIndicador(p), true);
});

test("várias ocorrências na mesma operação finalizada contam uma a uma, não por operação", () => {
  const p = contarPendenciasFinalizadas(
    resposta([item("a", "op-1", "FINALIZADO"), item("b", "op-1", "FINALIZADO"), item("c", "op-1", "FINALIZADO")]),
  );
  assert.equal(p.situacao === "ok" && p.quantidade, 3);
});

test("ocorrências resolvidas de operações finalizadas não são contadas", () => {
  const p = contarPendenciasFinalizadas(
    resposta([item("a", "op-1", "FINALIZADO", "RESOLVIDA"), item("b", "op-1", "FINALIZADO", "ABERTA")]),
  );
  assert.equal(p.situacao === "ok" && p.quantidade, 1);
});

test("ocorrências abertas de operações ativas não entram na contagem secundária", () => {
  const ativas: EstadoCaminhao[] = ["AGUARDANDO_DOCUMENTACAO", "AGUARDANDO_INSPECAO", "AGUARDANDO_ENTRADA", "NO_PATIO", "AGUARDANDO_RECURSO", "EM_OPERACAO", "AGUARDANDO_LIBERACAO"];
  const itens = ativas.map((e, i) => item(`x${i}`, `op-${i}`, e));
  const p = contarPendenciasFinalizadas(resposta([...itens, item("f", "op-f", "FINALIZADO")]));
  assert.equal(p.situacao === "ok" && p.quantidade, 1);
  const nenhuma = contarPendenciasFinalizadas(resposta(itens));
  assert.equal(nenhuma.situacao === "ok" && nenhuma.quantidade, 0);
});

test("a consulta é a da aba 'Abertas' da tela global, no tamanho máximo de página", () => {
  assert.deepEqual(CONSULTA_PENDENCIAS, consultaDoFiltro("ABERTA", LIMITE_MAXIMO));
});

test("o indicador leva à tela global de ocorrências", () => {
  assert.equal(HREF_PENDENCIAS, "/ocorrencias");
});

test("falha na consulta: vira 'indisponível' (não zero) e o aviso é exibido", async () => {
  const p = await lerPendenciasFinalizadas(async () => {
    throw new Error("rede");
  });
  assert.deepEqual(p, { situacao: "indisponivel" });
  assert.equal(deveExibirIndicador(p), true);
  assert.equal("quantidade" in p, false, "indisponível não carrega contagem alguma");
});

test("a leitura repassa a consulta de abertas e devolve a contagem", async () => {
  let recebida: unknown = null;
  const p = await lerPendenciasFinalizadas(async (c) => {
    recebida = c;
    return resposta([item("a", "op-1", "FINALIZADO")]);
  });
  assert.deepEqual(recebida, { estado: "ABERTA", limite: LIMITE_MAXIMO });
  assert.deepEqual(p, { situacao: "ok", quantidade: 1, parcial: false });
});

test("atualização: depois de resolver uma pendência, a leitura seguinte reflete o novo total", async () => {
  const antes = resposta([item("a", "op-1", "FINALIZADO"), item("b", "op-2", "FINALIZADO")]);
  const depois = resposta([item("b", "op-2", "FINALIZADO")]); // 'a' deixou de ser ABERTA no servidor
  assert.deepEqual(await lerPendenciasFinalizadas(async () => antes), { situacao: "ok", quantidade: 2, parcial: false });
  assert.deepEqual(await lerPendenciasFinalizadas(async () => depois), { situacao: "ok", quantidade: 1, parcial: false });
  const zerou = await lerPendenciasFinalizadas(async () => resposta([]));
  assert.equal(deveExibirIndicador(zerou), false, "sem pendências o indicador some");
});

test("a leitura não depende do perfil: a consulta é a mesma para qualquer funcionário autenticado", async () => {
  // `lerPendenciasFinalizadas` não recebe usuário nem perfil: não há como a consulta variar por função.
  assert.equal(lerPendenciasFinalizadas.length, 1);
  const chamadas: unknown[] = [];
  for (let i = 0; i < 5; i++) {
    await lerPendenciasFinalizadas(async (c) => {
      chamadas.push(c);
      return resposta([]);
    });
  }
  assert.equal(new Set(chamadas.map((c) => JSON.stringify(c))).size, 1);
});

test("contagem completa com zero: não há indicador", () => {
  const p = contarPendenciasFinalizadas(resposta([item("a", "op-1", "NO_PATIO")]));
  assert.deepEqual(p, { situacao: "ok", quantidade: 0, parcial: false });
  assert.equal(deveExibirIndicador(p), false);
});

test("contagem completa: texto exato, sem 'pelo menos' nem 'mais de'", () => {
  assert.equal(textoPendencias(1, false), "1 pendência de operação finalizada");
  assert.equal(textoPendencias(3, false), "3 pendências de operações finalizadas");
  assert.equal(complementoPendencias(3, false), TEXTO_FORA_DO_FLUXO);
});

test("contagem parcial com achados: 'pelo menos N', sem afirmar total exato nem 'mais de'", () => {
  const itens = [item("a", "op-1", "FINALIZADO"), item("b", "op-2", "FINALIZADO")];
  const p = contarPendenciasFinalizadas(resposta(itens, { total: 600 }));
  assert.deepEqual(p, { situacao: "ok", quantidade: 2, parcial: true });
  assert.equal(deveExibirIndicador(p), true);
  assert.equal(textoPendencias(2, true), "pelo menos 2 pendências de operações finalizadas");
  assert.equal(textoPendencias(1, true), "pelo menos 1 pendência de operação finalizada");
  assert.doesNotMatch(textoPendencias(2, true), /mais de/);
  assert.equal(complementoPendencias(2, true), TEXTO_FORA_DO_FLUXO);
});

test("contagem parcial sem achados na página: o indicador continua, como verificação incompleta (não zero)", () => {
  const itens = [item("a", "op-1", "NO_PATIO"), item("b", "op-2", "EM_OPERACAO")];
  const p = contarPendenciasFinalizadas(resposta(itens, { total: 600 }));
  assert.deepEqual(p, { situacao: "ok", quantidade: 0, parcial: true });
  assert.equal(deveExibirIndicador(p), true);
  assert.equal(textoPendencias(0, true), TEXTO_VERIFICACAO_INCOMPLETA);
  assert.doesNotMatch(textoPendencias(0, true), /^0|nenhuma/i);
  assert.equal(complementoPendencias(0, true), TEXTO_NAO_CONFERIDAS);
});

test("total igual ao tamanho da página é contagem completa", () => {
  const p = contarPendenciasFinalizadas(resposta([item("a", "op-1", "FINALIZADO")], { total: 1 }));
  assert.equal(p.situacao === "ok" && p.parcial, false);
});
