import { api } from "../cliente";
import type { LoginEntrada, SessaoResposta, TrocaDeSenhaEntrada, UsuarioResposta } from "../contrato";

export const entrar = (dados: LoginEntrada) =>
  api.post<SessaoResposta>("/auth/login", dados, { publica: true });

export const usuarioAtual = () => api.get<UsuarioResposta>("/auth/me");

/** Devolve uma sessão nova: os tokens anteriores deixam de valer. */
export const trocarSenha = (dados: TrocaDeSenhaEntrada) => api.post<SessaoResposta>("/auth/change-password", dados);
