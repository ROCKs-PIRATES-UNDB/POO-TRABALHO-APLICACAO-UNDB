import type { BuscaDeMotoristaResposta } from "@/api/contrato";

/**
 * Autopreenchimento do nome do motorista pelo documento (registro de chegada).
 *
 * Só apoio de tela: quem decide se o motorista já existe, e qual nome vale, é o servidor
 * (`POST /operations`, regra D4-M: mesmo documento = mesmo cadastro, o nome gravado permanece).
 * Nada aqui valida CPF/CNH nem cria cadastro.
 */

/**
 * Forma de COMPARAÇÃO do documento só para não repetir consultas ("123.456.789-09" e "12345678909"
 * são a mesma). A normalização que vale é a do servidor; esta não vai para a API.
 */
export const chaveDoDocumento = (documento: string): string => documento.replace(/[^0-9A-Za-z]/g, "").toUpperCase();

export type AvisoDoNome = "preenchido" | "atualizado" | "conforme";

export const TEXTO_DO_AVISO: Record<AvisoDoNome, string> = {
  preenchido: "Nome preenchido conforme o cadastro existente.",
  atualizado: "Nome atualizado conforme o cadastro existente.",
  conforme: "Nome conforme o cadastro existente.",
};

export interface NomeDoCadastro {
  nome: string;
  aviso: AvisoDoNome;
}

/** O nome do cadastro prevalece sobre o digitado (mesmo diferente); o aviso diz o que aconteceu. */
export function nomeConformeCadastro(nomeAtual: string, nomeCadastrado: string): NomeDoCadastro {
  const atual = nomeAtual.trim();
  const aviso: AvisoDoNome = atual === "" ? "preenchido" : atual === nomeCadastrado.trim() ? "conforme" : "atualizado";
  return { nome: nomeCadastrado, aviso };
}

/**
 * Ao mudar o documento, um nome que o sistema escreveu (preenchido/atualizado) pertence ao documento
 * antigo e sairia gravado no cadastro de um motorista novo: limpa-se. Nome digitado pela pessoa,
 * ou que ela editou depois do preenchimento, permanece.
 */
export function nomeAposMudarDocumento(nomeAtual: string, origem: NomeDoCadastro | null): string {
  const escritoPeloSistema = origem !== null && origem.aviso !== "conforme" && nomeAtual === origem.nome;
  return escritoPeloSistema ? "" : nomeAtual;
}

/** O aviso só vale enquanto o nome do campo é o do cadastro. */
export function avisoVigente(nomeAtual: string, origem: NomeDoCadastro | null): AvisoDoNome | null {
  return origem !== null && nomeAtual === origem.nome ? origem.aviso : null;
}

/** Aplica o nome do cadastro sem tocar em nenhum outro campo do rascunho (placa, transportadora…). */
export function comNomeDoCadastro<T extends { nome_motorista: string }>(rascunho: T, nome: string): T {
  return { ...rascunho, nome_motorista: nome };
}

export type BuscarMotorista = (documento: string, signal: AbortSignal) => Promise<BuscaDeMotoristaResposta>;

export interface ResultadoDaBusca {
  /** Chave (`chaveDoDocumento`) do documento consultado. */
  chave: string;
  /** `null`: documento sem cadastro (o nome segue livre). */
  motorista: BuscaDeMotoristaResposta["motorista"];
}

/**
 * Uma consulta por vez, no máximo, e só o resultado da consulta VIGENTE chega a `aoConcluir`.
 *
 * - `consultar` (ao sair do campo) não repete o documento já consultado, em qualquer grafia;
 * - uma consulta nova, `invalidar()` (documento alterado) ou o descarte abortam a anterior;
 * - resposta atrasada (abortada, de geração antiga, ou de documento que não é mais o do campo) é
 *   descartada: nunca preenche o nome de um documento com o resultado de outro;
 * - falha (rede, 403, 5xx) não preenche nada e libera nova tentativa; o formulário segue normal.
 */
export class BuscaDeMotorista {
  private controle: AbortController | null = null;
  private geracao = 0;
  private chaveEmUso: string | null = null;

  constructor(
    private readonly buscar: BuscarMotorista,
    private readonly documentoAtual: () => string,
    private readonly aoConcluir: (resultado: ResultadoDaBusca) => void,
  ) {}

  consultar(documento: string): void {
    const chave = chaveDoDocumento(documento);
    if (!chave) {
      this.invalidar();
      return;
    }
    if (chave === this.chaveEmUso) return;
    this.invalidar();
    const geracao = this.geracao;
    const controle = new AbortController();
    this.controle = controle;
    this.chaveEmUso = chave;
    this.buscar(documento.trim(), controle.signal).then(
      (r) => {
        if (this.obsoleta(geracao, controle, chave)) return;
        this.aoConcluir({ chave, motorista: r.motorista });
      },
      () => {
        if (geracao !== this.geracao) return;
        this.controle = null;
        this.chaveEmUso = null;
      },
    );
  }

  /** O documento mudou (ou o formulário saiu): nada do que está a caminho vale mais. */
  invalidar(): void {
    this.geracao += 1;
    this.controle?.abort();
    this.controle = null;
    this.chaveEmUso = null;
  }

  private obsoleta(geracao: number, controle: AbortController, chave: string): boolean {
    return geracao !== this.geracao || controle.signal.aborted || chaveDoDocumento(this.documentoAtual()) !== chave;
  }
}
