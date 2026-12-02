import { ErroApi } from "@/api/erros";
import { normalizarPlaca } from "./validacao";

/**
 * Erro de envio do formulário de chegada. Um conflito (409, ex.: a placa já tem operação ativa) vale
 * para a placa enviada e `placa` guarda qual foi; os demais (servidor fora do ar, dados inválidos)
 * não dependem da placa e `placa` fica `null`.
 */
export interface ErroDaChegada {
  mensagem: string;
  placa: string | null;
}

export function erroDaChegada(erro: unknown, placaEnviada: string, padrao: string): ErroDaChegada {
  if (erro instanceof ErroApi) {
    return { mensagem: erro.message, placa: erro.conflito ? normalizarPlaca(placaEnviada) : null };
  }
  return { mensagem: padrao, placa: null };
}

/** A mensagem a mostrar agora: um erro ligado à placa some quando a placa digitada deixa de ser a mesma. */
export function mensagemVigenteDaChegada(erro: ErroDaChegada | null, placaAtual: string): string | null {
  if (!erro) return null;
  if (erro.placa !== null && erro.placa !== normalizarPlaca(placaAtual)) return null;
  return erro.mensagem;
}
