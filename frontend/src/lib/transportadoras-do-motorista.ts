import type { TransportadorasDoMotoristaResposta } from "@/api/contrato";
import { chaveDoDocumento } from "@/lib/motorista-por-documento";

/**
 * Sugestões de transportadora pelo histórico do motorista (registro de chegada).
 *
 * Só apoio de tela: o campo Transportadora continua livre e quem decide a transportadora da viagem
 * é o servidor (`POST /operations`, D3-T). Quais transportadoras entram, em que ordem e quantas (até
 * 5, só operações não canceladas) também é do servidor; aqui só se busca, se guarda por motorista e
 * se descarta o que não vale mais.
 */

/** Sugestões já carregadas e o motorista que as originou (nunca valem para outro). */
export interface SugestoesDoMotorista {
  motoristaId: string;
  nomes: string[];
}

/**
 * As sugestões só valem para o motorista vigente: as de um motorista anterior (ou de nenhum) não
 * aparecem, nem por um instante entre a troca do motorista e a chegada das novas.
 */
export function nomesDoMotorista(sugestoes: SugestoesDoMotorista | null, motoristaId: string | null): string[] {
  return sugestoes !== null && motoristaId !== null && sugestoes.motoristaId === motoristaId ? sugestoes.nomes : [];
}

/**
 * Motorista conhecido pela placa: o `id` já vem nos dados do caminhão (operação em andamento), sem
 * nova consulta. Só vale se o documento que está no formulário é o dele; se a pessoa já tinha
 * digitado outro documento, o motorista do formulário não é o da placa e nada é sugerido por ela.
 */
export function motoristaIdDaPlaca(
  conhecido: { motorista: { id: string; documento: string } } | null,
  documentoDoFormulario: string,
): string | null {
  if (!conhecido) return null;
  const chave = chaveDoDocumento(documentoDoFormulario);
  return chave !== "" && chave === chaveDoDocumento(conhecido.motorista.documento) ? conhecido.motorista.id : null;
}

export type ListarTransportadoras = (
  motoristaId: string,
  signal: AbortSignal,
) => Promise<TransportadorasDoMotoristaResposta>;

/**
 * Uma consulta por vez, no máximo, e só o resultado da consulta VIGENTE chega a `aoConcluir`.
 *
 * - `carregar` não repete o motorista já em carregamento ou carregado;
 * - um motorista novo, `invalidar()` ou o descarte abortam a consulta anterior;
 * - resposta atrasada (abortada ou de geração antiga) é descartada: as sugestões de um motorista
 *   nunca chegam como se fossem de outro;
 * - falha (rede, 403, 5xx) não sugere nada, não gera aviso e libera nova tentativa.
 */
export class CarregadorDeTransportadoras {
  private controle: AbortController | null = null;
  private geracao = 0;
  private motoristaEmUso: string | null = null;

  constructor(
    private readonly listar: ListarTransportadoras,
    private readonly aoConcluir: (sugestoes: SugestoesDoMotorista) => void,
  ) {}

  carregar(motoristaId: string): void {
    if (motoristaId === this.motoristaEmUso) return;
    this.invalidar();
    const geracao = this.geracao;
    const controle = new AbortController();
    this.controle = controle;
    this.motoristaEmUso = motoristaId;
    this.listar(motoristaId, controle.signal).then(
      (r) => {
        if (geracao !== this.geracao || controle.signal.aborted) return;
        this.aoConcluir({ motoristaId, nomes: r.transportadoras.map((t) => t.nome) });
      },
      () => {
        if (geracao !== this.geracao) return;
        this.controle = null;
        this.motoristaEmUso = null;
      },
    );
  }

  /** O motorista mudou (ou o formulário saiu): nada do que está a caminho vale mais. */
  invalidar(): void {
    this.geracao += 1;
    this.controle?.abort();
    this.controle = null;
    this.motoristaEmUso = null;
  }
}
