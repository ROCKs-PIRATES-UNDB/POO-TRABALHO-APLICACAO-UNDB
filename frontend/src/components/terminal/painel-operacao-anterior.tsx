"use client";

import { useEffect, useState } from "react";
import { operacoesApi } from "@/api";
import { adaptarOperacao, reunirOcorrencias } from "@/api/adaptadores";
import { mensagemDeErro } from "@/api/erros";
import { Erro } from "@/components/terminal/campos";
import {
  ROTULO_RESULTADO,
  resultadoAnterior,
  rotuloEsperaAnterior,
} from "@/lib/historico";
import type { TerminalCarregado } from "@/lib/terminal-contexto";
import type { OperacaoProposta } from "@/types/terminal-proposto";
import { DetalheCaminhao } from "./details";

type Carga =
  | { id: string; status: "carregando" }
  | { id: string; status: "erro"; mensagem: string }
  | { id: string; status: "pronto"; op: OperacaoProposta };

const SEM_RECURSOS = { vagas: [], docas: [], equipamentos: [] };

/**
 * Detalhe de uma operação JÁ LIBERADA, aberto pelo id (`GET /operations/{id}`). Reaproveita o
 * `DetalheCaminhao`; nada vem da store de operações ativas além de tabelas de apoio (nomes de
 * funcionários). A resposta da operação já traz histórico e ocorrências próprios.
 */
export function PainelOperacaoAnterior({
  t,
  operacaoId,
}: {
  t: TerminalCarregado;
  operacaoId: string;
}) {
  const [carga, setCarga] = useState<Carga>({
    id: operacaoId,
    status: "carregando",
  });

  useEffect(() => {
    const controle = new AbortController();
    operacoesApi
      .consultarOperacao(operacaoId)
      .then((r) => {
        if (!controle.signal.aborted)
          setCarga({
            id: operacaoId,
            status: "pronto",
            op: adaptarOperacao(r, SEM_RECURSOS, new Date()),
          });
      })
      .catch((x) => {
        if (!controle.signal.aborted)
          setCarga({
            id: operacaoId,
            status: "erro",
            mensagem: mensagemDeErro(
              x,
              "Não foi possível carregar a operação.",
            ),
          });
      });
    return () => controle.abort();
  }, [operacaoId]);

  // Nunca mostra a operação carregada antes enquanto a selecionada agora ainda não chegou.
  if (carga.id !== operacaoId || carga.status === "carregando")
    return (
      <p role="status" className="text-sm text-t2">
        Carregando operação…
      </p>
    );
  if (carga.status === "erro")
    return (
      <div role="alert">
        <Erro>{carga.mensagem}</Erro>
      </div>
    );

  const op = carga.op;
  const ocorrencias = t
    .ligacoes(reunirOcorrencias([op]), () => "")
    .map((l) => ({ ...l, href: undefined })); // o painel de ocorrência só abre as da operação ativa
  return (
    <DetalheCaminhao
      op={op}
      item={null}
      recursos={{ vaga: null, doca: null, equipamento: null }}
      etapa={{ desde: "", media: null }}
      ocorrencias={ocorrencias}
      linkPatio={null}
      responsavelDe={(id) =>
        id ? (t.funcionarios.find((f) => f.id === id)?.nome ?? null) : null
      }
      anterior={{
        resultado: ROTULO_RESULTADO[resultadoAnterior(op)],
        liberadaEm:
          [...op.historico]
            .reverse()
            .find((e) => e.estado_novo === "FINALIZADO")?.ocorrido_em ?? null,
        espera: rotuloEsperaAnterior(
          op.iniciada_em ? op.tempos_minutos.espera : null,
        ),
        motivo: op.cancelada ? op.motivo_cancelamento : null,
      }}
    />
  );
}
