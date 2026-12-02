"use client";

import { detalheDaVaga, resumoDasVagas, type EstadoDasOpcoes } from "@/lib/opcoes-de-entrada";
import { Nota } from "./acao-form";
import { BotaoAcao } from "./actions";
import { Escolha, GrupoEscolha } from "./campos";

/**
 * Lista de vagas da autorização de entrada, por estado da consulta de opções: carregando, erro
 * (com nova tentativa) ou pronto. Todas as vagas devolvidas pelo servidor aparecem; as que ele
 * marcou como indisponíveis ficam desabilitadas, com o motivo escrito sob o código (não só na cor
 * nem só dentro de uma lista recolhida). Se nenhuma serve, nada fica marcado. Nada aqui decide
 * compatibilidade.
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
      <GrupoEscolha legenda="Vaga no pátio" className="max-h-72 overflow-y-auto">
        {estado.vagas.map((v, i) => (
          <Escolha
            key={v.vaga_id}
            tipo="radio"
            name="vaga"
            value={v.vaga_id}
            rotulo={v.codigo}
            descricao={detalheDaVaga(v)}
            lateral={v.disponivel ? "Compatível" : "Indisponível"}
            checked={v.vaga_id === vagaId}
            disabled={!v.disponivel}
            onChange={() => aoEscolher(v.vaga_id)}
            autoFocus={i === estado.vagas.findIndex((x) => x.vaga_id === vagaId)}
            className="has-[:disabled]:bg-canvas has-[:disabled]:opacity-100 has-[:disabled]:[&_span]:text-t2"
          />
        ))}
      </GrupoEscolha>
      <p className="text-xs text-t3">{resumoDasVagas(estado.vagas)} O sistema confere de novo ao confirmar.</p>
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
