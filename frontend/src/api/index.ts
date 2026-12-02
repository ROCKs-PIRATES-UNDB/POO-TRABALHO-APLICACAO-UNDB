/** Ponto único de importação da camada de API. */
export * from "./contrato";
export * from "./erros";
export { API_URL } from "./config";
export * as authApi from "./servicos/auth";
export * as operacoesApi from "./servicos/operacoes";
export * as motoristasApi from "./servicos/motoristas";
export * as recursosApi from "./servicos/recursos";
export * as gestaoApi from "./servicos/gestao";
export * as funcionariosApi from "./servicos/funcionarios";
export * as capacidadeApi from "./servicos/capacidade";
