import { api } from "../cliente";
import type {
  CancelamentoEntrada,
  ChegadaEntrada,
  ChegadaResposta,
  DescricoesDeCargaResposta,
  DocumentacaoEntrada,
  EntradaNoPatioEntrada,
  EstadoCaminhao,
  InicioResposta,
  InspecaoEntrada,
  InterrupcaoEntrada,
  OcorrenciaEntrada,
  OperacaoResposta,
  OperacaoResumo,
  OperacoesAnterioresResposta,
  OpcoesDeEntradaResposta,
  PrevisaoResposta,
} from "../contrato";

const base = (id: string) => `/operations/${encodeURIComponent(id)}`;

/** Sem `estados`, a API devolve as operações ativas (tudo menos FINALIZADO). */
export const listarOperacoes = (estados?: readonly EstadoCaminhao[]) =>
  api.get<OperacaoResumo[]>("/operations", { consulta: { estado: estados } });

/**
 * O detalhe (`OperacaoResposta`, o mesmo de `consultarOperacao`) de TODAS as operações ativas, em
 * uma só chamada (`GET /operations/active-details`). É o que carrega o Terminal; evita um
 * `GET /operations/{id}` por operação. As ativas e a ordem são as de `listarOperacoes()`.
 */
export const listarDetalhesDasOperacoesAtivas = () => api.get<OperacaoResposta[]>("/operations/active-details");

/**
 * Até 50 descrições de carga já usadas (`GET /operations/cargo-descriptions`), só leitura, para
 * SUGERIR no campo Descrição da carga. Sem parâmetros: quais entram e em que ordem (mais usadas
 * primeiro, só operações não canceladas, grafia original mais recente) é do servidor; o filtro pelo
 * texto digitado é local. Sem histórico volta `{ descricoes: [] }` com HTTP 200. Exige a permissão
 * de registrar chegada.
 */
export const listarDescricoesDeCarga = (signal?: AbortSignal) =>
  api.get<DescricoesDeCargaResposta>("/operations/cargo-descriptions", { signal });

/**
 * Operações já liberadas (concluídas ou canceladas) de UMA placa, mais recentes primeiro
 * (`GET /operations/history`). Placa exata, em qualquer grafia; padrão de 20 por página, até 100.
 */
export const listarOperacoesAnteriores = (
  placa: string,
  pagina: { limite?: number; deslocamento?: number } = {},
  signal?: AbortSignal,
) =>
  api.get<OperacoesAnterioresResposta>("/operations/history", {
    signal,
    consulta: { placa, limite: pagina.limite, deslocamento: pagina.deslocamento },
  });

export const consultarOperacao = (id: string) => api.get<OperacaoResposta>(base(id));

export const registrarChegada = (dados: ChegadaEntrada) => api.post<ChegadaResposta>("/operations", dados);

export const validarDocumentacao = (id: string, dados: DocumentacaoEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/documentation`, dados);

export const registrarInspecao = (id: string, dados: InspecaoEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/inspections`, dados);

export const autorizarEntrada = (id: string, dados: EntradaNoPatioEntrada) =>
  api.post<OperacaoResposta>(`${base(id)}/yard-entry`, dados);

/**
 * Vagas e se a carga desta operação pode entrar em cada uma agora (com o motivo quando não pode).
 * Só leitura e sem reserva: quem decide é `autorizarEntrada`. 409 se a operação não está
 * liberada para entrada.
 */
export const opcoesDeEntrada = (id: string, signal?: AbortSignal) =>
  api.get<OpcoesDeEntradaResposta>(`${base(id)}/yard-entry-options`, { signal });

/** Só OPERADOR. Quando faltar recurso a resposta é 200 com `iniciada=false`. */
export const iniciarOperacao = (id: string) => api.post<InicioResposta>(`${base(id)}/start`);

/** Só OPERADOR. O que seria reservado, sem reservar. */
export const preverAlocacao = (id: string, signal?: AbortSignal) =>
  api.get<PrevisaoResposta>(`${base(id)}/allocation-preview`, { signal });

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
