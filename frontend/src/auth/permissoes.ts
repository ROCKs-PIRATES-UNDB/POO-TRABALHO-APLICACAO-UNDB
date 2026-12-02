/**
 * Nomes das permissões, exatamente como o servidor os envia em `permissoes`
 * (`/auth/login` e `/auth/me`). Este arquivo NÃO guarda quem (função) pode o quê: a matriz
 * pertence ao back-end. Aqui só há o nome de cada ação e a ligação entre a ação da tela e
 * o nome da permissão. A autorização final é sempre do servidor (403).
 */
import type { AcaoOperacao, TipoOperacao } from "@/api/contrato";

export const PERMISSOES = [
  "registrar_chegada",
  "validar_documentacao",
  "registrar_inspecao",
  "autorizar_entrada",
  "iniciar_operacao",
  "interromper",
  "finalizar_operacao",
  "cancelar",
  "liberar_caminhao",
  "registrar_ocorrencia",
  "resolver_ocorrencia",
  "alterar_manutencao",
  "alterar_interdicao",
  "gerenciar_funcionarios",
  "adicionar_vagas",
  "adicionar_docas",
  "adicionar_equipamentos",
  "desativar_recurso",
] as const;

export type Permissao = (typeof PERMISSOES)[number];

/** Permissão exigida por cada ação do fluxo de uma operação (`acoes_permitidas`). */
export const PERMISSAO_DA_ACAO: Record<AcaoOperacao, Permissao> = {
  documentation: "validar_documentacao",
  inspection: "registrar_inspecao",
  "yard-entry": "autorizar_entrada",
  start: "iniciar_operacao",
  interrupt: "interromper",
  cancel: "cancelar",
  finish: "finalizar_operacao",
  release: "liberar_caminhao",
};

export const ROTULO_FUNCAO = {
  RECEPCAO: "Recepção",
  INSPETOR: "Inspeção",
  OPERADOR: "Operação",
  SUPERVISOR: "Supervisão",
  ADMINISTRADOR: "Administração",
} as const;

/** Ações de fluxo que têm botão principal ("Próximo passo"), na ordem em que a etapa as oferece. */
export const ACOES_PRINCIPAIS = ["documentation", "inspection", "yard-entry", "start", "finish", "release"] as const;
export type AcaoPrincipal = (typeof ACOES_PRINCIPAIS)[number];

export interface AcoesDisponiveis {
  /** Ação principal que o ESTADO oferece (`acoes_permitidas` do servidor), independente de permissão. */
  principal: AcaoPrincipal | null;
  /** A função do usuário tem permissão para a ação principal? */
  principalPermitida: boolean;
  podeInterromper: boolean;
  podeCancelar: boolean;
  /**
   * Tipo da operação para o qual o usuário não tem habilitação, quando a ação principal é iniciar
   * ou retomar e a função permite. O servidor recusa o início nesse caso (RF03), então a tela não
   * oferece o botão. `null` quando não falta habilitação ou ela não é conhecida.
   */
  habilitacaoFaltando: TipoOperacao | null;
}

/**
 * Cruza o que o ESTADO da operação permite (`acoes_permitidas`, do servidor) com o que a FUNÇÃO
 * pode (`permissoes` de `/auth/me`) e, para iniciar, com as habilitações do usuário (`habilitacoes`
 * de `/auth/me`, comparadas com o tipo da operação). Só decide o que mostrar: o servidor confere
 * de novo (403/409).
 */
export function acoesDisponiveis(
  op: { estado: string; acoes_permitidas: readonly AcaoOperacao[]; tipo?: TipoOperacao },
  pode: (permissao: Permissao) => boolean,
  habilitacoes?: readonly TipoOperacao[],
): AcoesDisponiveis {
  const principal = ACOES_PRINCIPAIS.find((a) => op.acoes_permitidas.includes(a)) ?? null;
  const principalPermitida = principal !== null && pode(PERMISSAO_DA_ACAO[principal]);
  const habilitacaoFaltando =
    principal === "start" && principalPermitida && op.tipo !== undefined && habilitacoes !== undefined && !habilitacoes.includes(op.tipo)
      ? op.tipo
      : null;
  return {
    principal,
    principalPermitida,
    habilitacaoFaltando,
    // Interromper só é oferecido durante a execução (as demais etapas não têm o que interromper na tela).
    podeInterromper: op.estado === "EM_OPERACAO" && op.acoes_permitidas.includes("interrupt") && pode(PERMISSAO_DA_ACAO.interrupt),
    podeCancelar: op.acoes_permitidas.includes("cancel") && pode(PERMISSAO_DA_ACAO.cancel),
  };
}
