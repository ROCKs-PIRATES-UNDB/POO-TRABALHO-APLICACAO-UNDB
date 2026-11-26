/**
 * Apresentação da gestão global de ocorrências (E6.2). Só prepara a consulta e os textos: quem
 * consulta é `gestaoApi.listarOcorrencias`, quem resolve é o servidor (supervisão e administração).
 * Nada aqui decide regra de negócio nem preenche o que a API não informa.
 */
import type {
  EstadoOcorrencia,
  OcorrenciaGlobalResposta,
  OcorrenciasResposta,
  OperacaoDaOcorrencia,
  TipoRecurso,
} from "@/api/contrato";
import type { ConsultaDeOcorrencias } from "@/api/servicos/gestao";
import { etapaLonga } from "./terminal";

/** Aba da tela: um estado de ocorrência ou todas. */
export type FiltroEstado = EstadoOcorrencia | "todas";

export const FILTROS: ReadonlyArray<{ valor: FiltroEstado; rotulo: string }> = [
  { valor: "ABERTA", rotulo: "Abertas" },
  { valor: "RESOLVIDA", rotulo: "Resolvidas" },
  { valor: "todas", rotulo: "Todas" },
];

export const FILTRO_PADRAO: FiltroEstado = "ABERTA";

/** Lê `?estado=` da URL; qualquer valor desconhecido volta para o padrão (abertas). */
export const lerFiltroEstado = (valor: string | undefined | null): FiltroEstado =>
  valor === "RESOLVIDA" || valor === "todas" ? valor : FILTRO_PADRAO;

/** Tamanho da primeira página e de cada "Mostrar mais". O servidor aceita no máximo 500. */
export const LIMITE_INICIAL = 50;
export const PASSO_DO_LIMITE = 50;
export const LIMITE_MAXIMO = 500;

export const proximoLimite = (limite: number): number => Math.min(limite + PASSO_DO_LIMITE, LIMITE_MAXIMO);

export const consultaDoFiltro = (filtro: FiltroEstado, limite: number): ConsultaDeOcorrencias => ({
  estado: filtro === "todas" ? undefined : filtro,
  limite,
});

/** Quantas ocorrências a aba tem (o servidor conta abertas e resolvidas à parte do filtro). */
export function contagemDaAba(pagina: Pick<OcorrenciasResposta, "abertas" | "resolvidas">, filtro: FiltroEstado): number {
  if (filtro === "ABERTA") return pagina.abertas;
  if (filtro === "RESOLVIDA") return pagina.resolvidas;
  return pagina.abertas + pagina.resolvidas;
}

export const haMaisParaMostrar = (pagina: Pick<OcorrenciasResposta, "itens" | "total">): boolean =>
  pagina.itens.length < pagina.total;

/** A consulta já pediu o máximo que o servidor entrega e ainda há mais ocorrências. */
export const atingiuOLimite = (pagina: Pick<OcorrenciasResposta, "itens" | "total">, limite: number): boolean =>
  limite >= LIMITE_MAXIMO && haMaisParaMostrar(pagina);

/** Operação finalizada não aparece mais na Fila: não há painel para onde levar. */
export const operacaoFinalizada = (op: Pick<OperacaoDaOcorrencia, "estado">): boolean => op.estado === "FINALIZADO";

/** "Finalizado", "Finalizado (cancelada)", "No pátio"... com o texto das etapas do fluxo. */
export const rotuloDaOperacao = (op: Pick<OperacaoDaOcorrencia, "estado" | "cancelada">): string =>
  `${etapaLonga(op.estado)}${op.cancelada ? " (cancelada)" : ""}`;

export const MENSAGEM_VAZIA: Record<FiltroEstado, string> = {
  ABERTA: "Nenhuma ocorrência aberta no momento. As já resolvidas continuam consultáveis em “Resolvidas”.",
  RESOLVIDA: "Nenhuma ocorrência resolvida até agora.",
  todas: "Nenhuma ocorrência registrada no terminal.",
};

/** Procura a ocorrência selecionada na página carregada. */
export const acharOcorrencia = (
  pagina: Pick<OcorrenciasResposta, "itens"> | null,
  id: string | undefined | null,
): OcorrenciaGlobalResposta | undefined => (id && pagina ? pagina.itens.find((i) => i.ocorrencia.id === id) : undefined);

/** A API informa o tipo e o id do recurso afetado, não o código dele: só o tipo é exibido. */
export const ROTULO_TIPO_RECURSO: Record<TipoRecurso, string> = {
  area: "Área",
  vaga: "Vaga",
  doca: "Doca",
  equipment: "Equipamento",
};
