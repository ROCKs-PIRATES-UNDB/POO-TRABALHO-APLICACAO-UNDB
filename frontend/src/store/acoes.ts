/**
 * Ações do usuário sobre o terminal. Cada ação é UMA chamada à API; o servidor aplica as regras
 * e a máquina de estados. Depois de cada ação bem-sucedida os dados são relidos, de modo que a
 * tela sempre mostra o que o servidor tem. Erros chegam como `ErroApi` (mensagem pronta).
 */
import { useSyncExternalStore } from "react";
import { operacoesApi, recursosApi } from "@/api";
import type {
  CaracteristicaCarga,
  ImpactoOcorrencia,
  OperacaoResposta,
  SeveridadeOcorrencia,
  TipoOcorrencia,
  TipoOperacao,
  TipoRecurso,
} from "@/api/contrato";
import { ErroApi } from "@/api/erros";
import { normalizarPlaca } from "@/lib/validacao";
import { atualizar } from "./terminal-dados";

export interface NovaOperacao {
  nome_motorista: string;
  documento_motorista: string;
  placa: string;
  transportadora: string;
  descricao_carga: string;
  caracteristicas: CaracteristicaCarga[];
  tipo: TipoOperacao;
  documentacao_regular: boolean;
  exige_inspecao: boolean;
}

export type Acao =
  | { tipo: "criar-operacao"; dados: NovaOperacao }
  | { tipo: "documentation"; operacaoId: string; regular: boolean; observacao?: string | null }
  | { tipo: "inspection"; operacaoId: string; resultado: string; aprovado: boolean }
  | { tipo: "yard-entry"; operacaoId: string; vagaId: string }
  | { tipo: "start"; operacaoId: string }
  | {
      tipo: "interrupt";
      operacaoId: string;
      descricao: string;
      equipamentoQuebrado: boolean;
      severidade: SeveridadeOcorrencia;
      impacto: ImpactoOcorrencia;
    }
  | { tipo: "cancel"; operacaoId: string; motivo: string }
  | { tipo: "finish"; operacaoId: string }
  | { tipo: "release"; operacaoId: string }
  | {
      tipo: "occurrence";
      operacaoId: string;
      ocorrencia: {
        tipo: TipoOcorrencia;
        descricao: string;
        severidade: SeveridadeOcorrencia;
        impacto: ImpactoOcorrencia;
        recurso?: { tipo: TipoRecurso; id: string } | null;
      };
    }
  | { tipo: "resolve-occurrence"; operacaoId: string; ocorrenciaId: string }
  | { tipo: "maintenance"; recurso: { tipo: "vaga" | "doca" | "equipment"; id: string }; emManutencao: boolean; nome?: string }
  | { tipo: "area-interdicao"; areaId: string; interditada: boolean; motivo?: string | null; nome?: string };

/** O que o chamador precisa saber depois de uma ação bem-sucedida. */
export interface ResultadoAcao {
  /** Mensagem curta para o aviso de confirmação. */
  mensagem: string;
  /** Para `start`: false quando faltou recurso e a operação passou a aguardar. */
  iniciada?: boolean;
  /** Para `criar-operacao`: id da nova operação. */
  operacaoId?: string;
}

const placa = (o: Pick<OperacaoResposta, "caminhao">) => o.caminhao.placa;

async function despachar(acao: Acao): Promise<ResultadoAcao> {
  switch (acao.tipo) {
    case "criar-operacao": {
      const d = acao.dados;
      const r = await operacoesApi.registrarChegada({
        placa: normalizarPlaca(d.placa),
        transportadora: d.transportadora.trim(),
        motorista: { nome: d.nome_motorista.trim(), documento: d.documento_motorista.trim() },
        tipo: d.tipo,
        descricao_carga: d.descricao_carga.trim(),
        caracteristicas: [...new Set(d.caracteristicas)],
        documentacao_regular: d.documentacao_regular,
        exige_inspecao: d.exige_inspecao,
      });
      const avisos = [
        r.motorista_ja_cadastrado ? "motorista já cadastrado" : null,
        r.transportadora_difere_do_cadastro ? "transportadora diferente do cadastro do caminhão" : null,
      ].filter((x): x is string => !!x);
      return {
        mensagem: `Chegada registrada: ${placa(r)}.${avisos.length ? ` (${avisos.join("; ")})` : ""}`,
        operacaoId: r.id,
      };
    }
    case "documentation": {
      const r = await operacoesApi.validarDocumentacao(acao.operacaoId, {
        regular: acao.regular,
        observacao: acao.observacao ?? null,
      });
      return {
        mensagem: acao.regular
          ? `Documentação de ${placa(r)} validada. Aguardando entrada.`
          : `Documentação irregular registrada para ${placa(r)}. Ocorrência aberta.`,
      };
    }
    case "inspection": {
      const r = await operacoesApi.registrarInspecao(acao.operacaoId, { resultado: acao.resultado, aprovado: acao.aprovado });
      return {
        mensagem: acao.aprovado
          ? `Inspeção de ${placa(r)} aprovada. Aguardando entrada.`
          : `Inspeção de ${placa(r)} reprovada. A operação segue aguardando inspeção.`,
      };
    }
    case "yard-entry": {
      const r = await operacoesApi.autorizarEntrada(acao.operacaoId, { vaga_id: acao.vagaId });
      return { mensagem: `${placa(r)} autorizado a entrar${r.vaga ? ` na vaga ${r.vaga.codigo}` : ""}.` };
    }
    case "start": {
      const r = await operacoesApi.iniciarOperacao(acao.operacaoId);
      if (r.iniciada) {
        return { iniciada: true, mensagem: `${r.retomada ? "Operação retomada" : "Operação iniciada"}: ${placa(r)}.` };
      }
      return {
        iniciada: false,
        mensagem: `Sem recursos disponíveis${r.faltando.length ? ` (faltando: ${r.faltando.join(", ")})` : ""}. ${placa(r)} aguarda recurso.`,
      };
    }
    case "interrupt": {
      const r = await operacoesApi.interromperOperacao(acao.operacaoId, {
        descricao: acao.descricao,
        equipamento_quebrado: acao.equipamentoQuebrado,
        severidade: acao.severidade,
        impacto: acao.impacto,
      });
      return { mensagem: `Operação de ${placa(r)} interrompida. Ocorrência aberta.` };
    }
    case "cancel": {
      const r = await operacoesApi.cancelarOperacao(acao.operacaoId, { motivo: acao.motivo });
      return { mensagem: `Operação de ${placa(r)} cancelada. Aguardando liberação.` };
    }
    case "finish": {
      const r = await operacoesApi.finalizarOperacao(acao.operacaoId);
      return { mensagem: `Operação de ${placa(r)} finalizada. Aguardando liberação.` };
    }
    case "release": {
      const r = await operacoesApi.liberarCaminhao(acao.operacaoId);
      return { mensagem: `${placa(r)} liberado.` };
    }
    case "occurrence": {
      const o = acao.ocorrencia;
      const r = await operacoesApi.registrarOcorrencia(acao.operacaoId, {
        tipo: o.tipo,
        descricao: o.descricao,
        severidade: o.severidade,
        impacto: o.impacto,
        recurso_tipo: o.recurso?.tipo ?? null,
        recurso_id: o.recurso?.id ?? null,
      });
      return { mensagem: `Ocorrência registrada para ${placa(r)}.` };
    }
    case "resolve-occurrence": {
      await operacoesApi.resolverOcorrencia(acao.operacaoId, acao.ocorrenciaId);
      return { mensagem: "Ocorrência resolvida." };
    }
    case "maintenance": {
      await recursosApi.alterarManutencao(acao.recurso.tipo, acao.recurso.id, acao.emManutencao);
      const nome = acao.nome ?? "Recurso";
      return { mensagem: acao.emManutencao ? `${nome} em manutenção.` : `${nome} fora de manutenção.` };
    }
    case "area-interdicao": {
      const a = await recursosApi.alterarInterdicao(acao.areaId, {
        interditada: acao.interditada,
        motivo: acao.interditada ? (acao.motivo?.trim() || null) : null,
      });
      return { mensagem: a.interditada ? `${a.nome} interditada.` : `${a.nome} liberada.` };
    }
  }
}

let executando = false;
const ouvintes = new Set<() => void>();
const definirExecutando = (v: boolean) => {
  executando = v;
  ouvintes.forEach((o) => o());
};

/** `true` enquanto uma ação está sendo enviada (desabilita os botões de confirmar). */
export const useExecutando = (): boolean =>
  useSyncExternalStore(
    (o) => {
      ouvintes.add(o);
      return () => ouvintes.delete(o);
    },
    () => executando,
    () => false,
  );

/**
 * Executa a ação no servidor e relê os dados. Uma ação por vez (evita duplo envio). Se a leitura
 * posterior falhar, a ação continua sendo reportada como feita (ela foi); a tela mostra o aviso
 * de dados desatualizados.
 */
export async function executar(acao: Acao): Promise<ResultadoAcao> {
  if (executando) throw new ErroApi(0, "DESCONHECIDO", "Aguarde: há outra ação sendo enviada.");
  definirExecutando(true);
  try {
    const resultado = await despachar(acao);
    await atualizar(true);
    return resultado;
  } catch (x) {
    // 409: o estado no servidor mudou (outra pessoa agiu, ou a tela estava velha). A mensagem do
    // servidor segue para quem chamou e a tela é relida em segundo plano para refletir o estado real.
    if (x instanceof ErroApi && x.conflito) void atualizar(true).catch(() => undefined);
    throw x;
  } finally {
    definirExecutando(false);
  }
}
