import type { OperacaoAnteriorResposta, TipoOperacao } from "@/api";
import { normalizarPlaca } from "@/lib/validacao";
import { formatarDuracao } from "@/lib/terminal";

/** Operações por página na seção "Operações anteriores" (padrão do servidor). */
export const TAMANHO_PAGINA_HISTORICO = 20;

/**
 * Placa canônica se o termo de busca PARECE uma placa (5 a 8 letras/dígitos, com ao menos uma
 * letra e um dígito, como no servidor); senão `null`. Só decide se vale consultar o histórico:
 * quem valida e compara de verdade é o servidor. Termos genéricos (transportadora, nome) não
 * disparam consulta.
 */
export function placaParaHistorico(termo: string): string | null {
  const canonica = normalizarPlaca(termo.trim());
  return /^[A-Z0-9]{5,8}$/.test(canonica) &&
    /[A-Z]/.test(canonica) &&
    /\d/.test(canonica)
    ? canonica
    : null;
}

export type ResultadoAnterior =
  "concluida" | "cancelada_antes" | "cancelada_depois";

/** Concluída, cancelada antes de iniciar ou cancelada depois de iniciada (`iniciada_em`). */
export function resultadoAnterior(
  o: Pick<OperacaoAnteriorResposta, "cancelada" | "iniciada_em">,
): ResultadoAnterior {
  if (!o.cancelada) return "concluida";
  return o.iniciada_em ? "cancelada_depois" : "cancelada_antes";
}

export const ROTULO_RESULTADO: Record<ResultadoAnterior, string> = {
  concluida: "Concluída",
  cancelada_antes: "Cancelada antes do início",
  cancelada_depois: "Cancelada após o início",
};

/** Espera até o primeiro início como veio da API; sem início, texto (nunca "0 min"). */
export const rotuloEsperaAnterior = (minutos: number | null) =>
  minutos === null ? "Não iniciada" : formatarDuracao(minutos);

export const ROTULO_TIPO_OPERACAO: Record<TipoOperacao, string> = {
  carga: "Carga",
  descarga: "Descarga",
};

/** Mensagem curta para um termo de busca que não vira consulta de histórico (nunca técnica). */
export function mensagemSemConsultaDeHistorico(termo: string): string {
  return termo.trim()
    ? `“${termo.trim()}” não parece uma placa completa. O histórico é consultado por placa exata, com 5 a 8 letras ou números (ex.: ABC1D23 ou ABC-1D23).`
    : "Busque uma placa completa na barra superior para consultar as operações já liberadas ou canceladas do caminhão.";
}
