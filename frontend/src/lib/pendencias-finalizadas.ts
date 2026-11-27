/**
 * Indicador secundário do Painel: ocorrências ABERTAS de operações já FINALIZADAS.
 *
 * Elas não entram em "Atenção agora" (que é só das operações ativas); aqui só se conta e se
 * descreve o que o servidor devolveu em `GET /occurrences`. Quem lista e resolve é a tela
 * `/ocorrencias`. Nada daqui decide regra de negócio.
 */
import type { OcorrenciasResposta } from "@/api/contrato";
import type { ConsultaDeOcorrencias } from "@/api/servicos/gestao";
import { LIMITE_MAXIMO, operacaoFinalizada } from "./ocorrencias-globais";

/**
 * - `ok`: contagem lida do servidor. `parcial` quando há mais abertas do que o servidor devolve de
 *   uma vez (a contagem é, então, um mínimo).
 * - `indisponivel`: a consulta falhou. NUNCA equivale a zero.
 */
export type PendenciasFinalizadas =
  | { situacao: "ok"; quantidade: number; parcial: boolean }
  | { situacao: "indisponivel" };

/** Destino do indicador: a tela global, onde as pendências são consultadas e resolvidas. */
export const HREF_PENDENCIAS = "/ocorrencias";

/** Mesma consulta da aba "Abertas" da tela global, no tamanho máximo de página do servidor. */
export const CONSULTA_PENDENCIAS: ConsultaDeOcorrencias = { estado: "ABERTA", limite: LIMITE_MAXIMO };

/**
 * Conta ocorrências (não operações) abertas cuja operação está FINALIZADA. A contagem vem da mesma
 * resposta que lista os itens, então não há subtração entre consultas feitas em instantes
 * diferentes.
 */
export function contarPendenciasFinalizadas(resposta: OcorrenciasResposta): PendenciasFinalizadas {
  const quantidade = resposta.itens.filter(
    (i) => i.ocorrencia.estado === "ABERTA" && operacaoFinalizada(i.operacao),
  ).length;
  return { situacao: "ok", quantidade, parcial: resposta.total > resposta.itens.length };
}

/**
 * Lê as pendências sem nunca propagar falha: o Painel principal não depende desta consulta e uma
 * falha vira `indisponivel`, não zero.
 */
export async function lerPendenciasFinalizadas(
  consultar: (c: ConsultaDeOcorrencias) => Promise<OcorrenciasResposta>,
): Promise<PendenciasFinalizadas> {
  try {
    return contarPendenciasFinalizadas(await consultar(CONSULTA_PENDENCIAS));
  } catch {
    return { situacao: "indisponivel" };
  }
}

/**
 * Texto do indicador.
 * - Contagem completa: "1 pendência de operação finalizada" / "3 pendências de operações finalizadas".
 * - Contagem parcial (o servidor tem mais abertas do que a página trouxe): o que foi achado é um
 *   mínimo comprovado, então "pelo menos N" (nunca "N" exato nem "mais de N").
 * - Parcial sem nenhuma achada: não é "zero", é verificação incompleta.
 */
export function textoPendencias(quantidade: number, parcial = false): string {
  if (parcial && quantidade === 0) return TEXTO_VERIFICACAO_INCOMPLETA;
  const singular = quantidade === 1;
  const numero = parcial ? `pelo menos ${quantidade}` : String(quantidade);
  return singular
    ? `${numero} pendência de operação finalizada`
    : `${numero} pendências de operações finalizadas`;
}

/** Complemento do indicador: o que a contagem não cobre (parcial sem achados) ou onde ela não entra. */
export const complementoPendencias = (quantidade: number, parcial: boolean): string =>
  parcial && quantidade === 0 ? TEXTO_NAO_CONFERIDAS : TEXTO_FORA_DO_FLUXO;

export const TEXTO_VERIFICACAO_INCOMPLETA = "Pendências de operações finalizadas não verificadas por completo";
export const TEXTO_NAO_CONFERIDAS = "Há mais ocorrências abertas do que o Painel consegue conferir.";
export const TEXTO_FORA_DO_FLUXO = "Não fazem parte do fluxo operacional atual.";

export const TEXTO_PENDENCIAS_INDISPONIVEL =
  "Não foi possível verificar as pendências de operações finalizadas.";

/**
 * O indicador existe com pelo menos uma pendência, ou quando a leitura foi parcial (zero achadas
 * numa página incompleta não prova ausência) e, ainda, na falha (aviso discreto). Só some quando a
 * contagem é completa e zero.
 */
export const deveExibirIndicador = (p: PendenciasFinalizadas): boolean =>
  p.situacao === "ok" ? p.quantidade > 0 || p.parcial : true;
