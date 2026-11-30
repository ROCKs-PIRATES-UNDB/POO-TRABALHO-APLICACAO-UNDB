"use client";

import { useEffect, useRef, useState } from "react";
import { operacoesApi } from "@/api";
import { adaptarOpcoesDeEntrada } from "@/api/adaptadores";
import { mensagemDeErro } from "@/api/erros";
import { CarregadorDeOpcoesDeEntrada, type EstadoDasOpcoes } from "@/lib/opcoes-de-entrada";
import { useFotoTerminal } from "@/store/use-terminal";

const CARREGANDO: EstadoDasOpcoes = { status: "carregando" };

/**
 * Vagas da operação com a compatibilidade calculada pelo servidor (`yard-entry-options`). Consulta
 * ao abrir o formulário (não para todas as operações do terminal), de novo quando o terminal é
 * atualizado e quando `recarregar` é chamado (nova tentativa; depois de um 409). Ao trocar de
 * operação ou fechar, a consulta é cancelada e a resposta tardia é descartada; opções de outra
 * operação nunca são devolvidas.
 */
export function useOpcoesDeEntrada(operacaoId: string): {
  estado: EstadoDasOpcoes;
  recarregar: (silencioso?: boolean) => void;
} {
  const { atualizadoEm } = useFotoTerminal();
  const [visto, setVisto] = useState<{ operacaoId: string; estado: EstadoDasOpcoes } | null>(null);
  const carregador = useRef<CarregadorDeOpcoesDeEntrada | null>(null);

  useEffect(() => {
    const c = new CarregadorDeOpcoesDeEntrada(
      (id, signal) => operacoesApi.opcoesDeEntrada(id, signal).then(adaptarOpcoesDeEntrada),
      (id, estado) => setVisto({ operacaoId: id, estado }),
      (erro) => mensagemDeErro(erro, "Não foi possível consultar as vagas. Tente novamente."),
    );
    carregador.current = c;
    c.carregar(operacaoId);
    return () => {
      c.cancelar();
      carregador.current = null;
    };
  }, [operacaoId]);

  useEffect(() => {
    carregador.current?.atualizar();
  }, [atualizadoEm]);

  return {
    estado: visto?.operacaoId === operacaoId ? visto.estado : CARREGANDO,
    recarregar: (silencioso = false) => carregador.current?.carregar(operacaoId, { silencioso }),
  };
}
