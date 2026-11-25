import { api } from "../cliente";
import type { ItemDaFila, PainelResposta, RelatorioResposta } from "../contrato";

export const consultarFila = () => api.get<ItemDaFila[]>("/queue");

export const consultarPainel = () => api.get<PainelResposta>("/dashboard");

/** Período `[de, ate)` com fuso (ISO 8601), no máximo 366 dias. */
export const consultarRelatorio = (de: string, ate: string) =>
  api.get<RelatorioResposta>("/reports/summary", { consulta: { de, ate } });
