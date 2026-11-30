/**
 * Lê da API tudo o que as telas precisam e devolve as respostas brutas. É a única função que
 * orquestra as leituras; nenhum componente faz consulta própria.
 *
 * O detalhe das operações ativas (histórico, ocorrências, recursos da viagem) vem de UMA chamada,
 * `GET /operations/active-details` (ver docs/integracao-api.md), e não de um `GET /operations/{id}`
 * por operação.
 */
import { gestaoApi, operacoesApi, recursosApi, funcionariosApi, type UsuarioResposta } from "@/api";
import { lerPendenciasFinalizadas } from "@/lib/pendencias-finalizadas";
import type { RespostasTerminal } from "./terminal-modelo";

/** Início do dia no fuso do navegador até daqui a um minuto: o "hoje" do painel. */
export function periodoDeHoje(agora: Date): { de: string; ate: string } {
  const inicio = new Date(agora);
  inicio.setHours(0, 0, 0, 0);
  return { de: inicio.toISOString(), ate: new Date(agora.getTime() + 60_000).toISOString() };
}

export async function carregarRespostas(usuario: Pick<UsuarioResposta, "id" | "nome" | "funcao" | "permissoes">): Promise<RespostasTerminal> {
  const { de, ate } = periodoDeHoje(new Date());
  const administra = usuario.permissoes.includes("gerenciar_funcionarios");

  const [recursos, painel, fila, operacoes, finalizadas, lista, pendenciasFinalizadas] = await Promise.all([
    recursosApi.listarRecursos(),
    gestaoApi.consultarPainel(),
    gestaoApi.consultarFila(),
    operacoesApi.listarDetalhesDasOperacoesAtivas(),
    // Só a contagem de liberadas do dia: o relatório completo (RF09) é da página Relatórios.
    gestaoApi.consultarFinalizadas(de, ate),
    administra ? funcionariosApi.listarFuncionarios() : Promise.resolve(null),
    // Nunca rejeita: se esta consulta falhar, só o indicador secundário fica "indisponível".
    lerPendenciasFinalizadas((c) => gestaoApi.listarOcorrencias(c)),
  ]);

  const funcionarios = lista
    ? lista.map((f) => ({ id: f.id, nome: f.nome, funcao: f.funcao }))
    : [{ id: usuario.id, nome: usuario.nome, funcao: usuario.funcao }];

  return { recursos, painel, fila, operacoes, finalizadas, funcionarios, pendenciasFinalizadas };
}
