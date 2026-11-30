/**
 * Modelo único que as telas consomem (`Terminal`) e a montagem a partir das respostas da API.
 * Substitui o antigo seletor sobre o motor local: aqui só se junta e se formata o que o
 * servidor devolveu. Nada é persistido no navegador.
 */
import {
  adaptarFila,
  adaptarOperacao,
  adaptarPainel,
  adaptarRecursos,
  adaptarTempos,
  reunirOcorrencias,
} from "@/api/adaptadores";
import type {
  FinalizadasNoPeriodoResposta,
  FuncaoFuncionario,
  ItemDaFila,
  OperacaoResposta,
  PainelResposta,
  RecursosResposta,
} from "@/api/contrato";
import type { PendenciasFinalizadas } from "@/lib/pendencias-finalizadas";
import type { RelatorioTempos } from "@/types/terminal";
import type {
  DashboardProposto,
  DocasCompativeis,
  ItemFilaProposto,
  OcorrenciaProposta,
  OperacaoProposta,
  RecursosProposta,
} from "@/types/terminal-proposto";

export interface Terminal {
  dashboard: DashboardProposto;
  operacoes: OperacaoProposta[];
  fila: ItemFilaProposto[];
  ocorrencias: OcorrenciaProposta[];
  recursos: RecursosProposta;
  tempos: RelatorioTempos;
  /** A API não tem consulta de docas compatíveis: sempre vazio. */
  compativeis: DocasCompativeis[];
  /** Funcionários conhecidos (só o administrador lista todos; os demais veem a si mesmos). */
  funcionarios: Array<{ id: string; nome: string; funcao: FuncaoFuncionario }>;
  /**
   * Ocorrências abertas de operações já finalizadas (indicador secundário do Painel). Não entram
   * em `ocorrencias`, que é só das operações ativas e alimenta "Atenção agora".
   */
  pendenciasFinalizadas: PendenciasFinalizadas;
}

/** Respostas brutas da API que formam uma fotografia do terminal. */
export interface RespostasTerminal {
  recursos: RecursosResposta;
  painel: PainelResposta;
  fila: ItemDaFila[];
  operacoes: OperacaoResposta[];
  finalizadas: FinalizadasNoPeriodoResposta;
  funcionarios: Terminal["funcionarios"];
  pendenciasFinalizadas: PendenciasFinalizadas;
}

export function montarTerminal(r: RespostasTerminal, agora: Date): Terminal {
  const recursos = adaptarRecursos(r.recursos);
  const operacoes = r.operacoes.map((o) => adaptarOperacao(o, recursos, agora));
  const porId = new Map(operacoes.map((o) => [o.id, o]));

  return {
    dashboard: adaptarPainel(r.painel, r.finalizadas.finalizadas),
    operacoes,
    fila: adaptarFila(r.fila, porId),
    ocorrencias: reunirOcorrencias(operacoes),
    recursos,
    tempos: adaptarTempos(),
    compativeis: [],
    funcionarios: r.funcionarios,
    pendenciasFinalizadas: r.pendenciasFinalizadas,
  };
}
