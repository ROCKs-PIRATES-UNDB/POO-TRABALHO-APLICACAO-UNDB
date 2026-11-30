"use client";

import { opcoesDoSeletor, resumoDasVagas, type EstadoDasOpcoes } from "@/lib/opcoes-de-entrada";
import { Nota } from "./acao-form";
import { BotaoAcao } from "./actions";
import { CampoSelecao } from "./campos";

/**
 * Seletor de vaga da autorização de entrada, por estado da consulta de opções: carregando, erro
 * (com nova tentativa) ou pronto. Vagas que o servidor marcou como indisponíveis ficam
 * desabilitadas, com o motivo no texto da opção (não só na cor); se nenhuma serve, o seletor mostra
 * isso e não há vaga marcada. Nada aqui decide compatibilidade.
 */
export function CampoDeVaga({
  estado,
  vagaId,
  aoEscolher,
  aoTentarNovamente,
}: {
  estado: EstadoDasOpcoes;
  /** A vaga marcada (`""` = nenhuma). */
  vagaId: string;
  aoEscolher: (vagaId: string) => void;
  aoTentarNovamente: () => void;
}) {
  if (estado.status === "carregando") {
    return (
      <div role="status">
        <Nota>Consultando as vagas compatíveis com a carga…</Nota>
      </div>
    );
  }
  if (estado.status === "erro") {
    return (
      <div role="alert">
        <Nota tom="atencao">
          <p>{estado.mensagem}</p>
          <BotaoAcao variante="outline" tamanho="md" className="mt-2" onClick={aoTentarNovamente}>
            Tentar novamente
          </BotaoAcao>
        </Nota>
      </div>
    );
  }
  return (
    <>
      <CampoSelecao
        rotulo="Vaga no pátio"
        value={vagaId}
        onChange={(e) => aoEscolher(e.target.value)}
        autoFocus
        dica={`${resumoDasVagas(estado.vagas)} O sistema confere de novo ao confirmar.`}
        opcoes={opcoesDoSeletor(estado.vagas, vagaId)}
      />
      {vagaId === "" && (
        <div role="status">
          <Nota tom="atencao">
            <p className="font-medium">Nenhuma vaga compatível disponível no momento.</p>
            <p className="text-t2">Cada vaga mostra o motivo. A entrada fica disponível quando uma vaga compatível for liberada.</p>
          </Nota>
        </div>
      )}
    </>
  );
}
