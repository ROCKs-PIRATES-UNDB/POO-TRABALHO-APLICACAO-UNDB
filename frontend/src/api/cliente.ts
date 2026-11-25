/**
 * Cliente HTTP único do Front-end. Toda chamada à API passa por aqui: URL base, cabeçalho
 * `Authorization`, leitura do corpo, tradução de erros (`ErroApi`) e tratamento de 401.
 * Nenhum componente usa `fetch` diretamente.
 */
import { API_URL } from "./config";
import { ErroApi, erroDaResposta, erroIndisponivel } from "./erros";
import { lerSessao, limparSessao } from "./sessao";

export type Consulta = Record<string, string | number | boolean | readonly string[] | null | undefined>;

export interface OpcoesRequisicao {
  corpo?: unknown;
  consulta?: Consulta;
  /** Rotas públicas (login, saúde): não envia o token e não trata 401 como sessão vencida. */
  publica?: boolean;
  signal?: AbortSignal;
}

function montarUrl(caminho: string, consulta?: Consulta): string {
  const url = new URL(`${API_URL}${caminho}`, typeof window === "undefined" ? "http://localhost" : window.location.href);
  for (const [chave, valor] of Object.entries(consulta ?? {})) {
    if (valor === null || valor === undefined) continue;
    if (Array.isArray(valor)) for (const v of valor) url.searchParams.append(chave, String(v));
    else url.searchParams.set(chave, String(valor));
  }
  return url.toString();
}

async function lerCorpo(resposta: Response): Promise<unknown> {
  if (resposta.status === 204) return null;
  const texto = await resposta.text();
  if (!texto) return null;
  try {
    return JSON.parse(texto) as unknown;
  } catch {
    return null;
  }
}

export async function requisitar<T>(metodo: string, caminho: string, opcoes: OpcoesRequisicao = {}): Promise<T> {
  const cabecalhos: Record<string, string> = { Accept: "application/json" };
  if (opcoes.corpo !== undefined) cabecalhos["Content-Type"] = "application/json";

  let tinhaSessao = false;
  if (!opcoes.publica) {
    const sessao = lerSessao();
    if (!sessao) throw new ErroApi(401, "NAO_AUTENTICADO", "Sua sessão expirou. Entre novamente.");
    tinhaSessao = true;
    cabecalhos.Authorization = `Bearer ${sessao.token}`;
  }

  let resposta: Response;
  try {
    resposta = await fetch(montarUrl(caminho, opcoes.consulta), {
      method: metodo,
      headers: cabecalhos,
      body: opcoes.corpo === undefined ? undefined : JSON.stringify(opcoes.corpo),
      signal: opcoes.signal,
      cache: "no-store",
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw erroIndisponivel();
  }

  const corpo = await lerCorpo(resposta);
  if (!resposta.ok) {
    const erro = erroDaResposta(resposta.status, corpo);
    // 401 fora das rotas públicas: o token não vale mais; descartar e voltar ao login.
    if (erro.status === 401 && tinhaSessao) limparSessao();
    throw erro;
  }
  return corpo as T;
}

export const api = {
  get: <T>(caminho: string, opcoes?: Omit<OpcoesRequisicao, "corpo">) => requisitar<T>("GET", caminho, opcoes),
  post: <T>(caminho: string, corpo?: unknown, opcoes?: Omit<OpcoesRequisicao, "corpo">) =>
    requisitar<T>("POST", caminho, { ...opcoes, corpo: corpo ?? undefined }),
  put: <T>(caminho: string, corpo: unknown, opcoes?: Omit<OpcoesRequisicao, "corpo">) =>
    requisitar<T>("PUT", caminho, { ...opcoes, corpo }),
  patch: <T>(caminho: string, corpo: unknown, opcoes?: Omit<OpcoesRequisicao, "corpo">) =>
    requisitar<T>("PATCH", caminho, { ...opcoes, corpo }),
};
