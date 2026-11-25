import type { EstadoCaminhao } from "@/types/terminal";

/** Os oito estados do caminhão, na ordem do fluxo (`EstadoCaminhao` da API). */
export const ESTADOS_ORDEM: readonly EstadoCaminhao[] = [
  "AGUARDANDO_DOCUMENTACAO",
  "AGUARDANDO_INSPECAO",
  "AGUARDANDO_ENTRADA",
  "NO_PATIO",
  "AGUARDANDO_RECURSO",
  "EM_OPERACAO",
  "AGUARDANDO_LIBERACAO",
  "FINALIZADO",
];

/** "A", "A e B", "A, B e C". */
export const juntar = (itens: string[]) =>
  itens.length < 2 ? itens.join("") : `${itens.slice(0, -1).join(", ")} e ${itens.at(-1)}`;

/** Características de carga, na ordem de apresentação (`CaracteristicaCarga` da API). */
export const CARACTERISTICAS = ["comum", "prioritária", "perigosa", "refrigerada", "frágil"] as const;

/**
 * Indicação, ANTES de enviar, da etapa em que a chegada deve cair. É só um rótulo do formulário:
 * o estado real é o que o servidor devolve ao registrar (`FabricaOperacao`).
 */
export const etapaInicialEsperada = (documentacaoRegular: boolean, exigeInspecao: boolean): EstadoCaminhao =>
  !documentacaoRegular ? "AGUARDANDO_DOCUMENTACAO" : exigeInspecao ? "AGUARDANDO_INSPECAO" : "AGUARDANDO_ENTRADA";
