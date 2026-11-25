import { api } from "../cliente";
import type { AreaResposta, InterdicaoEntrada, RecursosResposta, TipoRecurso } from "../contrato";

export const listarRecursos = () => api.get<RecursosResposta>("/resources");

/** `tipo` do recurso na rota: vaga, doca ou equipment (área não tem manutenção). */
export const alterarManutencao = (tipo: Exclude<TipoRecurso, "area">, id: string, emManutencao: boolean) =>
  api.put<RecursosResposta>(`/resources/${tipo}/${encodeURIComponent(id)}/maintenance`, { em_manutencao: emManutencao });

export const alterarInterdicao = (areaId: string, dados: InterdicaoEntrada) =>
  api.put<AreaResposta>(`/areas/${encodeURIComponent(areaId)}/interdiction`, dados);
