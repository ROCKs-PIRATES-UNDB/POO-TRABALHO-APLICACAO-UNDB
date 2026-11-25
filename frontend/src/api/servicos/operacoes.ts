import { api } from "../cliente";
import type {
  CancelamentoEntrada,
  ChegadaEntrada,
  ChegadaResposta,
  DocumentacaoEntrada,
  EntradaNoPatioEntrada,
  EstadoCaminhao,
  InicioResposta,
  InspecaoEntrada,
  InterrupcaoEntrada,
  OcorrenciaEntrada,
  OperacaoResposta,
  OperacaoResumo,
  PrevisaoResposta,
} from "../contrato";

const base = (id: string) => `/operations/${encodeURIComponent(id)}`;

/** Sem `estados`, a API devolve as operações ativas (tudo menos FINALIZADO). */
export const listarOperacoes = (estados?: readonly EstadoCaminhao[]) =>
  api.get<OperacaoResumo[]>("/operations", { consulta: { estado: estados } });

export const consultarOperacao = (id: string) => api.get<OperacaoResposta>(base(id));

export const registrarChegada = (dados: ChegadaEntrada) => api.post<ChegadaResposta>("/operations", dados);

export const validarDocumentacao = (id: string, dados: DocumentacaoEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/documentation`, dados);

export const registrarInspecao = (id: string, dados: InspecaoEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/inspections`, dados);

export const autorizarEntrada = (id: string, dados: EntradaNoPatioEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/yard-entry`, dados);

/** Só OPERADOR. Quando faltar recurso a resposta é 200 com `iniciada=false`. */
export const iniciarOperacao = (id: string) => api.post<InicioResposta>(`${base(id)}/start`);

/** Só OPERADOR. O que seria reservado, sem reservar. */
export const preverAlocacao = (id: string) => api.get<PrevisaoResposta>(`${base(id)}/allocation-preview`);

export const interromperOperacao = (id: string, dados: InterrupcaoEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/interrupt`, dados);

export const cancelarOperacao = (id: string, dados: CancelamentoEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/cancel`, dados);

export const finalizarOperacao = (id: string) => api.post<OperacaoResposta>(`${base(id)}/finish`);

export const liberarCaminhao = (id: string) => api.post<OperacaoResposta>(`${base(id)}/release`);

export const registrarOcorrencia = (id: string, dados: OcorrenciaEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/occurrences`, dados);

export const resolverOcorrencia = (operacaoId: string, ocorrenciaId: string) =>
  api.post<OperacaoResposta>(`${base(operacaoId)}/occurrences/${encodeURIComponent(ocorrenciaId)}/resolve`);
