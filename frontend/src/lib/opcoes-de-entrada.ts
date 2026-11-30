import type { OpcaoVaga } from "@/types/terminal-proposto";

/**
 * Vagas da autorização de entrada (`GET /operations/{id}/yard-entry-options`).
 *
 * Nada aqui decide compatibilidade: `disponivel` e `motivo` chegam prontos do servidor, calculados
 * com a carga da operação, e só são apresentados. A lista é um retrato; quem decide de verdade é o
 * `POST .../yard-entry`, que pode recusar (409) se algo mudou depois.
 */

export type EstadoDasOpcoes =
  | { status: "carregando" }
  | { status: "pronto"; vagas: OpcaoVaga[] }
  | { status: "erro"; mensagem: string };

/** Rótulo de uma vaga indisponível que veio sem motivo (não deveria ocorrer; nunca mostra vazio). */
export const MOTIVO_PADRAO = "Indisponível";

export const rotuloDaVaga = (v: OpcaoVaga): string =>
  v.disponivel ? `${v.codigo} · ${v.area}` : `${v.codigo} · ${v.motivo?.trim() || MOTIVO_PADRAO}`;

/**
 * A vaga marcada no seletor: a escolha da pessoa enquanto ela ainda puder ser usada; senão a
 * primeira disponível; senão `""` (nada marcado). Nunca devolve uma vaga desabilitada.
 */
export function vagaMarcada(vagas: readonly OpcaoVaga[], escolhida: string): string {
  const atual = vagas.find((v) => v.vaga_id === escolhida);
  if (atual?.disponivel) return atual.vaga_id;
  return vagas.find((v) => v.disponivel)?.vaga_id ?? "";
}

export const ROTULO_SEM_VAGA = "Nenhuma vaga compatível";

export interface OpcaoDoSeletor {
  valor: string;
  rotulo: string;
  desabilitada: boolean;
}

/** Opções do `<select>`: uma por vaga, as indisponíveis desabilitadas e com o motivo no texto. */
export function opcoesDoSeletor(vagas: readonly OpcaoVaga[], marcada: string): OpcaoDoSeletor[] {
  const opcoes = vagas.map((v) => ({ valor: v.vaga_id, rotulo: rotuloDaVaga(v), desabilitada: !v.disponivel }));
  // Sem vaga marcada, uma opção neutra (desabilitada) evita que o navegador mostre a primeira vaga.
  return marcada === "" ? [{ valor: "", rotulo: ROTULO_SEM_VAGA, desabilitada: true }, ...opcoes] : opcoes;
}

export function resumoDasVagas(vagas: readonly OpcaoVaga[]): string {
  const n = vagas.filter((v) => v.disponivel).length;
  return `${n} ${n === 1 ? "vaga compatível" : "vagas compatíveis"} de ${vagas.length}.`;
}

export type ConsultarOpcoes = (operacaoId: string, signal: AbortSignal) => Promise<OpcaoVaga[]>;

/**
 * Consulta as opções de UMA operação por vez e entrega só o resultado da consulta vigente.
 *
 * - `carregar` cancela a consulta anterior (troca de operação, nova tentativa) e descarta a
 *   resposta dela se ainda chegar, então opções de outra operação nunca aparecem;
 * - `silencioso` relê sem voltar a "carregando" (atualização do terminal, depois de um 409) e, se
 *   falhar, mantém o que já está na tela (o servidor revalida ao confirmar);
 * - `atualizar` só relê (em silêncio) depois que a lista já foi mostrada;
 * - `cancelar` (formulário fechado) aborta e descarta qualquer resposta pendente.
 */
export class CarregadorDeOpcoesDeEntrada {
  private controle: AbortController | null = null;
  private geracao = 0;
  private operacaoAtual: string | null = null;
  private ultimo: EstadoDasOpcoes["status"] | null = null;

  constructor(
    private readonly consultar: ConsultarOpcoes,
    private readonly aoMudar: (operacaoId: string, estado: EstadoDasOpcoes) => void,
    private readonly mensagemDeErro: (erro: unknown) => string,
  ) {}

  carregar(operacaoId: string, { silencioso = false }: { silencioso?: boolean } = {}): void {
    this.controle?.abort();
    const geracao = ++this.geracao;
    const controle = new AbortController();
    this.controle = controle;
    this.operacaoAtual = operacaoId;
    if (!silencioso) this.emitir(operacaoId, { status: "carregando" });
    this.consultar(operacaoId, controle.signal).then(
      (vagas) => {
        if (geracao !== this.geracao) return;
        this.emitir(operacaoId, { status: "pronto", vagas });
      },
      (erro: unknown) => {
        if (geracao !== this.geracao || silencioso) return;
        this.emitir(operacaoId, { status: "erro", mensagem: this.mensagemDeErro(erro) });
      },
    );
  }

  atualizar(): void {
    if (this.operacaoAtual !== null && this.ultimo === "pronto") {
      this.carregar(this.operacaoAtual, { silencioso: true });
    }
  }

  cancelar(): void {
    this.geracao += 1;
    this.controle?.abort();
    this.controle = null;
    this.operacaoAtual = null;
    this.ultimo = null;
  }

  private emitir(operacaoId: string, estado: EstadoDasOpcoes): void {
    this.ultimo = estado.status;
    this.aoMudar(operacaoId, estado);
  }
}
