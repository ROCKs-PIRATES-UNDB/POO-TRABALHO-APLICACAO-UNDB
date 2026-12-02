/**
 * Validação dos formulários de funcionário (cadastro e acesso) e de senha. Só espelha os limites
 * da API para avisar antes do envio; o servidor valida de novo.
 */
export const MINIMO_SENHA = 12;
export const MAXIMO_SENHA = 128;

export const erroSenha = (senha: string): string | undefined =>
  senha.length < MINIMO_SENHA || senha.length > MAXIMO_SENHA
    ? `A senha deve ter de ${MINIMO_SENHA} a ${MAXIMO_SENHA} caracteres.`
    : undefined;

/** Campos que podem ser recusados, na ordem em que aparecem nos formulários. */
export const ORDEM_DE_CAMPOS = ["nome", "login", "senha"] as const;
export type CampoDeAcesso = (typeof ORDEM_DE_CAMPOS)[number];
export type ErrosDeAcesso = Partial<Record<CampoDeAcesso, string>>;

/** Quais campos o formulário tem (`true`); os demais não são validados. */
export type CamposExigidos = Partial<Record<CampoDeAcesso, boolean>>;

export function errosDeAcesso(
  valores: { nome?: string; login?: string; senha?: string },
  exigidos: CamposExigidos,
): ErrosDeAcesso {
  const erros: ErrosDeAcesso = {};
  if (exigidos.nome && !(valores.nome ?? "").trim()) erros.nome = "Informe o nome.";
  if (exigidos.login && !(valores.login ?? "").trim()) erros.login = "Informe o login.";
  if (exigidos.senha) {
    const senha = erroSenha(valores.senha ?? "");
    if (senha) erros.senha = senha;
  }
  return erros;
}

/** O primeiro campo recusado, para onde o foco vai ao confirmar com erro. */
export const primeiroCampoComErro = (erros: ErrosDeAcesso): CampoDeAcesso | null =>
  ORDEM_DE_CAMPOS.find((c) => erros[c]) ?? null;
