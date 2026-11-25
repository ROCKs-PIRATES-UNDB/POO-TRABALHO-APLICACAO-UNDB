/** Respostas da API (contrato v1) para os testes. Cada fábrica aceita sobrescritas. */
import type {
  AreaResposta,
  DocaStatus,
  EquipamentoStatus,
  ItemDaFila,
  OcorrenciaResposta,
  OperacaoResposta,
  PainelResposta,
  RecursosResposta,
  RelatorioResposta,
  VagaStatus,
} from "@/api/contrato";

export const AREA: AreaResposta = {
  id: "area-1",
  nome: "Pátio A",
  autorizada_carga_perigosa: false,
  refrigerada: false,
  interditada: false,
  motivo_interdicao: null,
};

export const recursos = (extra: Partial<RecursosResposta> = {}): RecursosResposta => ({
  areas: [AREA, { ...AREA, id: "area-2", nome: "Câmara fria", refrigerada: true }],
  vagas: [
    { id: "v1", codigo: "V01", area_id: "area-1", area_nome: "Pátio A", area_refrigerada: false, estado: "LIVRE", operacao_id: null },
    { id: "v2", codigo: "V02", area_id: "area-1", area_nome: "Pátio A", area_refrigerada: false, estado: "OCUPADO", operacao_id: "op-1" },
    { id: "v10", codigo: "V10", area_id: "area-2", area_nome: "Câmara fria", area_refrigerada: true, estado: "EM_MANUTENCAO", operacao_id: null },
  ] satisfies VagaStatus[],
  docas: [
    { id: "d1", codigo: "D1", area_id: "area-1", area_nome: "Pátio A", tipo: "descarga", estado: "OCUPADO", operacao_id: "op-1" },
    { id: "d2", codigo: "D2", area_id: "area-1", area_nome: "Pátio A", tipo: null, estado: "LIVRE", operacao_id: null },
  ] satisfies DocaStatus[],
  equipamentos: [
    { id: "e1", nome: "EQ-01", aceita_carga_fragil: true, estado: "OCUPADO", operacao_id: "op-1" },
    { id: "e2", nome: "EQ-02", aceita_carga_fragil: false, estado: "DISPONIVEL", operacao_id: null },
  ] satisfies EquipamentoStatus[],
  ...extra,
});

export const ocorrencia = (extra: Partial<OcorrenciaResposta> = {}): OcorrenciaResposta => ({
  id: "oc-1",
  tipo: "CAMINHAO_COM_PROBLEMA",
  descricao: "Pneu furado",
  estado: "ABERTA",
  severidade: "media",
  impacto: "operacao",
  criada_em: "2026-11-25T10:00:00Z",
  resolvida_em: null,
  resolvida_por: null,
  responsavel_id: "u-1",
  recurso_tipo: null,
  recurso_id: null,
  ...extra,
});

export const operacao = (extra: Partial<OperacaoResposta> = {}): OperacaoResposta => ({
  id: "op-1",
  estado: "EM_OPERACAO",
  tipo: "descarga",
  chegada_em: "2026-11-25T09:00:00Z",
  iniciada_em: "2026-11-25T09:30:00Z",
  finalizada_em: null,
  cancelada: false,
  motivo_cancelamento: null,
  documentacao_regular: true,
  exige_inspecao: false,
  caminhao: { id: "c1", placa: "ABC1D23", transportadora: { id: "t0", nome: "Transportadora do cadastro" } },
  transportadora: { id: "t1", nome: "Transportadora da viagem" },
  motorista: { id: "m1", nome: "João", documento: "123456" },
  carga: { descricao: "Paletes", caracteristicas: ["frágil"] },
  vaga: { id: "v2", codigo: "V02", area_id: "area-1", area_nome: "Pátio A", area_refrigerada: false },
  doca: { id: "d1", codigo: "D1", area_id: "area-1", area_nome: "Pátio A" },
  equipamento: { id: "e1", nome: "EQ-01" },
  historico: [],
  inspecoes: [],
  ocorrencias: [],
  responsavel_id: "u-1",
  acoes_permitidas: ["finish", "interrupt"],
  ...extra,
});

export const painel = (extra: Partial<PainelResposta> = {}): PainelResposta => ({
  gerado_em: "2026-11-25T12:00:00Z",
  operacoes_ativas: 3,
  operacoes_por_estado: { EM_OPERACAO: 1, NO_PATIO: 2 },
  fila_tamanho: 2,
  maior_espera_na_fila_minutos: 40,
  vagas: { total: 3, por_estado: { LIVRE: 1, OCUPADO: 1, EM_MANUTENCAO: 1 } },
  docas: { total: 2, por_estado: { LIVRE: 1, OCUPADO: 1 } },
  equipamentos: { total: 2, por_estado: { DISPONIVEL: 1, OCUPADO: 1 } },
  areas_interditadas: 0,
  ocorrencias_abertas: 1,
  ocorrencias_abertas_por_tipo: { CAMINHAO_COM_PROBLEMA: 1 },
  ...extra,
});

export const relatorio = (extra: Partial<RelatorioResposta> = {}): RelatorioResposta => ({
  de: "2026-11-25T03:00:00Z",
  ate: "2026-11-25T12:01:00Z",
  finalizadas: 4,
  concluidas: 3,
  canceladas: 1,
  interrupcoes: 2,
  espera_media_ate_inicio_minutos: 25.5,
  tempo_medio_operado_minutos: null,
  ocorrencias_por_tipo: {},
  ...extra,
});

export const itemFila = (extra: Partial<ItemDaFila> = {}): ItemDaFila => ({
  posicao: 1,
  espera_minutos: 40,
  pontuacao: 40,
  fatores: [
    { origem: "frágil", pontos: 20 },
    { origem: "espera", pontos: 20 },
  ],
  operacao: {
    id: "op-2",
    estado: "NO_PATIO",
    tipo: "carga",
    chegada_em: "2026-11-25T11:20:00Z",
    placa: "XYZ9K88",
    motorista: "Ana",
    transportadora: "T2",
    caracteristicas: ["frágil"],
    ocorrencias_abertas: 0,
    acoes_permitidas: ["start", "interrupt", "cancel"],
  },
  ...extra,
});
