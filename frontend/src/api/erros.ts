/**
 * Erro de uma chamada à API. Todo o resto do Front-end trata falhas por esta classe:
 * `mensagem` é sempre um texto pronto para mostrar a pessoas.
 *
 * Contrato (`docs/contrato-api-v1-frontend.md`, seção 6): `{"codigo", "detail"}`; erros de
 * validação do corpo (422) vêm como `{"detail": [{type, loc, msg}]}`.
 */
export type CodigoErro =
  | "NAO_AUTENTICADO"
  | "PERMISSAO_NEGADA"
  | "NAO_ENCONTRADO"
  | "DADO_INVALIDO"
  | "REGRA_VIOLADA"
  | "CONFLITO_DE_CONCORRENCIA"
  | "BANCO_NAO_CONFIGURADO"
  | "BANCO_INDISPONIVEL"
  | "AUTENTICACAO_NAO_CONFIGURADA"
  /** Só do Front: o servidor não respondeu (rede, CORS, servidor desligado). */
  | "INDISPONIVEL"
  /** Só do Front: resposta que não segue o contrato. */
  | "RESPOSTA_INESPERADA"
  | "DESCONHECIDO";

export class ErroApi extends Error {
  constructor(
    readonly status: number,
    readonly codigo: CodigoErro,
    mensagem: string,
  ) {
    super(mensagem);
    this.name = "ErroApi";
  }

  /** 401: sessão ausente, vencida ou invalidada. */
  get naoAutenticado() {
    return this.status === 401;
  }
  /** 403: a função não pode a ação (esconder ou desabilitar). */
  get semPermissao() {
    return this.status === 403;
  }
  /** 409: conflito de estado ou de regra (mostrar a mensagem). */
  get conflito() {
    return this.status === 409;
  }
  /** Servidor inalcançável ou fora do ar. */
  get indisponivel() {
    return this.status === 0 || this.status >= 502;
  }
}

const MENSAGEM_PADRAO: Record<number, string> = {
  401: "Sua sessão expirou. Entre novamente.",
  403: "Você não tem permissão para esta ação.",
  404: "Registro não encontrado.",
  422: "Os dados informados são inválidos.",
  503: "O servidor não está configurado para esta operação.",
};

const CODIGOS: ReadonlySet<string> = new Set<CodigoErro>([
  "NAO_AUTENTICADO",
  "PERMISSAO_NEGADA",
  "NAO_ENCONTRADO",
  "DADO_INVALIDO",
  "REGRA_VIOLADA",
  "CONFLITO_DE_CONCORRENCIA",
  "BANCO_NAO_CONFIGURADO",
  "BANCO_INDISPONIVEL",
  "AUTENTICACAO_NAO_CONFIGURADA",
]);

export const erroIndisponivel = () =>
  new ErroApi(0, "INDISPONIVEL", "Não foi possível falar com o servidor. Verifique a conexão e tente novamente.");

/** Constrói o erro a partir do status e do corpo (já lido) de uma resposta não 2xx. */
export function erroDaResposta(status: number, corpo: unknown): ErroApi {
  const obj = corpo && typeof corpo === "object" ? (corpo as Record<string, unknown>) : {};
  const codigo = typeof obj.codigo === "string" && CODIGOS.has(obj.codigo) ? (obj.codigo as CodigoErro) : null;
  let mensagem: string | null = null;

  if (typeof obj.detail === "string") mensagem = obj.detail;
  else if (Array.isArray(obj.detail)) {
    const msgs = obj.detail
      .map((d) => (d && typeof d === "object" && typeof (d as { msg?: unknown }).msg === "string" ? (d as { msg: string }).msg : null))
      .filter((m): m is string => !!m);
    if (msgs.length) mensagem = `Dados inválidos: ${msgs.join("; ")}.`;
  }

  return new ErroApi(
    status,
    codigo ?? (status === 401 ? "NAO_AUTENTICADO" : status === 403 ? "PERMISSAO_NEGADA" : "DESCONHECIDO"),
    mensagem ?? MENSAGEM_PADRAO[status] ?? (status >= 500 ? "Erro no servidor. Tente novamente em instantes." : "Não foi possível concluir a ação."),
  );
}

/** Mensagem para mostrar a pessoas, a partir de qualquer erro capturado. */
export function mensagemDeErro(erro: unknown, padrao: string): string {
  return erro instanceof ErroApi ? erro.message : padrao;
}
