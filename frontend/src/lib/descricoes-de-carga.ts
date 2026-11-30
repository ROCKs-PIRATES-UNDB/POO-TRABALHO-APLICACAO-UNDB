import type { DescricoesDeCargaResposta } from "@/api/contrato";
import { filtrarSugestoes } from "@/lib/lista-de-sugestoes";

/**
 * Sugestões de descrição de carga pelo histórico (registro de chegada).
 *
 * Só apoio de tela: o campo Descrição da carga continua livre. Quais descrições entram, em que ordem
 * e quantas (até 50, só operações não canceladas, caixa e espaços já unificados) é do servidor; aqui
 * só se busca UMA vez, se filtra pelo texto digitado e se mostra o topo.
 */

/** Quantas sugestões a lista mostra de uma vez. */
export const MAXIMO_DE_SUGESTOES = 5;

/**
 * O que oferecer ao campo para o texto atual: as candidatas que contêm o texto (ignorando caixa e
 * acentos, como no campo Transportadora), na ordem do servidor, até `MAXIMO_DE_SUGESTOES`. O campo
 * aplica o mesmo filtro por cima; como é idempotente, o corte feito aqui não muda o que ele mostra.
 */
export function sugestoesDeDescricao(
  candidatas: readonly string[],
  texto: string,
  maximo: number = MAXIMO_DE_SUGESTOES,
): string[] {
  return filtrarSugestoes(candidatas, texto).slice(0, maximo);
}

export type ListarDescricoes = (signal: AbortSignal) => Promise<DescricoesDeCargaResposta>;

/**
 * Uma única consulta por formulário: `iniciar` não repete a consulta em andamento ou concluída, e
 * só o resultado da consulta VIGENTE chega a `aoConcluir`.
 *
 * - `cancelar()` (formulário desmontado ou sem permissão) aborta a consulta e descarta a resposta
 *   que ainda chegar, então nada é gravado depois da desmontagem;
 * - falha (rede, 403, 5xx) não sugere nada, não gera aviso e libera nova tentativa em `iniciar`.
 */
export class CarregadorDeDescricoes {
  private controle: AbortController | null = null;
  private geracao = 0;
  private iniciado = false;

  constructor(
    private readonly listar: ListarDescricoes,
    private readonly aoConcluir: (descricoes: string[]) => void,
  ) {}

  iniciar(): void {
    if (this.iniciado) return;
    this.iniciado = true;
    const geracao = this.geracao;
    const controle = new AbortController();
    this.controle = controle;
    this.listar(controle.signal).then(
      (r) => {
        if (geracao !== this.geracao || controle.signal.aborted) return;
        this.aoConcluir(r.descricoes);
      },
      () => {
        if (geracao !== this.geracao) return;
        this.controle = null;
        this.iniciado = false;
      },
    );
  }

  cancelar(): void {
    this.geracao += 1;
    this.controle?.abort();
    this.controle = null;
    this.iniciado = false;
  }
}
