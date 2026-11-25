/**
 * Estado do servidor no navegador: a última fotografia do terminal lida da API, o estado da
 * leitura (carregando, erro) e a atualização (após cada ação e periódica). Nada é persistido
 * no navegador: ao recarregar a página os dados vêm de novo do servidor.
 */
import { ErroApi } from "@/api/erros";
import type { UsuarioResposta } from "@/api/contrato";
import { carregarRespostas } from "./carregar-terminal";
import { montarTerminal, type Terminal } from "./terminal-modelo";

export type StatusDados = "vazio" | "carregando" | "pronto" | "erro";

export interface FotoTerminal {
  status: StatusDados;
  terminal: Terminal | null;
  /** Instante (ms) usado nos cálculos: relógio do navegador corrigido pelo do servidor. */
  agora: number;
  /** Última leitura bem-sucedida (ms). */
  atualizadoEm: number | null;
  /** Há leitura em andamento (inclusive quando já existem dados). */
  atualizando: boolean;
  /** Falha da última leitura; com `terminal` presente, os dados exibidos estão desatualizados. */
  erro: ErroApi | null;
}

const VAZIO: FotoTerminal = { status: "vazio", terminal: null, agora: 0, atualizadoEm: null, atualizando: false, erro: null };

let foto: FotoTerminal = VAZIO;
let usuarioAtual: UsuarioResposta | null = null;
let emAndamento: Promise<void> | null = null;
let geracao = 0;
let deslocamento = 0; // servidor - navegador, em ms
const ouvintes = new Set<() => void>();

function definir(proxima: FotoTerminal) {
  foto = proxima;
  ouvintes.forEach((o) => o());
}

export const lerFoto = () => foto;
export const lerFotoServidor = () => VAZIO;

export function assinarDados(ouvinte: () => void): () => void {
  ouvintes.add(ouvinte);
  return () => ouvintes.delete(ouvinte);
}

/** Relógio do terminal (ms): navegador + diferença medida contra `painel.gerado_em`. */
export const agoraDoTerminal = () => Date.now() + deslocamento;

/** Uma leitura completa. Nunca rejeita: a falha vira `erro` na fotografia. */
async function ler(minha: number): Promise<void> {
  const usuario = usuarioAtual;
  if (!usuario || minha !== geracao) return;
  definir({ ...foto, status: foto.terminal ? foto.status : "carregando", atualizando: true });
  try {
    const respostas = await carregarRespostas(usuario);
    if (minha !== geracao) return; // sessão trocada ou encerrada durante a leitura
    deslocamento = Date.parse(respostas.painel.gerado_em) - Date.now();
    const agora = agoraDoTerminal();
    definir({
      status: "pronto",
      terminal: montarTerminal(respostas, new Date(agora)),
      agora,
      atualizadoEm: Date.now(),
      atualizando: false,
      erro: null,
    });
  } catch (e) {
    if (minha !== geracao) return;
    const erro = e instanceof ErroApi ? e : new ErroApi(0, "DESCONHECIDO", "Não foi possível carregar os dados do terminal.");
    definir({ ...foto, status: foto.terminal ? "pronto" : "erro", atualizando: false, erro });
  }
}

/**
 * Lê tudo da API e substitui a fotografia. Sem `forcar`, chamadas simultâneas compartilham a
 * leitura em andamento (polling). Com `forcar` (depois de uma ação), espera a leitura em curso
 * terminar e faz outra, para nunca exibir dados anteriores à ação.
 */
export function atualizar(forcar = false): Promise<void> {
  if (!usuarioAtual) return Promise.resolve();
  if (emAndamento && !forcar) return emAndamento;
  const minha = geracao;
  const anterior = emAndamento ?? Promise.resolve();
  const leitura: Promise<void> = anterior.then(() => ler(minha)).finally(() => {
    if (emAndamento === leitura) emAndamento = null;
  });
  emAndamento = leitura;
  return leitura;
}

/** Associa os dados ao usuário autenticado e faz a primeira leitura. */
export function iniciarDados(usuario: UsuarioResposta): void {
  if (usuarioAtual?.id === usuario.id) return;
  encerrarDados();
  usuarioAtual = usuario;
  void atualizar();
}

/** Logout / sessão perdida: esquece tudo o que veio do servidor. */
export function encerrarDados(): void {
  geracao += 1;
  usuarioAtual = null;
  emAndamento = null;
  deslocamento = 0;
  definir(VAZIO);
}

/** Só para testes. */
export const reiniciarDadosParaTestes = encerrarDados;
