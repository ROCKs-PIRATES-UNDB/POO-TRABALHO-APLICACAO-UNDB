"use client";

import { useEffect, useRef, useState } from "react";
import { motoristasApi } from "@/api";
import {
  CarregadorDeTransportadoras,
  nomesDoMotorista,
  type SugestoesDoMotorista,
} from "@/lib/transportadoras-do-motorista";

/**
 * Nomes de transportadora sugeridos para o motorista identificado (`motoristaId`), carregados em
 * segundo plano assim que ele é identificado. Sem motorista, sem permissão, sem histórico ou com a
 * consulta falhando, devolve lista vazia: o campo funciona como sempre. As sugestões ficam vinculadas
 * ao motorista que as originou, então as de um motorista anterior nunca aparecem para o atual.
 */
export function useTransportadorasDoMotorista(motoristaId: string | null, habilitado: boolean): string[] {
  const [sugestoes, setSugestoes] = useState<SugestoesDoMotorista | null>(null);
  const carregador = useRef<CarregadorDeTransportadoras | null>(null);

  useEffect(() => {
    const c = new CarregadorDeTransportadoras(motoristasApi.listarTransportadorasDoMotorista, setSugestoes);
    carregador.current = c;
    return () => {
      c.invalidar();
      carregador.current = null;
    };
  }, []);

  useEffect(() => {
    if (habilitado && motoristaId) carregador.current?.carregar(motoristaId);
    else carregador.current?.invalidar();
  }, [motoristaId, habilitado]);

  return nomesDoMotorista(habilitado ? sugestoes : null, motoristaId);
}
