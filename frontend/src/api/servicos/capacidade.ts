import { api } from "../cliente";
import type {
  AlteracaoDeCapacidadeResposta,
  CapacidadeResposta,
  DocasEntrada,
  EquipamentosEntrada,
  TipoRecurso,
  VagasEntrada,
} from "../contrato";

/** Capacidade atual (recursos ATIVOS por grupo e situação). Leitura vale para qualquer usuário autenticado. */
export const obterCapacidade = () => api.get<CapacidadeResposta>("/capacity");

/** Alterações: só ADMINISTRADOR (o servidor responde 403 para as demais funções). */
export const acrescentarVagas = (dados: VagasEntrada) =>
  api.post<AlteracaoDeCapacidadeResposta>("/capacity/slots", dados);
export const acrescentarDocas = (dados: DocasEntrada) =>
  api.post<AlteracaoDeCapacidadeResposta>("/capacity/docks", dados);
export const acrescentarEquipamentos = (dados: EquipamentosEntrada) =>
  api.post<AlteracaoDeCapacidadeResposta>("/capacity/equipment", dados);

/** Desativa (nunca apaga) uma vaga, doca ou equipamento livre. `tipo` na rota: vaga, doca ou equipment. */
export const desativarRecurso = (tipo: Exclude<TipoRecurso, "area">, id: string) =>
  api.post<AlteracaoDeCapacidadeResposta>(`/capacity/${tipo}/${encodeURIComponent(id)}/deactivate`);
