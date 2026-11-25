"use client";

import { useEffect, useMemo, useSyncExternalStore } from "react";
import { assinarDados, agoraDoTerminal, atualizar, lerFoto, lerFotoServidor, type FotoTerminal } from "./terminal-dados";
import { executar } from "./acoes";
import type { Terminal } from "./terminal-modelo";

/** Fotografia completa (status, erro, hora da última leitura). */
export const useFotoTerminal = (): FotoTerminal => useSyncExternalStore(assinarDados, lerFoto, lerFotoServidor);

/** Relógio do terminal (ms) com resolução de minuto; `0` antes de haver dados. */
const assinarRelogio = (aoMudar: () => void) => {
  const id = setInterval(aoMudar, 15_000);
  return () => clearInterval(id);
};
const minutoAtual = () => Math.floor(agoraDoTerminal() / 60_000) * 60_000;
export const useAgora = (): number => {
  const foto = useFotoTerminal();
  const minuto = useSyncExternalStore(assinarRelogio, minutoAtual, () => 0);
  return foto.terminal ? minuto : 0;
};

/** Terminal no formato consumido pelas telas, junto do instante usado nos cálculos. */
export function useTerminal(): { terminal: Terminal; agora: Date } | null {
  const foto = useFotoTerminal();
  return useMemo(() => (foto.terminal ? { terminal: foto.terminal, agora: new Date(foto.agora) } : null), [foto.terminal, foto.agora]);
}

const ACOES = { executar } as const;
export const useAcoes = (): typeof ACOES => ACOES;

const INTERVALO_ATUALIZACAO_MS = 30_000;

/**
 * Mantém os dados atualizados enquanto a tela está montada: leitura periódica (só com a aba
 * visível) e ao voltar para a aba. Usado uma vez, no layout autenticado.
 */
export function useAtualizacaoPeriodica(): void {
  useEffect(() => {
    const tick = () => {
      if (document.visibilityState === "visible") void atualizar();
    };
    const id = setInterval(tick, INTERVALO_ATUALIZACAO_MS);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
    };
  }, []);
}
