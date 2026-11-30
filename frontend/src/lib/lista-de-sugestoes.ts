/**
 * Lógica do campo Transportadora com sugestões: o que mostrar e como o teclado age sobre a lista.
 * Funções puras (sem DOM), para o componente só ligar eventos a elas.
 *
 * O campo é de texto livre: nada aqui obriga a escolher uma sugestão, e o texto digitado nunca é
 * alterado por filtro, fechamento ou navegação. Só a seleção explícita (clique ou Enter sobre uma
 * opção destacada) escreve no campo.
 */

/** Forma de COMPARAÇÃO: sem acento, sem diferenciar caixa, espaços repetidos unificados. */
export const paraBusca = (texto: string): string =>
  texto
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();

/** Sugestões que CONTÊM o texto (correspondência parcial), na ordem recebida. Vazio mostra todas. */
export function filtrarSugestoes(nomes: readonly string[], texto: string): string[] {
  const alvo = paraBusca(texto);
  return nomes.filter((nome) => alvo === "" || paraBusca(nome).includes(alvo));
}

/**
 * O que a lista deve oferecer para o texto atual. Some quando nada corresponde, e também quando
 * a única opção que sobra já é exatamente o que está escrito (não há o que completar).
 */
export function sugestoesVisiveis(nomes: readonly string[], texto: string): string[] {
  const filtradas = filtrarSugestoes(nomes, texto);
  const alvo = paraBusca(texto);
  if (filtradas.length === 1 && alvo !== "" && paraBusca(filtradas[0]) === alvo) return [];
  return filtradas;
}

export interface ContextoDaTecla {
  /** A lista está aberta (campo focado, com opções visíveis e sem ter sido fechada pela pessoa). */
  aberta: boolean;
  /** Quantas opções estão visíveis. */
  total: number;
  /** Opção destacada pelo teclado (`null`: nenhuma; o foco sempre fica no campo). */
  destaque: number | null;
}

export interface ReacaoDaTecla {
  destaque: number | null;
  /** `true`: abrir a lista (só ocorre com a lista fechada por Esc e ainda com opções visíveis). */
  abrir: boolean;
  /** `true`: fechar a lista, sem selecionar nada. */
  fechar: boolean;
  /** Índice da opção a escrever no campo, ou `null` (nenhuma seleção). */
  selecionar: number | null;
  /** `true`: o evento já foi tratado aqui (não submete o formulário nem move o cursor). */
  impedirPadrao: boolean;
  /** `true`: o evento não deve subir (Esc não pode fechar o painel do formulário junto). */
  pararPropagacao: boolean;
}

const NADA = (destaque: number | null): ReacaoDaTecla => ({
  destaque,
  abrir: false,
  fechar: false,
  selecionar: null,
  impedirPadrao: false,
  pararPropagacao: false,
});

/**
 * Teclas do campo (WAI-ARIA combobox com foco sempre no campo):
 * - ↓/↑ destacam a próxima/anterior opção (circular); com a lista fechada por Esc, ↓ a reabre;
 * - Enter seleciona SÓ com uma opção destacada; sem destaque nada é feito aqui, então o Enter segue
 *   o comportamento normal do formulário;
 * - Esc fecha a lista (sem selecionar) e não sobe para o painel; com a lista fechada, não é tratado;
 * - Tab fecha a lista sem selecionar e deixa o foco seguir;
 * - Qualquer outra tecla (letras, Backspace, Home, End, ←, →) fica com o campo de texto.
 */
export function reagirATecla(tecla: string, { aberta, total, destaque }: ContextoDaTecla): ReacaoDaTecla {
  switch (tecla) {
    case "ArrowDown":
      if (total === 0) return NADA(null);
      if (!aberta) return { ...NADA(0), abrir: true, impedirPadrao: true };
      return { ...NADA(destaque === null ? 0 : (destaque + 1) % total), impedirPadrao: true };
    case "ArrowUp":
      if (!aberta || total === 0) return NADA(destaque);
      return { ...NADA(destaque === null ? total - 1 : (destaque - 1 + total) % total), impedirPadrao: true };
    case "Enter":
      if (aberta && destaque !== null && destaque < total) {
        return { ...NADA(null), fechar: true, selecionar: destaque, impedirPadrao: true };
      }
      return NADA(destaque);
    case "Escape":
      if (!aberta) return NADA(destaque);
      return { ...NADA(null), fechar: true, impedirPadrao: true, pararPropagacao: true };
    case "Tab":
      return aberta ? { ...NADA(null), fechar: true } : NADA(destaque);
    default:
      return NADA(destaque);
  }
}
