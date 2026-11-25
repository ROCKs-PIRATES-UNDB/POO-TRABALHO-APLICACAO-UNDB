import { api } from "../cliente";
import type {
  AcessoCriarEntrada,
  FuncionarioAtualizarEntrada,
  FuncionarioCriarEntrada,
  FuncionarioResposta,
  RedefinirSenhaEntrada,
} from "../contrato";

const base = (id: string) => `/employees/${encodeURIComponent(id)}`;

/** Só ADMINISTRADOR. */
export const listarFuncionarios = () => api.get<FuncionarioResposta[]>("/employees");
export const criarFuncionario = (dados: FuncionarioCriarEntrada) => api.post<FuncionarioResposta>("/employees", dados);
export const atualizarFuncionario = (id: string, dados: FuncionarioAtualizarEntrada) =>
  api.patch<FuncionarioResposta>(base(id), dados);
export const criarAcesso = (id: string, dados: AcessoCriarEntrada) => api.post<null>(`${base(id)}/access`, dados);
export const redefinirSenha = (id: string, dados: RedefinirSenhaEntrada) =>
  api.post<null>(`${base(id)}/reset-password`, dados);
