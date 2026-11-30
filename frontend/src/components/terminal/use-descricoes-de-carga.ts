"use client";

import { useEffect, useRef, useState } from "react";
import { operacoesApi } from "@/api";
import { CarregadorDeDescricoes } from "@/lib/descricoes-de-carga";

/**
 * Descrições de carga já usadas, para sugerir no campo Descrição da carga. Carrega UMA vez, em
 * segundo plano, quando `habilitado` (a pessoa pode registrar chegada); sem permissão, sem histórico
 * ou com a consulta falhando, devolve lista vazia e o campo funciona como sempre. A consulta é
 * cancelada ao desmontar (ou ao perder a permissão) e a resposta tardia é descartada.
 */
export function useDescricoesDeCarga(habilitado: boolean): string[] {
  const [descricoes, setDescricoes] = useState<string[]>([]);
  const carregador = useRef<CarregadorDeDescricoes | null>(null);

  useEffect(() => {
    const c = new CarregadorDeDescricoes(operacoesApi.listarDescricoesDeCarga, setDescricoes);
    carregador.current = c;
    return () => {
      c.cancelar();
      carregador.current = null;
    };
  }, []);

  useEffect(() => {
    if (habilitado) carregador.current?.iniciar();
    else carregador.current?.cancelar();
  }, [habilitado]);

  return habilitado ? descricoes : [];
}
