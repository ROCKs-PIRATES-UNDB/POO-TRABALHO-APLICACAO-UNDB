import type { Ocorrencia } from "@/types/terminal";

/**
 * Ocorrências abertas de uma operação que a pessoa precisa ver antes de liberar o caminhão.
 * Liberar não resolve ocorrências: elas continuam abertas em Ocorrências. A ocorrência de
 * cancelamento fica de fora porque o diálogo já informa o cancelamento e o motivo.
 */
export function ocorrenciasAbertasNaLiberacao<T extends Pick<Ocorrencia, "tipo" | "estado">>(
  ocorrencias: readonly T[],
): T[] {
  return ocorrencias.filter((o) => o.estado === "ABERTA" && o.tipo !== "CANCELAMENTO");
}

export const avisoDeOcorrenciasAbertas = (quantidade: number): string =>
  quantidade === 1
    ? "Esta operação tem 1 ocorrência aberta. Liberar o caminhão não a resolve: ela continua aberta em Ocorrências."
    : `Esta operação tem ${quantidade} ocorrências abertas. Liberar o caminhão não as resolve: elas continuam abertas em Ocorrências.`;
