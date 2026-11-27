/**
 * Lê da API tudo o que as telas precisam e devolve as respostas brutas. É a única função que
 * orquestra as leituras (listas + detalhes); nenhum componente faz consulta própria.
 *
 * Limitação do contrato (ver docs/integracao-api.md): `/operations` devolve só o resumo; os
 * detalhes (histórico, ocorrências, recursos da viagem) exigem `GET /operations/{id}` por
 * operação ativa. As chamadas são feitas em paralelo, com limite de concorrência.
 */
import { gestaoApi, operacoesApi, recursosApi, funcionariosApi, type UsuarioResposta } from "@/api";
import type { OperacaoResposta } from "@/api/contrato";
import { lerPendenciasFinalizadas } from "@/lib/pendencias-finalizadas";
import type { RespostasTerminal } from "./terminal-modelo";

const CONCORRENCIA = 6;

async function emLotes<T, R>(itens: readonly T[], fn: (item: T) => Promise<R>): Promise<R[]> {
  const saida: R[] = new Array(itens.length);
  let proximo = 0;
  const trabalhadores = Array.from({ length: Math.min(CONCORRENCIA, itens.length) }, async () => {
    while (proximo < itens.length) {
      const i = proximo++;
      saida[i] = await fn(itens[i]);
    }
  });
  await Promise.all(trabalhadores);
  return saida;
}

/** Início do dia no fuso do navegador até daqui a um minuto: o "hoje" do painel. */
export function periodoDeHoje(agora: Date): { de: string; ate: string } {
  const inicio = new Date(agora);
  inicio.setHours(0, 0, 0, 0);
  return { de: inicio.toISOString(), ate: new Date(agora.getTime() + 60_000).toISOString() };
}

export async function carregarRespostas(usuario: Pick<UsuarioResposta, "id" | "nome" | "funcao" | "permissoes">): Promise<RespostasTerminal> {
  const { de, ate } = periodoDeHoje(new Date());
  const administra = usuario.permissoes.includes("gerenciar_funcionarios");

  const [recursos, painel, fila, resumos, relatorio, lista, pendenciasFinalizadas] = await Promise.all([
    recursosApi.listarRecursos(),
    gestaoApi.consultarPainel(),
    gestaoApi.consultarFila(),
    operacoesApi.listarOperacoes(),
    gestaoApi.consultarRelatorio(de, ate),
    administra ? funcionariosApi.listarFuncionarios() : Promise.resolve(null),
    // Nunca rejeita: se esta consulta falhar, só o indicador secundário fica "indisponível".
    lerPendenciasFinalizadas((c) => gestaoApi.listarOcorrencias(c)),
  ]);

  const operacoes: OperacaoResposta[] = await emLotes(resumos, (r) => operacoesApi.consultarOperacao(r.id));

  const funcionarios = lista
    ? lista.map((f) => ({ id: f.id, nome: f.nome, funcao: f.funcao }))
    : [{ id: usuario.id, nome: usuario.nome, funcao: usuario.funcao }];

  return { recursos, painel, fila, operacoes, relatorio, funcionarios, pendenciasFinalizadas };
}
