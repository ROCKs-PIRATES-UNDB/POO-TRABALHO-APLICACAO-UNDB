/**
 * Validação do formulário de chegada, só para orientar quem digita (o servidor valida de novo
 * e é a autoridade: 422 vira mensagem no formulário).
 *
 * Reflete o contrato da API v1 (`ChegadaEntrada`): motorista, documento, placa, transportadora e
 * descrição da carga são obrigatórios; ao menos uma característica; tipo carga ou descarga. A
 * placa canônica tem de 5 a 8 letras/dígitos, com ao menos uma letra e um dígito (B-13): o servidor remove espaço, ponto, sublinhado
 * e hífen e devolve a forma normalizada, que é a que as telas exibem.
 *
 * Limites de tamanho dos textos são só proteção de layout.
 */
import type { NovaOperacao } from "@/store/acoes";

export const LIMITES_TEXTO = {
  placa: 10,
  nome_motorista: 80,
  documento_motorista: 30,
  transportadora: 80,
  descricao_carga: 120,
} as const;

/**
 * Forma TOLERANTE da placa: maiúsculas, só letras e dígitos. "abc-1d23" → "ABC1D23". Serve à busca
 * (Fila, histórico, caminhão conhecido), onde ser permissivo é o desejado. NÃO valida cadastro:
 * para isso use `normalizarPlacaEstrita`.
 */
export const normalizarPlaca = (bruta: string): string => bruta.toUpperCase().replace(/[^A-Z0-9]/g, "");

/**
 * Filtro de busca por placa na Fila: ignora caixa e separadores ("via-1a01" encontra "VIA1A01") e
 * continua casando por trecho. Termo sem letras nem dígitos (ex.: "-") não vira filtro vazio que
 * casa tudo: cai na comparação literal em maiúsculas.
 */
export function placaCombinaComBusca(placa: string, termo: string): boolean {
  const busca = normalizarPlaca(termo);
  return busca
    ? normalizarPlaca(placa).includes(busca)
    : placa.toUpperCase().includes(termo.trim().toUpperCase());
}

/**
 * Forma canônica do SERVIDOR (B-13): maiúsculas e sem espaço, ponto, sublinhado nem hífen. Qualquer
 * outro símbolo permanece, para a validação recusá-lo em vez de ele sumir sem aviso.
 */
export const normalizarPlacaEstrita = (bruta: string): string => bruta.toUpperCase().replace(/[\s._-]/g, "");

/** Mesma regra do servidor: de 5 a 8 letras/dígitos, com ao menos uma letra e um dígito. */
const PLACA_VALIDA = /^(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]{5,8}$/;

export const MENSAGEM_PLACA =
  "Placa inválida: use de 5 a 8 letras ou números, com ao menos uma letra e um número (espaço, hífen e ponto são ignorados).";

/** Dica/contador do campo: caracteres da placa canônica e a regra. */
export const dicaDaPlaca = (bruta: string): string =>
  `${normalizarPlacaEstrita(bruta).length}/8 caracteres: de 5 a 8 letras ou números, com letra e número. Espaço, hífen e ponto são ignorados.`;

export type CampoNovaOperacao =
  | "nome_motorista"
  | "documento_motorista"
  | "placa"
  | "transportadora"
  | "descricao_carga"
  | "caracteristicas"
  | "tipo";

export type ErrosNovaOperacao = Partial<Record<CampoNovaOperacao, string>>;

const obrigatorio: Record<"placa" | "nome_motorista" | "documento_motorista" | "transportadora" | "descricao_carga", string> = {
  placa: "Informe a placa do caminhão.",
  nome_motorista: "Informe o nome do motorista.",
  documento_motorista: "Informe o documento do motorista.",
  transportadora: "Informe a transportadora.",
  descricao_carga: "Informe a descrição da carga.",
};

/** Ordem em que os campos aparecem no formulário (o primeiro erro é o que a ação reporta). */
export const ORDEM_CAMPOS: readonly CampoNovaOperacao[] = [
  "placa",
  "nome_motorista",
  "documento_motorista",
  "transportadora",
  "tipo",
  "descricao_carga",
  "caracteristicas",
];

/** Erros por campo; objeto vazio quando os dados são válidos. */
export function validarNovaOperacao(d: Omit<NovaOperacao, "tipo"> & { tipo: NovaOperacao["tipo"] | "" }): ErrosNovaOperacao {
  const erros: ErrosNovaOperacao = {};

  for (const campo of ["placa", "nome_motorista", "documento_motorista", "transportadora", "descricao_carga"] as const) {
    const valor = d[campo].trim();
    if (!valor) erros[campo] = obrigatorio[campo];
    else if (campo === "placa" && !PLACA_VALIDA.test(normalizarPlacaEstrita(valor))) {
      erros.placa = MENSAGEM_PLACA;
    }
    else if (valor.length > LIMITES_TEXTO[campo]) {
      erros[campo] = `Use no máximo ${LIMITES_TEXTO[campo]} caracteres.`;
    }
  }

  if (d.tipo !== "carga" && d.tipo !== "descarga") erros.tipo = "Informe se a operação é de carga ou de descarga.";
  if (!d.caracteristicas.length) erros.caracteristicas = "Selecione ao menos uma característica da carga.";
  return erros;
}

/** Primeira mensagem de erro na ordem do formulário, ou `null`. */
export function primeiroErro(erros: ErrosNovaOperacao): string | null {
  for (const campo of ORDEM_CAMPOS) if (erros[campo]) return erros[campo]!;
  return null;
}
