/**
 * CONTRATO DA API v1 — GERADO. NÃO EDITE.
 * Fonte: server/docs/openapi-v1.json. Para atualizar: `npm run contrato`.
 * Instantes (`*_em`, `de`, `ate`) são strings ISO 8601; ids são UUID em string.
 */

export type AcaoOperacao = "documentation" | "inspection" | "yard-entry" | "start" | "interrupt" | "cancel" | "finish" | "release";

export interface AcessoCriarEntrada {
  login: string;
  senha: string;
}

export interface AlteracaoDeCapacidadeResposta {
  afetados: string[];
  capacidade: CapacidadeResposta;
}

export interface AreaResposta {
  autorizada_carga_perigosa: boolean;
  id: string;
  interditada: boolean;
  motivo_interdicao: string | null;
  nome: string;
  refrigerada: boolean;
}

export interface BuscaDeMotoristaResposta {
  motorista: MotoristaResposta | null;
}

export interface CaminhaoQueMaisEsperouResposta {
  espera_total_minutos: number;
  maior_espera_minutos: number;
  operacoes: number;
  placa: string;
}

export interface CaminhaoResposta {
  id: string;
  placa: string;
  transportadora: TransportadoraResposta;
}

export interface CancelamentoEntrada {
  motivo: string;
}

export interface CapacidadeResposta {
  docas: ContagemResposta;
  empilhadeiras: ContagemResposta;
  guindastes: ContagemResposta;
  limites: LimitesDeCapacidade;
  outros_equipamentos: ContagemResposta;
  vagas: ContagemResposta;
}

export type CaracteristicaCarga = "comum" | "frágil" | "refrigerada" | "perigosa" | "prioritária";

export interface CargaPorCaracteristicaResposta {
  caracteristica: CaracteristicaCarga;
  operacoes: number;
}

export interface CargaResposta {
  caracteristicas: CaracteristicaCarga[];
  descricao: string;
}

export type CategoriaEquipamento = "empilhadeira" | "guindaste";

export interface ChegadaEntrada {
  caracteristicas: CaracteristicaCarga[];
  descricao_carga: string;
  documentacao_regular: boolean;
  exige_inspecao: boolean;
  motorista: MotoristaEntrada;
  placa: string;
  tipo: TipoOperacao;
  transportadora: string;
}

export interface ChegadaResposta {
  acoes_permitidas: AcaoOperacao[];
  caminhao: CaminhaoResposta;
  caminhao_ja_cadastrado: boolean;
  cancelada: boolean;
  carga: CargaResposta;
  chegada_em: string;
  doca: DocaResposta | null;
  documentacao_regular: boolean;
  equipamento: EquipamentoResposta | null;
  estado: EstadoCaminhao;
  exige_inspecao: boolean;
  finalizada_em: string | null;
  historico: EventoResposta[];
  id: string;
  iniciada_em: string | null;
  inspecoes: InspecaoResposta[];
  motivo_cancelamento: string | null;
  motorista: MotoristaResposta;
  motorista_ja_cadastrado: boolean;
  ocorrencias: OcorrenciaResposta[];
  responsavel_id: string | null;
  tipo: TipoOperacao;
  transportadora: TransportadoraResposta;
  transportadora_difere_do_cadastro: boolean;
  vaga: VagaResposta | null;
}

export interface ChegadasPorHoraResposta {
  chegadas: number;
  hora: number;
}

export interface ContagemResposta {
  em_manutencao: number;
  interditados: number;
  livres: number;
  ocupados: number;
  total: number;
}

export interface DescricoesDeCargaResposta {
  descricoes: string[];
}

export interface DocaResposta {
  area_id: string;
  area_nome: string;
  codigo: string;
  id: string;
}

export interface DocaStatus {
  area_id: string;
  area_nome: string;
  codigo: string;
  estado: EstadoRecurso;
  id: string;
  operacao_id: string | null;
  tipo: TipoOperacao | null;
}

export interface DocasEntrada {
  area_id: string;
  quantidade: number;
  tipo?: TipoOperacao | null;
}

export interface DocumentacaoEntrada {
  observacao?: string | null;
  regular: boolean;
}

export interface EntradaNoPatioEntrada {
  vaga_id: string;
}

export interface EquipamentoResposta {
  id: string;
  nome: string;
}

export interface EquipamentoStatus {
  aceita_carga_fragil: boolean;
  categoria: CategoriaEquipamento | null;
  estado: EstadoRecurso;
  id: string;
  nome: string;
  operacao_id: string | null;
}

export interface EquipamentosEntrada {
  aceita_carga_fragil?: boolean;
  categoria: CategoriaEquipamento;
  quantidade: number;
  tipos_compativeis?: TipoOperacao[] | null;
}

export interface EsperaOperacaoResposta {
  chegada_em: string;
  espera_minutos: number;
  operacao_id: string;
  placa: string;
  transportadora: string;
}

export type EstadoCaminhao = "AGUARDANDO_DOCUMENTACAO" | "AGUARDANDO_INSPECAO" | "AGUARDANDO_ENTRADA" | "NO_PATIO" | "AGUARDANDO_RECURSO" | "EM_OPERACAO" | "AGUARDANDO_LIBERACAO" | "FINALIZADO";

export type EstadoOcorrencia = "ABERTA" | "RESOLVIDA";

export type EstadoRecurso = "LIVRE" | "DISPONIVEL" | "OCUPADO" | "EM_MANUTENCAO";

export interface EventoResposta {
  descricao: string;
  estado_anterior: EstadoCaminhao | null;
  estado_novo: EstadoCaminhao | null;
  id: string;
  ocorrido_em: string;
  responsavel_id: string | null;
  tipo: TipoEvento;
}

export interface FatorResposta {
  origem: string;
  pontos: number;
}

export interface FinalizadasNoPeriodoResposta {
  ate: string;
  de: string;
  finalizadas: number;
}

export type FuncaoFuncionario = "RECEPCAO" | "INSPETOR" | "OPERADOR" | "SUPERVISOR" | "ADMINISTRADOR";

export interface FuncionarioAtualizarEntrada {
  ativo?: boolean | null;
  funcao?: FuncaoFuncionario | null;
  habilitacoes?: TipoOperacao[] | null;
  nome?: string | null;
}

export interface FuncionarioCriarEntrada {
  funcao: FuncaoFuncionario;
  habilitacoes?: TipoOperacao[];
  login: string;
  nome: string;
  senha_inicial: string;
}

export interface FuncionarioResposta {
  ativo: boolean;
  funcao: FuncaoFuncionario;
  habilitacoes: TipoOperacao[];
  id: string;
  nome: string;
}

export type ImpactoOcorrencia = "operacao" | "recurso" | "seguranca" | "ambiental" | "outro";

export interface InicioResposta {
  acoes_permitidas: AcaoOperacao[];
  caminhao: CaminhaoResposta;
  cancelada: boolean;
  carga: CargaResposta;
  chegada_em: string;
  doca: DocaResposta | null;
  documentacao_regular: boolean;
  equipamento: EquipamentoResposta | null;
  estado: EstadoCaminhao;
  exige_inspecao: boolean;
  faltando: string[];
  finalizada_em: string | null;
  historico: EventoResposta[];
  id: string;
  iniciada: boolean;
  iniciada_em: string | null;
  inspecoes: InspecaoResposta[];
  motivo_cancelamento: string | null;
  motorista: MotoristaResposta;
  ocorrencias: OcorrenciaResposta[];
  responsavel_id: string | null;
  retomada: boolean;
  tipo: TipoOperacao;
  transportadora: TransportadoraResposta;
  vaga: VagaResposta | null;
}

export interface InspecaoEntrada {
  aprovado: boolean;
  resultado: string;
}

export interface InspecaoResposta {
  aprovado: boolean;
  id: string;
  realizada_em: string;
  responsavel_id: string | null;
  resultado: string;
}

export interface InterdicaoEntrada {
  interditada: boolean;
  motivo?: string | null;
}

export interface InterrupcaoEntrada {
  descricao: string;
  equipamento_quebrado?: boolean;
  impacto?: ImpactoOcorrencia | null;
  severidade?: SeveridadeOcorrencia | null;
}

export interface ItemDaFila {
  espera_minutos: number;
  fatores: FatorResposta[];
  operacao: OperacaoResumo;
  pontuacao: number;
  posicao: number;
}

export interface LimitesDeCapacidade {
  maximo_ativos_por_tipo: number;
  maximo_por_pedido: number;
}

export interface LoginEntrada {
  login: string;
  senha: string;
}

export interface ManutencaoEntrada {
  em_manutencao: boolean;
}

export interface MotoristaEntrada {
  documento: string;
  nome: string;
}

export interface MotoristaResposta {
  documento: string;
  id: string;
  nome: string;
}

export interface OcorrenciaEntrada {
  descricao: string;
  impacto?: ImpactoOcorrencia;
  recurso_id?: string | null;
  recurso_tipo?: TipoRecurso | null;
  severidade?: SeveridadeOcorrencia;
  tipo: TipoOcorrencia;
}

export interface OcorrenciaGlobalResposta {
  ocorrencia: OcorrenciaResposta;
  operacao: OperacaoDaOcorrencia;
}

export interface OcorrenciaResposta {
  criada_em: string;
  descricao: string;
  estado: EstadoOcorrencia;
  id: string;
  impacto: ImpactoOcorrencia;
  recurso_id: string | null;
  recurso_tipo: TipoRecurso | null;
  resolvida_em: string | null;
  resolvida_por: string | null;
  responsavel_id: string | null;
  severidade: SeveridadeOcorrencia;
  tipo: TipoOcorrencia;
}

export interface OcorrenciasResposta {
  abertas: number;
  deslocamento: number;
  itens: OcorrenciaGlobalResposta[];
  limite: number;
  resolvidas: number;
  total: number;
}

export interface OpcaoDeVagaResposta {
  area: string;
  codigo: string;
  disponivel: boolean;
  motivo: string | null;
  vaga_id: string;
}

export interface OpcoesDeEntradaResposta {
  vagas: OpcaoDeVagaResposta[];
}

export interface OperacaoAnteriorResposta {
  cancelada: boolean;
  chegada_em: string;
  espera_minutos: number | null;
  estado: EstadoCaminhao;
  id: string;
  iniciada_em: string | null;
  liberada_em: string | null;
  motivo_cancelamento: string | null;
  placa: string;
  tipo: TipoOperacao;
  transportadora: string;
}

export interface OperacaoDaOcorrencia {
  cancelada: boolean;
  estado: EstadoCaminhao;
  id: string;
  placa: string;
  tipo: TipoOperacao;
  transportadora: string;
}

export interface OperacaoResposta {
  acoes_permitidas: AcaoOperacao[];
  caminhao: CaminhaoResposta;
  cancelada: boolean;
  carga: CargaResposta;
  chegada_em: string;
  doca: DocaResposta | null;
  documentacao_regular: boolean;
  equipamento: EquipamentoResposta | null;
  estado: EstadoCaminhao;
  exige_inspecao: boolean;
  finalizada_em: string | null;
  historico: EventoResposta[];
  id: string;
  iniciada_em: string | null;
  inspecoes: InspecaoResposta[];
  motivo_cancelamento: string | null;
  motorista: MotoristaResposta;
  ocorrencias: OcorrenciaResposta[];
  responsavel_id: string | null;
  tipo: TipoOperacao;
  transportadora: TransportadoraResposta;
  vaga: VagaResposta | null;
}

export interface OperacaoResumo {
  acoes_permitidas: AcaoOperacao[];
  caracteristicas: CaracteristicaCarga[];
  chegada_em: string;
  estado: EstadoCaminhao;
  id: string;
  motorista: string;
  ocorrencias_abertas: number;
  placa: string;
  tipo: TipoOperacao;
  transportadora: string;
}

export interface OperacoesAnterioresResposta {
  deslocamento: number;
  itens: OperacaoAnteriorResposta[];
  limite: number;
  total: number;
}

export interface PainelResposta {
  areas_interditadas: number;
  docas: ResumoRecursosResposta;
  equipamentos: ResumoRecursosResposta;
  fila_tamanho: number;
  gerado_em: string;
  maior_espera_na_fila_minutos: number;
  ocorrencias_abertas: number;
  ocorrencias_abertas_por_tipo: Record<string, number>;
  operacoes_ativas: number;
  operacoes_por_estado: Record<string, number>;
  vagas: ResumoRecursosResposta;
}

export interface PrevisaoResposta {
  completa: boolean;
  doca: DocaResposta | null;
  equipamento: EquipamentoResposta | null;
  faltando: string[];
  vaga: VagaResposta | null;
}

export interface ProdutividadePorTipoResposta {
  operacoes: number;
  operacoes_por_hora: number | null;
  tempo_operado_minutos: number;
  tipo: TipoOperacao;
}

export interface RecursosResposta {
  areas: AreaResposta[];
  docas: DocaStatus[];
  equipamentos: EquipamentoStatus[];
  vagas: VagaStatus[];
}

export interface RedefinirSenhaEntrada {
  nova_senha: string;
}

export interface RelatorioResposta {
  ate: string;
  caminhoes_atendidos: number;
  caminhoes_que_mais_esperaram: CaminhaoQueMaisEsperouResposta[];
  canceladas: number;
  cargas_por_caracteristica: CargaPorCaracteristicaResposta[];
  chegadas_por_hora: ChegadasPorHoraResposta[];
  concluidas: number;
  de: string;
  espera_media_ate_inicio_minutos: number | null;
  finalizadas: number;
  fuso_horario: string;
  horas_de_pico: number[];
  interrupcoes: number;
  maiores_esperas: EsperaOperacaoResposta[];
  ocorrencias_por_tipo: Record<string, number>;
  operacoes_sem_espera_medida: number;
  operacoes_sem_placa_valida: number;
  produtividade_por_tipo: ProdutividadePorTipoResposta[];
  tempo_medio_operado_minutos: number | null;
  uso_de_equipamentos: UsoEquipamentoResposta[];
}

export interface ResumoRecursosResposta {
  por_estado: Record<string, number>;
  total: number;
}

export interface SaudeResposta {
  agora: string;
  ambiente: string;
  servico: string;
  status: string;
  versao: string;
}

export interface SessaoResposta {
  access_token: string;
  expires_at: string;
  expires_in: number;
  token_type?: string;
  usuario: UsuarioResposta;
}

export type SeveridadeOcorrencia = "baixa" | "media" | "alta" | "critica";

export type TipoEvento = "MUDANCA_ESTADO" | "ALOCACAO_RECURSO" | "OCORRENCIA" | "INSPECAO" | "OPERACAO_INICIADA" | "OPERACAO_FINALIZADA" | "CHEGADA" | "DOCUMENTACAO";

export type TipoOcorrencia = "EQUIPAMENTO_QUEBRADO" | "DOCUMENTACAO_IRREGULAR" | "CARGA_DIVERGENTE" | "ACIDENTE" | "AREA_INTERDITADA" | "ATRASO" | "CANCELAMENTO" | "CAMINHAO_COM_PROBLEMA";

export type TipoOperacao = "carga" | "descarga";

export type TipoRecurso = "area" | "vaga" | "doca" | "equipment";

export interface TransportadoraResposta {
  id: string;
  nome: string;
}

export interface TransportadoraSugeridaResposta {
  id: string;
  nome: string;
  ocorrencias: number;
}

export interface TransportadorasDoMotoristaResposta {
  transportadoras: TransportadoraSugeridaResposta[];
}

export interface TrocaDeSenhaEntrada {
  nova_senha: string;
  senha_atual: string;
}

export interface UsoEquipamentoResposta {
  equipamento_id: string;
  nome: string;
  operacoes_atendidas: number;
  tempo_de_uso_minutos: number;
}

export interface UsuarioResposta {
  funcao: FuncaoFuncionario;
  habilitacoes: TipoOperacao[];
  id: string;
  nome: string;
  permissoes: string[];
}

export interface VagaResposta {
  area_id: string;
  area_nome: string;
  area_refrigerada: boolean;
  codigo: string;
  id: string;
}

export interface VagaStatus {
  area_id: string;
  area_nome: string;
  area_refrigerada: boolean;
  codigo: string;
  estado: EstadoRecurso;
  id: string;
  operacao_id: string | null;
}

export interface VagasEntrada {
  area_id: string;
  quantidade: number;
}
