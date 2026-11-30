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

/** Vaga como candidata à entrada de uma operação, com o motivo quando não pode receber. */
export interface OpcaoVaga {
  vaga_id: string;
  codigo: string;
  area: string;
  disponivel: boolean;
  /** Preenchido só quando `disponivel` é false (fato do estado atual, não regra). */
  motivo: string | null;
}

export interface Terminal {
  dashboard: DashboardProposto;
  operacoes: OperacaoProposta[];
  fila: ItemFilaProposto[];
  ocorrencias: OcorrenciaProposta[];
  recursos: RecursosProposta;
  tempos: RelatorioTempos;
  /** A API não tem consulta de docas compatíveis: sempre vazio. */
  compativeis: DocasCompativeis[];
  /** Vagas listadas para cada operação que aguarda entrada. O servidor valida a compatibilidade. */
  entrada: Array<{ operacao_id: string; vagas: OpcaoVaga[] }>;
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

const compararCodigo = (a: string, b: string) => a.localeCompare(b, "pt-BR", { numeric: true });

function motivoVaga(v: RecursosProposta["vagas"][number]): string | null {
  if (v.estado === "OCUPADO") return "Ocupada";
  if (v.estado === "EM_MANUTENCAO") return "Em manutenção";
  if (v.area.interditada) return "Área interditada";
  return v.estado === "LIVRE" ? null : "Indisponível";
}

export function montarTerminal(r: RespostasTerminal, agora: Date): Terminal {
  const recursos = adaptarRecursos(r.recursos);
  const operacoes = r.operacoes.map((o) => adaptarOperacao(o, recursos, agora));
  const porId = new Map(operacoes.map((o) => [o.id, o]));

  const entrada = operacoes
    .filter((o) => o.estado === "AGUARDANDO_ENTRADA")
    .map((o) => ({
      operacao_id: o.id,
      vagas: [...recursos.vagas]
        .sort((a, b) => compararCodigo(a.codigo, b.codigo))
        .map((v): OpcaoVaga => {
          const motivo = motivoVaga(v);
          return { vaga_id: v.id, codigo: v.codigo, area: v.area.nome, disponivel: motivo === null, motivo };
        }),
    }));

  return {
    dashboard: adaptarPainel(r.painel, r.finalizadas.finalizadas),
    operacoes,
    fila: adaptarFila(r.fila, porId),
    ocorrencias: reunirOcorrencias(operacoes),
    recursos,
    tempos: adaptarTempos(),
    compativeis: [],
    entrada,
    funcionarios: r.funcionarios,
    pendenciasFinalizadas: r.pendenciasFinalizadas,
  };
}
