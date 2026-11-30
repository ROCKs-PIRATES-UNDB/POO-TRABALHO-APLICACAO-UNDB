import type { FuncaoFuncionario, FuncionarioResposta } from "@/api";
import { paraBusca } from "./lista-de-sugestoes";

/** Filtros da lista de funcionários. Vazio (`""`/`"todas"`/`"todos"`) significa "sem filtro". */
export interface FiltrosFuncionarios {
  nome: string;
  funcao: FuncaoFuncionario | "todas";
  habilitacao: "todas" | "carga" | "descarga" | "nenhuma";
  situacao: "todos" | "ativos" | "inativos";
}

export const FILTROS_VAZIOS: FiltrosFuncionarios = {
  nome: "",
  funcao: "todas",
  habilitacao: "todas",
  situacao: "todos",
};

/** Há algum filtro aplicado? (o nome só conta se tiver algo além de espaços) */
export const temFiltroAtivo = (f: FiltrosFuncionarios): boolean =>
  paraBusca(f.nome) !== "" || f.funcao !== "todas" || f.habilitacao !== "todas" || f.situacao !== "todos";

/**
 * Aplica busca por nome (parcial, sem acento nem diferença de caixa) e os filtros de função,
 * habilitação e situação, todos combinados por AND. Mantém a ordem recebida e não altera a lista.
 */
export function filtrarFuncionarios(lista: readonly FuncionarioResposta[], f: FiltrosFuncionarios): FuncionarioResposta[] {
  const alvo = paraBusca(f.nome);
  return lista.filter((x) => {
    if (alvo !== "" && !paraBusca(x.nome).includes(alvo)) return false;
    if (f.funcao !== "todas" && x.funcao !== f.funcao) return false;
    if (f.habilitacao === "nenhuma" ? x.habilitacoes.length > 0 : f.habilitacao !== "todas" && !x.habilitacoes.includes(f.habilitacao))
      return false;
    if (f.situacao === "ativos" && !x.ativo) return false;
    if (f.situacao === "inativos" && x.ativo) return false;
    return true;
  });
}
