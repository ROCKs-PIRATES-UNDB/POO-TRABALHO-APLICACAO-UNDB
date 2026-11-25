"use client";

import { RefreshCw, ServerCrash } from "lucide-react";
import { BotaoAcao } from "@/components/terminal/actions";
import { atualizar } from "@/store/terminal-dados";
import { useFotoTerminal } from "@/store/use-terminal";

/**
 * Estado das telas enquanto não há dados do servidor: carregamento ou, se a primeira leitura
 * falhou, erro com a mensagem da API e "Tentar novamente".
 */
export function EsqueletoPagina() {
  const foto = useFotoTerminal();
  if (foto.status === "erro" && foto.erro) {
    return (
      <div className="flex" role="alert">
        <main className="flex min-w-0 flex-1 flex-col items-start gap-4 p-6">
          <div className="flex items-start gap-3 rounded-ds-lg border-[1.5px] border-critical bg-surface p-4 text-sm text-t1">
            <ServerCrash className="mt-0.5 size-5 shrink-0 text-critical" aria-hidden="true" />
            <div className="flex flex-col gap-1">
              <p className="font-medium">Não foi possível carregar os dados do terminal</p>
              <p className="text-t2">{foto.erro.message}</p>
            </div>
          </div>
          <BotaoAcao variante="outline" onClick={() => void atualizar(true)}>
            <RefreshCw className="size-4" aria-hidden="true" />
            Tentar novamente
          </BotaoAcao>
        </main>
      </div>
    );
  }
  return (
    <div className="flex" role="status" aria-live="polite" aria-busy="true">
      <main className="flex min-w-0 flex-1 flex-col gap-8 p-6">
        <div className="h-8 w-48 animate-pulse rounded-ds-md bg-line" />
        <div className="h-44 animate-pulse rounded-ds-lg border border-line bg-surface" />
        <div className="h-28 animate-pulse rounded-ds-lg border border-line bg-surface" />
        <div className="h-64 animate-pulse rounded-ds-lg border border-line bg-surface" />
        <span className="sr-only">Carregando…</span>
      </main>
    </div>
  );
}

/** Faixa mostrada quando há dados antigos na tela e a última atualização falhou. */
export function AvisoDadosDesatualizados() {
  const foto = useFotoTerminal();
  if (!foto.terminal || !foto.erro) return null;
  const hora = foto.atualizadoEm
    ? new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit" }).format(new Date(foto.atualizadoEm))
    : null;
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 border-b border-attention bg-surface px-4 py-2 text-sm text-t1">
      <span>
        Dados desatualizados{hora ? ` (última leitura às ${hora})` : ""}. {foto.erro.message}
      </span>
      <BotaoAcao variante="outline" tamanho="sm" onClick={() => void atualizar(true)} disabled={foto.atualizando}>
        {foto.atualizando ? "Atualizando…" : "Tentar novamente"}
      </BotaoAcao>
    </div>
  );
}
