"use client";

/**
 * Sessão do usuário: login, restauração ao recarregar, logout e queda de sessão por 401.
 *
 * Estados: "carregando" (verificando o token guardado em `/auth/me`), "autenticado" e
 * "anonimo". Nunca guarda a senha. O token vive em `src/api/sessao.ts`.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { ErroApi } from "@/api/erros";
import { assinarSessao, guardarSessao, lerSessao, limparSessao } from "@/api/sessao";
import type { SessaoResposta, UsuarioResposta } from "@/api/contrato";
import { authApi } from "@/api";
import type { Permissao } from "./permissoes";

export type StatusSessao = "carregando" | "autenticado" | "anonimo";

export interface ContextoAuth {
  status: StatusSessao;
  usuario: UsuarioResposta | null;
  /** Falha ao restaurar a sessão por indisponibilidade do servidor (não é sessão vencida). */
  erroRestauracao: string | null;
  entrar: (login: string, senha: string) => Promise<void>;
  sair: () => void;
  trocarSenha: (senhaAtual: string, novaSenha: string) => Promise<void>;
  /** A função do usuário tem a permissão? (só para mostrar/esconder; o servidor decide.) */
  pode: (permissao: Permissao) => boolean;
  tentarRestaurar: () => void;
}

const Contexto = createContext<ContextoAuth | null>(null);

function iniciar(sessao: SessaoResposta) {
  guardarSessao({ token: sessao.access_token, expiraEm: sessao.expires_at });
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<StatusSessao>("carregando");
  const [usuario, setUsuario] = useState<UsuarioResposta | null>(null);
  const [erroRestauracao, setErroRestauracao] = useState<string | null>(null);
  const [tentativa, setTentativa] = useState(0);

  // Restaura a sessão ao carregar a página: o token guardado só vale se `/auth/me` confirmar.
  useEffect(() => {
    let ativo = true;
    async function restaurar() {
      if (!lerSessao()) {
        if (ativo) {
          setUsuario(null);
          setStatus("anonimo");
        }
        return;
      }
      if (ativo) {
        setStatus("carregando");
        setErroRestauracao(null);
      }
      try {
        const u = await authApi.usuarioAtual();
        if (!ativo) return;
        setUsuario(u);
        setStatus("autenticado");
      } catch (e: unknown) {
        if (!ativo) return;
        if (e instanceof ErroApi && (e.naoAutenticado || e.semPermissao)) {
          limparSessao();
          setUsuario(null);
        } else {
          // Servidor fora do ar: mantém o token e deixa tentar de novo, sem derrubar a sessão.
          setErroRestauracao(e instanceof ErroApi ? e.message : "Não foi possível verificar a sessão.");
        }
        setStatus("anonimo");
      }
    }
    void restaurar();
    return () => {
      ativo = false;
    };
  }, [tentativa]);

  // Qualquer 401 do cliente HTTP descarta o token: volta ao login.
  useEffect(
    () =>
      assinarSessao(() => {
        if (!lerSessao()) {
          setUsuario(null);
          setStatus("anonimo");
        }
      }),
    [],
  );

  const entrar = useCallback(async (login: string, senha: string) => {
    const sessao = await authApi.entrar({ login: login.trim(), senha });
    iniciar(sessao);
    setUsuario(sessao.usuario);
    setErroRestauracao(null);
    setStatus("autenticado");
  }, []);

  const sair = useCallback(() => {
    limparSessao();
    setUsuario(null);
    setStatus("anonimo");
  }, []);

  const trocarSenha = useCallback(async (senhaAtual: string, novaSenha: string) => {
    const sessao = await authApi.trocarSenha({ senha_atual: senhaAtual, nova_senha: novaSenha });
    iniciar(sessao);
    setUsuario(sessao.usuario);
  }, []);

  const valor = useMemo<ContextoAuth>(() => {
    const permissoes = new Set(usuario?.permissoes ?? []);
    return {
      status,
      usuario,
      erroRestauracao,
      entrar,
      sair,
      trocarSenha,
      pode: (p) => permissoes.has(p),
      tentarRestaurar: () => setTentativa((n) => n + 1),
    };
  }, [status, usuario, erroRestauracao, entrar, sair, trocarSenha]);

  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

export function useAuth(): ContextoAuth {
  const c = useContext(Contexto);
  if (!c) throw new Error("useAuth deve ser usado dentro de <AuthProvider>.");
  return c;
}
