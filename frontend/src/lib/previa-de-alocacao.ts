import type { PrevisaoResposta } from "@/api";

/** Com o diálogo de início aberto, a prévia é relida neste intervalo (o polling global do terminal é de 30 s). */
export const INTERVALO_DA_PREVIA_MS = 10_000;

export interface EstadoPrevia {
  status: "carregando" | "pronto" | "erro";
  dados: PrevisaoResposta | null;
  /** Mensagem da falha da PRIMEIRA consulta (sem dados para mostrar). */
  erro: string | null;
  /** Depois da primeira consulta, os recursos previstos ou a disponibilidade mudaram. Fica até o diálogo fechar. */
  mudou: boolean;
  /** A última releitura falhou; `dados` continua sendo a última consulta bem-sucedida. */
  atualizacaoFalhou: boolean;
}

export const PREVIA_INICIAL: EstadoPrevia = { status: "carregando", dados: null, erro: null, mudou: false, atualizacaoFalhou: false };

/**
 * Só o que importa para a alocação: se está completa, quais vaga, doca e equipamento seriam usados e
 * o que falta. Códigos, nomes, áreas e a ordem de `faltando` não contam como mudança.
 */
export const assinaturaDaPrevia = (p: PrevisaoResposta): string =>
  JSON.stringify([p.completa, p.vaga?.id ?? null, p.doca?.id ?? null, p.equipamento?.id ?? null, [...p.faltando].sort()]);

/**
 * Assinatura + o que o diálogo e o painel realmente mostram (código da vaga e da doca, nome do
 * equipamento). Mudou só isto: a tela atualiza, mas não é "mudança de alocação" e não gera aviso.
 */
export const chaveExibidaDaPrevia = (p: PrevisaoResposta): string =>
  JSON.stringify([assinaturaDaPrevia(p), p.vaga?.codigo ?? null, p.doca?.codigo ?? null, p.equipamento?.nome ?? null]);

export type ResultadoDaConsulta = { dados: PrevisaoResposta } | { erro: string };

/**
 * Próximo estado depois de uma consulta.
 *
 * - sucesso: guarda os dados; `mudou` liga quando a assinatura difere da anterior e continua ligado
 *   (a primeira consulta nunca liga; voltar ao estado anterior não apaga o aviso, para não piscar);
 * - falha com `manterDadosNaFalha` e dados já exibidos: mantém os dados e só marca `atualizacaoFalhou`
 *   (falha de rede não é "sem recursos"); sem dados, ou sem a opção, vira `erro`.
 *
 * Devolve o mesmo objeto quando nada do que aparece na tela muda, para não renderizar de novo.
 */
export function aplicarConsulta(
  anterior: EstadoPrevia,
  resultado: ResultadoDaConsulta,
  { manterDadosNaFalha }: { manterDadosNaFalha: boolean },
): EstadoPrevia {
  if ("dados" in resultado) {
    const igual = anterior.dados !== null && assinaturaDaPrevia(anterior.dados) === assinaturaDaPrevia(resultado.dados);
    const igualNaTela = anterior.dados !== null && chaveExibidaDaPrevia(anterior.dados) === chaveExibidaDaPrevia(resultado.dados);
    if (igualNaTela && anterior.status === "pronto" && !anterior.atualizacaoFalhou) return anterior;
    const mudou = anterior.mudou || (anterior.dados !== null && !igual); // só a alocação avisa; código/nome só atualizam a tela
    return { status: "pronto", dados: resultado.dados, erro: null, mudou, atualizacaoFalhou: false };
  }
  if (manterDadosNaFalha && anterior.dados) {
    return anterior.atualizacaoFalhou ? anterior : { ...anterior, atualizacaoFalhou: true };
  }
  return { status: "erro", dados: null, erro: resultado.erro, mudou: false, atualizacaoFalhou: false };
}

/**
 * Rótulo do botão de confirmar do diálogo de início. "Aguardar recursos" só com uma prévia real
 * incompleta; sem prévia por falha na primeira consulta a disponibilidade não está confirmada, então
 * o botão segue possível (o servidor decide no POST) mas com "Tentar iniciar".
 */
export function rotuloDoBotaoIniciar(previa: EstadoPrevia, retomada: boolean): string {
  if (previa.dados) return previa.dados.completa ? (retomada ? "Retomar operação" : "Iniciar operação") : "Aguardar recursos";
  if (previa.status === "erro") return "Tentar iniciar";
  return retomada ? "Retomar operação" : "Iniciar operação"; // carregando: botão desabilitado
}

export interface ControleDaPrevia {
  /**
   * Consulta agora, a menos que já haja uma consulta pendente (nada de requisições acumuladas):
   * nesse caso não faz nada, e o próximo tick ou retorno à aba consulta de novo. Uma consulta
   * pendente há mais de `limiteDaConsultaMs` (sem resposta nem erro) deixa de bloquear: a nova a
   * substitui e a antiga é abortada e descartada. Uma resposta só vale se ainda for a da consulta mais recente.
   */
  atualizar(): void;
  /** Encerra: aborta a requisição pendente, descarta respostas e `atualizar` não faz mais nada. */
  invalidar(): void;
}

/** Uma consulta sem resposta por mais tempo que isto não impede a próxima (o cliente HTTP não tem timeout). */
export const LIMITE_DA_CONSULTA_MS = 30_000;

/** Orquestra as consultas de uma prévia e entrega só o estado vigente; sem React, para ser testável. */
export function criarPrevia(opcoes: {
  /** O `signal` é abortado quando a consulta é substituída ou a prévia é invalidada. */
  consultar: (signal: AbortSignal) => Promise<PrevisaoResposta>;
  mensagemDeErro: (erro: unknown) => string;
  aoMudar: (estado: EstadoPrevia) => void;
  manterDadosNaFalha: boolean;
  /** Relógio e limite injetáveis para testar a válvula de segurança. */
  agora?: () => number;
  limiteDaConsultaMs?: number;
}): ControleDaPrevia {
  const agora = opcoes.agora ?? Date.now;
  const limite = opcoes.limiteDaConsultaMs ?? LIMITE_DA_CONSULTA_MS;
  let estado = PREVIA_INICIAL;
  let geracao = 0;
  let encerrada = false;
  let pendenteDesde: number | null = null; // consulta vigente ainda sem resposta
  let controle: AbortController | null = null; // da consulta vigente
  const receber = (minha: number, resultado: ResultadoDaConsulta) => {
    if (encerrada || minha !== geracao) return; // resposta de consulta antiga ou depois do fechamento
    pendenteDesde = null;
    controle = null; // a vigente terminou: não há mais o que abortar
    const proximo = aplicarConsulta(estado, resultado, { manterDadosNaFalha: opcoes.manterDadosNaFalha });
    if (proximo === estado) return;
    estado = proximo;
    opcoes.aoMudar(estado);
  };
  return {
    atualizar() {
      if (encerrada) return;
      if (pendenteDesde !== null && agora() - pendenteDesde < limite) return; // já há uma consulta em andamento
      pendenteDesde = agora();
      const minha = ++geracao;
      controle?.abort(); // se ainda há uma, é a que a válvula venceu; a respondida já limpou `controle`
      const meu = new AbortController();
      controle = meu;
      // Consulta abortada (substituída ou invalidada) nunca vira estado nem erro: sai antes de `receber`,
      // então também não toca na trava da consulta mais recente.
      opcoes.consultar(meu.signal).then(
        (dados) => {
          if (!meu.signal.aborted) receber(minha, { dados });
        },
        (x: unknown) => {
          if (!meu.signal.aborted) receber(minha, { erro: opcoes.mensagemDeErro(x) });
        },
      );
    },
    invalidar() {
      encerrada = true;
      geracao += 1;
      controle?.abort();
      controle = null;
    },
  };
}

export interface AmbienteDeVisibilidade {
  visivel: () => boolean;
  /** Chama `aoMudar` quando a visibilidade da aba muda; devolve quem remove o ouvinte. */
  aoMudarVisibilidade: (aoMudar: () => void) => () => void;
}

export const ambienteDoNavegador = (): AmbienteDeVisibilidade => ({
  visivel: () => document.visibilityState === "visible",
  aoMudarVisibilidade: (aoMudar) => {
    document.addEventListener("visibilitychange", aoMudar);
    return () => document.removeEventListener("visibilitychange", aoMudar);
  },
});

/**
 * Chama `atualizar` a cada `intervaloMs` só com a aba visível e, ao voltar a ficar visível, na hora.
 * Devolve a função que para tudo (timer e ouvinte).
 */
export function iniciarAtualizacaoPeriodica(
  atualizar: () => void,
  ambiente: AmbienteDeVisibilidade,
  intervaloMs: number = INTERVALO_DA_PREVIA_MS,
): () => void {
  const tick = () => {
    if (ambiente.visivel()) atualizar();
  };
  const id = setInterval(tick, intervaloMs);
  const remover = ambiente.aoMudarVisibilidade(tick);
  return () => {
    clearInterval(id);
    remover();
  };
}
