/**
 * Documento do motorista (CPF ou CNH): só apoio de tela. O servidor continua sendo a autoridade e
 * não distingue CPF de CNH; a identidade do documento é a forma canônica (`chaveDoDocumento`),
 * então a máscara nunca muda quem é o motorista.
 */
import { chaveDoDocumento } from "@/lib/motorista-por-documento";

export const AVISO_CPF_INVALIDO = "Se for CPF, confira os números. Se for CNH, pode seguir.";

function digitoVerificador(base: string): number {
  let soma = 0;
  for (let i = 0; i < base.length; i++) soma += Number(base[i]) * (base.length + 1 - i);
  const resto = (soma * 10) % 11;
  return resto === 10 ? 0 : resto;
}

/** CPF válido: 11 dígitos (sem letras), não todos iguais, com os dois dígitos verificadores corretos. */
export function cpfValido(documento: string): boolean {
  const chave = chaveDoDocumento(documento);
  if (!/^\d{11}$/.test(chave) || /^(\d)\1{10}$/.test(chave)) return false;
  const d1 = digitoVerificador(chave.slice(0, 9));
  return d1 === Number(chave[9]) && digitoVerificador(chave.slice(0, 10)) === Number(chave[10]);
}

/** Aplica a máscara 000.000.000-00 SOMENTE a um CPF válido; qualquer outro documento volta como veio. */
export function formatarDocumento(valor: string): string {
  if (!cpfValido(valor)) return valor;
  const c = chaveDoDocumento(valor);
  return `${c.slice(0, 3)}.${c.slice(3, 6)}.${c.slice(6, 9)}-${c.slice(9)}`;
}

/** Aviso NÃO bloqueante: 11 dígitos que não fecham como CPF (pode ser CNH). Caso contrário, `null`. */
export function avisoDoDocumento(valor: string): string | null {
  const chave = chaveDoDocumento(valor);
  return /^\d{11}$/.test(chave) && !cpfValido(valor) ? AVISO_CPF_INVALIDO : null;
}
