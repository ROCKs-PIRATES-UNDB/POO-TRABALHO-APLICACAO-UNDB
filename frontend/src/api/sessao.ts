/**
 * Armazenamento da sessão (token de acesso).
 *
 * Decisão: o token fica em `sessionStorage` — some ao fechar a aba, sobrevive ao recarregar a
 * página (restaura a sessão) e não é compartilhado entre abas. Um cookie `HttpOnly` seria mais
 * resistente a XSS, mas exigiria que a API definisse o cookie; o contrato (v1) usa `Bearer`.
 * A senha nunca é guardada: só o token e o instante de expiração. Sem refresh token (o servidor
 * não tem): vencido, volta ao login.
 */
const CHAVE = "terminal-portuario:sessao";

export interface SessaoGuardada {
  token: string;
  /** ISO 8601. */
  expiraEm: string;
}

type Ouvinte = () => void;
const ouvintes = new Set<Ouvinte>();
let memoria: SessaoGuardada | null = null;
let lida = false;

function armazenamento(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null; // navegação privada / bloqueio de armazenamento
  }
}

const valida = (s: unknown): s is SessaoGuardada =>
  !!s &&
  typeof s === "object" &&
  typeof (s as SessaoGuardada).token === "string" &&
  (s as SessaoGuardada).token.length > 0 &&
  typeof (s as SessaoGuardada).expiraEm === "string" &&
  !Number.isNaN(Date.parse((s as SessaoGuardada).expiraEm));

/** Sessão atual, ou `null` (ausente, ilegível ou já vencida). */
export function lerSessao(agora: number = Date.now()): SessaoGuardada | null {
  if (!lida) {
    lida = true;
    try {
      const bruto = armazenamento()?.getItem(CHAVE);
      const lido: unknown = bruto ? JSON.parse(bruto) : null;
      memoria = valida(lido) ? lido : null;
    } catch {
      memoria = null;
    }
  }
  if (memoria && Date.parse(memoria.expiraEm) <= agora) {
    limparSessao();
    return null;
  }
  return memoria;
}

export function guardarSessao(sessao: SessaoGuardada): void {
  memoria = sessao;
  lida = true;
  try {
    armazenamento()?.setItem(CHAVE, JSON.stringify(sessao));
  } catch {
    /* sem armazenamento: a sessão vale só enquanto a página estiver aberta */
  }
  ouvintes.forEach((o) => o());
}

export function limparSessao(): void {
  const havia = memoria !== null;
  memoria = null;
  lida = true;
  try {
    armazenamento()?.removeItem(CHAVE);
  } catch {
    /* ignorado */
  }
  if (havia) ouvintes.forEach((o) => o());
}

/** Avisa quando a sessão é criada ou descartada (inclusive por 401). */
export function assinarSessao(ouvinte: Ouvinte): () => void {
  ouvintes.add(ouvinte);
  return () => ouvintes.delete(ouvinte);
}

/** Só para testes: esquece o cache em memória. */
export function reiniciarSessaoParaTestes(): void {
  memoria = null;
  lida = false;
  ouvintes.clear();
}
