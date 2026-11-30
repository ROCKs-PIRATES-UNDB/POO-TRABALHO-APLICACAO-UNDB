/**
 * Painel "Atenção agora": resumo de prioridades, não a lista completa.
 *
 * `abertas` já chega ordenada da mais grave para a mais leve (crítica, alta, média, baixa;
 * `reunirOcorrencias`). Tomar as primeiras, sem reordenar, entrega as mais graves primeiro e só
 * completa com baixa se faltarem ocorrências mais graves. Nenhuma classificação muda aqui.
 */

export const LIMITE_ATENCAO_AGORA = 5;

/** Tela global de ocorrências (abre em "abertas"). */
export const HREF_TODAS_OCORRENCIAS = "/ocorrencias";

export interface DestaquesDeAtencao<T> {
  /** As ocorrências mostradas, na ordem recebida. */
  exibidas: T[];
  total: number;
  /** Há ocorrências abertas fora da lista (mostrar "Ver todas as ocorrências"). */
  temOcultas: boolean;
}

export function destaquesDeAtencao<T>(abertas: readonly T[], limite: number = LIMITE_ATENCAO_AGORA): DestaquesDeAtencao<T> {
  const exibidas = abertas.slice(0, limite);
  return { exibidas, total: abertas.length, temOcultas: abertas.length > exibidas.length };
}

/** Selo da seção: "5 de 34 abertas" com itens ocultos; "3 abertas" / "1 aberta" caso contrário. */
export function seloDeAtencao(exibidas: number, total: number): string {
  if (total > exibidas) return `${exibidas} de ${total} abertas`;
  return `${total} ${total === 1 ? "aberta" : "abertas"}`;
}
