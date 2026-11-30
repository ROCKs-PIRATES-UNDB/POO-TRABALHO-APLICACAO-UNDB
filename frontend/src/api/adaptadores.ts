/**
 * Adaptadores: respostas da API (`contrato.ts`) → modelo de exibição (`types/terminal.ts` e
 * `terminal-proposto.ts`). Funções puras, sem regra de negócio: não decidem prioridade,
 * alocação nem compatibilidade (isso é do servidor). Campos que a API não envia ficam `null`.
 */
import type {
  AreaResposta,
  DocaResposta,
  DocaStatus,
  EquipamentoResposta,
  EquipamentoStatus,
  ItemDaFila,
  OcorrenciaResposta,
  OpcoesDeEntradaResposta,
  OperacaoResposta,
  PainelResposta,
  RecursosResposta,
  VagaResposta,
  VagaStatus,
} from "./contrato";
import type {
  EstadoCaminhao,
  FatorFila,
  Ocorrencia,
  Operacao,
  RelatorioTempos,
} from "@/types/terminal";
import type {
  AreaProposta,
  DashboardProposto,
  DocaProposta,
  EtapaFluxo,
  ItemFilaProposto,
  OcorrenciaProposta,
  OpcaoVaga,
  OperacaoProposta,
  RecursosProposta,
  VagaProposta,
} from "@/types/terminal-proposto";
import { ESTADOS_ORDEM } from "@/lib/etapas";

const arredondar = (n: number) => Math.round(n * 100) / 100;
const minutosEntre = (de: string, ate: Date) => Math.max(0, (ate.getTime() - new Date(de).getTime()) / 60_000);

/* ---------- Recursos ---------- */

export function adaptarRecursos(r: RecursosResposta): RecursosProposta {
  const areas = new Map<string, AreaProposta>(r.areas.map((a) => [a.id, { ...a }]));
  const area = (id: string, nome: string): AreaProposta =>
    areas.get(id) ?? { id, nome, autorizada_carga_perigosa: false, refrigerada: false, interditada: false, motivo_interdicao: null };

  const vagas: VagaProposta[] = r.vagas.map((v: VagaStatus) => ({
    id: v.id,
    codigo: v.codigo,
    area: area(v.area_id, v.area_nome),
    estado: v.estado,
    operacao_id: v.operacao_id,
  }));
  const docas: DocaProposta[] = r.docas.map((d: DocaStatus) => ({
    id: d.id,
    codigo: d.codigo,
    area: area(d.area_id, d.area_nome),
    tipo: d.tipo,
    estado: d.estado,
    operacao_id: d.operacao_id,
    // A API não informa previsão de manutenção, interrupção por doca nem restrição: não se inventa.
    manutencao_ate: null,
    interrupcao: null,
    restricao: null,
  }));
  const equipamentos = r.equipamentos.map((q: EquipamentoStatus) => ({
    id: q.id,
    nome: q.nome,
    // A API só informa se aceita carga frágil; os tipos compatíveis são conferidos no servidor.
    tipos_compativeis: [],
    aceita_carga_fragil: q.aceita_carga_fragil,
    estado: q.estado,
    operacao_id: q.operacao_id,
  }));
  return { vagas, docas, equipamentos };
}

/* ---------- Operações ---------- */

type RespostaDeOperacao = Omit<OperacaoResposta, "acoes_permitidas"> & Partial<Pick<OperacaoResposta, "acoes_permitidas">>;

const adaptarOcorrencia = (o: OcorrenciaResposta): Ocorrencia => ({
  id: o.id,
  tipo: o.tipo,
  descricao: o.descricao,
  responsavel_id: o.responsavel_id,
  criada_em: o.criada_em,
  estado: o.estado,
  resolvida_em: o.resolvida_em,
  resolvida_por: o.resolvida_por,
  severidade: o.severidade,
  impacto: o.impacto,
  recurso_tipo: o.recurso_tipo,
  recurso_id: o.recurso_id,
});

/**
 * Instante do cancelamento de uma operação cancelada após o início: o último evento do histórico
 * que levou a operação a AGUARDANDO_LIBERACAO. Não usa a liberação (FINALIZADO), que pode ocorrer bem depois.
 */
function instanteDoCancelamento(historico: OperacaoResposta["historico"] | undefined): Date | null {
  const evento = [...(historico ?? [])].reverse().find((e) => e.estado_novo === "AGUARDANDO_LIBERACAO");
  return evento ? new Date(evento.ocorrido_em) : null;
}

/**
 * `tempos_minutos`: espera até iniciar (ou agora) e tempo em operação até finalizar (ou agora).
 * Operação histórica cancelada após o início (cancelada, FINALIZADO, sem `finalizada_em`) termina no instante
 * do cancelamento; sem esse instante, o tempo operado fica 0 (oculto na UI) em vez de crescer com o relógio.
 */
export function temposMinutos(
  op: Pick<OperacaoResposta, "chegada_em" | "iniciada_em" | "finalizada_em"> &
    Partial<Pick<OperacaoResposta, "cancelada" | "estado" | "historico">>,
  agora: Date,
): Operacao["tempos_minutos"] {
  const fimEspera = op.iniciada_em ? new Date(op.iniciada_em) : agora;
  const canceladaEncerrada = op.cancelada === true && op.estado === "FINALIZADO" && !op.finalizada_em;
  let operacao = 0;
  if (op.iniciada_em) {
    if (canceladaEncerrada) {
      const fim = instanteDoCancelamento(op.historico);
      operacao = fim ? Math.max(0, arredondar(minutosEntre(op.iniciada_em, fim))) : 0;
    } else {
      const fimOperacao = op.finalizada_em ? new Date(op.finalizada_em) : agora;
      operacao = arredondar(minutosEntre(op.iniciada_em, fimOperacao));
    }
  }
  return { espera: arredondar(minutosEntre(op.chegada_em, fimEspera)), operacao };
}

export function adaptarOperacao(r: RespostaDeOperacao, recursos: RecursosProposta, agora: Date): OperacaoProposta {
  const vaga = (v: VagaResposta | null) => (v ? (recursos.vagas.find((x) => x.id === v.id) ?? vagaDe(v)) : null);
  const doca = (d: DocaResposta | null) => (d ? (recursos.docas.find((x) => x.id === d.id) ?? docaDe(d)) : null);
  const equipamento = (e: EquipamentoResposta | null) =>
    e
      ? (recursos.equipamentos.find((x) => x.id === e.id) ?? {
          id: e.id,
          nome: e.nome,
          tipos_compativeis: [],
          aceita_carga_fragil: false,
          estado: "OCUPADO" as const,
          operacao_id: r.id,
        })
      : null;

  return {
    id: r.id,
    caminhao: {
      id: r.caminhao.id,
      placa: r.caminhao.placa,
      motorista: r.motorista,
      transportadora: r.transportadora,
    },
    carga: r.carga,
    tipo: r.tipo,
    chegada_em: r.chegada_em,
    estado: r.estado,
    documentacao_regular: r.documentacao_regular,
    vaga: vaga(r.vaga),
    doca: doca(r.doca),
    equipamento: equipamento(r.equipamento),
    funcionario_responsavel_id: r.responsavel_id,
    iniciada_em: r.iniciada_em,
    finalizada_em: r.finalizada_em,
    cancelada: r.cancelada,
    motivo_cancelamento: r.motivo_cancelamento,
    historico: r.historico,
    ocorrencias: r.ocorrencias.map(adaptarOcorrencia),
    inspecoes: r.inspecoes,
    acoes_permitidas: r.acoes_permitidas ?? [],
    tempos_minutos: temposMinutos(r, agora),
    duracao_estimada_minutos: null,
  };
}

const areaMinima = (id: string, nome: string, refrigerada = false): AreaProposta => ({
  id,
  nome,
  autorizada_carga_perigosa: false,
  refrigerada,
  interditada: false,
  motivo_interdicao: null,
});

function vagaDe(v: VagaResposta): VagaProposta {
  return { id: v.id, codigo: v.codigo, area: areaMinima(v.area_id, v.area_nome, v.area_refrigerada), estado: "OCUPADO", operacao_id: null };
}

function docaDe(d: DocaResposta): DocaProposta {
  return {
    id: d.id,
    codigo: d.codigo,
    area: areaMinima(d.area_id, d.area_nome),
    tipo: null,
    estado: "OCUPADO",
    operacao_id: null,
    manutencao_ate: null,
    interrupcao: null,
    restricao: null,
  };
}

/* ---------- Ocorrências ---------- */

const ORDEM_SEVERIDADE = ["baixa", "media", "alta", "critica"] as const;

/** Ocorrências de todas as operações carregadas, mais graves primeiro; empate pela mais antiga. */
export function reunirOcorrencias(operacoes: ReadonlyArray<Pick<OperacaoProposta, "id" | "ocorrencias">>): OcorrenciaProposta[] {
  return operacoes
    .flatMap((op) =>
      op.ocorrencias.map(
        (o): OcorrenciaProposta => ({
          ...o,
          operacao_id: op.id,
          // A API não envia título curto, operações afetadas nem métrica de impacto.
          titulo: "",
          operacoes_afetadas: [{ operacao_id: op.id, severidade: o.severidade }],
          metrica_impacto: null,
        }),
      ),
    )
    .sort(
      (a, b) =>
        ORDEM_SEVERIDADE.indexOf(b.severidade) - ORDEM_SEVERIDADE.indexOf(a.severidade) ||
        Date.parse(a.criada_em) - Date.parse(b.criada_em),
    );
}

/* ---------- Fila ---------- */

/** `origem` é o nome da característica da carga ou "espera" (`FatorResposta`). */
export function adaptarFila(
  itens: readonly ItemDaFila[],
  operacoes: ReadonlyMap<string, Pick<OperacaoProposta, "carga">>,
): ItemFilaProposto[] {
  return itens.map((i) => {
    const fatores: FatorFila[] = i.fatores.map((f) =>
      f.origem === "espera"
        ? { tipo: "tempo_espera", minutos: i.espera_minutos, pontos: f.pontos }
        : { tipo: "caracteristica", caracteristica: f.origem as FatorFila extends { caracteristica: infer C } ? C : never, peso: f.pontos },
    );
    return {
      operacao_id: i.operacao.id,
      placa: i.operacao.placa,
      carga: operacoes.get(i.operacao.id)?.carga ?? { descricao: "", caracteristicas: i.operacao.caracteristicas },
      estado: i.operacao.estado,
      posicao: i.posicao,
      espera_minutos: i.espera_minutos,
      pontuacao: i.pontuacao,
      fatores,
      // A API não explica por que o caminhão ainda espera.
      motivo_espera: null,
    };
  });
}

/* ---------- Painel e relatório ---------- */

export function adaptarPainel(p: PainelResposta, finalizadosHoje: number): DashboardProposto {
  const por_estado = Object.fromEntries(
    ESTADOS_ORDEM.map((e): [EstadoCaminhao, number] => [e, e === "FINALIZADO" ? finalizadosHoje : (p.operacoes_por_estado[e] ?? 0)]),
  ) as Record<EstadoCaminhao, number>;
  const recursos = (r: PainelResposta["vagas"]) => ({
    LIVRE: r.por_estado.LIVRE ?? 0,
    DISPONIVEL: r.por_estado.DISPONIVEL ?? 0,
    OCUPADO: r.por_estado.OCUPADO ?? 0,
    EM_MANUTENCAO: r.por_estado.EM_MANUTENCAO ?? 0,
  });
  const etapas: EtapaFluxo[] = ESTADOS_ORDEM.map((estado) => ({
    estado,
    quantidade: por_estado[estado],
    media_minutos: null, // a API não informa média por etapa
    faixa_espera: estado === "AGUARDANDO_RECURSO" && por_estado[estado] > 0 ? "atencao" : "normal",
  }));
  return {
    total_operacoes: p.operacoes_ativas + finalizadosHoje,
    por_estado,
    recursos: { vagas: recursos(p.vagas), docas: recursos(p.docas), equipamentos: recursos(p.equipamentos) },
    etapas,
    finalizados_hoje: finalizadosHoje,
  };
}

/**
 * Vagas da entrada de uma operação, na ordem do servidor. Só estrutura os campos: quem decide se a
 * vaga serve à carga, e por quê, é o servidor (`disponivel`/`motivo`).
 */
export const adaptarOpcoesDeEntrada = (r: OpcoesDeEntradaResposta): OpcaoVaga[] =>
  r.vagas.map((v) => ({
    vaga_id: v.vaga_id,
    codigo: v.codigo,
    area: v.area,
    disponivel: v.disponivel,
    motivo: v.motivo,
  }));

export const adaptarTempos = (): RelatorioTempos => ({ media_por_etapa_minutos: {} });

export type { AreaResposta };
