import { api } from "../cliente";
import type {
  EstadoOcorrencia,
  FinalizadasNoPeriodoResposta,
  ItemDaFila,
  OcorrenciasResposta,
  PainelResposta,
  RelatorioResposta,
  SeveridadeOcorrencia,
  TipoOcorrencia,
} from "../contrato";

export const consultarFila = () => api.get<ItemDaFila[]>("/queue");

export const consultarPainel = () => api.get<PainelResposta>("/dashboard");

/** Período `[de, ate)` com fuso (ISO 8601), no máximo 366 dias. */
export const consultarRelatorio = (de: string, ate: string) =>
  api.get<RelatorioResposta>("/reports/summary", { consulta: { de, ate } });

/**
 * Só o total de operações liberadas em `[de, ate)` (mesmo `finalizadas` do relatório), sem os
 * demais indicadores. Para leituras frequentes, como a atualização do Terminal; a página
 * Relatórios segue usando `consultarRelatorio`.
 */
export const consultarFinalizadas = (de: string, ate: string) =>
  api.get<FinalizadasNoPeriodoResposta>("/reports/finalized-count", { consulta: { de, ate } });

export interface ConsultaDeOcorrencias {
  estado?: EstadoOcorrencia;
  tipo?: TipoOcorrencia;
  severidade?: SeveridadeOcorrencia;
  operacaoId?: string;
  /** Placa exata, em qualquer grafia (o servidor normaliza). */
  placa?: string;
  /** 1 a 500 (padrão do servidor: 100). */
  limite?: number;
  deslocamento?: number;
}

/**
 * Ocorrências de TODAS as operações, inclusive as já finalizadas (`GET /occurrences`). Qualquer
 * funcionário autenticado consulta; resolver continua sendo `operacoesApi.resolverOcorrencia`
 * (supervisão e administração). As contagens `abertas`/`resolvidas` ignoram o filtro de estado.
 */
export const listarOcorrencias = (c: ConsultaDeOcorrencias = {}, signal?: AbortSignal) =>
  api.get<OcorrenciasResposta>("/occurrences", {
    signal,
    consulta: {
      estado: c.estado,
      tipo: c.tipo,
      severidade: c.severidade,
      operacao_id: c.operacaoId,
      placa: c.placa,
      limite: c.limite,
      deslocamento: c.deslocamento,
    },
  });
