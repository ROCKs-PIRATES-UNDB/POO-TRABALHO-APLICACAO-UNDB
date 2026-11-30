"use client";

import { Plus, Search } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useAuth } from "@/auth/auth-provider";
import { LogoTerminal } from "@/components/brand/logo-terminal";
import { Acao } from "@/components/terminal/actions";
import { montarHref } from "@/lib/terminal-contexto";
import { useAgora } from "@/store/use-terminal";
import { MenuUsuario } from "./menu-usuario";

const diaFormatador = new Intl.DateTimeFormat("pt-BR", {
  weekday: "short",
  day: "2-digit",
  month: "2-digit",
  timeZone: "America/Sao_Paulo",
});
const horaFormatador = new Intl.DateTimeFormat("pt-BR", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "America/Sao_Paulo",
});

/** "seg., 09/11 · 14:35" a partir do relógio do navegador. */
function DataHora() {
  const agora = useAgora();
  if (!agora) return <span aria-hidden="true">&nbsp;</span>;
  const d = new Date(agora);
  return (
    <time dateTime={d.toISOString()}>
      {diaFormatador.format(d).replace(".,", ",")} · {horaFormatador.format(d)}
    </time>
  );
}

/**
 * Busca global por placa. É um formulário GET para `/fila?q=`, então a URL é a
 * fonte do termo aplicado: o campo nasce com esse termo (também ao recarregar) e
 * é remontado quando ele muda (ex.: "Limpar busca"). O formulário envia só `q`,
 * então uma nova pesquisa substitui a anterior, sem herdar outros parâmetros.
 */
export function CampoBuscaPlaca({ termoAplicado }: { termoAplicado: string }) {
  return (
    <form action="/fila" role="search" className="mx-auto w-full max-w-[440px]">
      <label className="relative block">
        <span className="sr-only">Buscar caminhão por placa</span>
        <Search
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-t3"
          aria-hidden="true"
        />
        <input
          key={termoAplicado}
          type="search"
          name="q"
          defaultValue={termoAplicado}
          placeholder="Buscar placa do caminhão"
          className="h-9 w-full rounded-ds-lg border border-line-resource bg-surface pr-3 pl-9 text-sm text-t1 placeholder:text-t3"
        />
      </label>
    </form>
  );
}

/**
 * Único ponto que lê a URL. `useSearchParams()` em rota estática exige um `Suspense`
 * acima dele (a barra fica no layout, fora do `Suspense` de cada página), então a
 * leitura vive aqui e a `TopBar` a envolve em uma fronteira própria.
 */
function BuscaPlacaDaUrl() {
  const termoAplicado = useSearchParams().get("q") ?? "";
  return <CampoBuscaPlaca termoAplicado={termoAplicado} />;
}

export function TopBar() {
  const { pode } = useAuth();
  return (
    // md+: pr-6 leva a borda direita da barra à margem de 24 px (p-6) do conteúdo das páginas.
    <header className="sticky top-0 z-30 flex h-14 items-center gap-4 border-b border-line bg-surface px-4 md:pr-6">
      <div className="flex items-center gap-2">
        {/* md+: a sidebar fica à esquerda (w-24); a margem leva o centro do símbolo ao eixo dos ícones dela. */}
        <LogoTerminal tamanho={32} className="mt-px size-8 shrink-0 text-brand md:ml-[17px]" />
        {/* Só o símbolo até 1132 px; o texto volta a partir de 1133 px (abaixo de 640 px já era oculto). */}
        <span className="hidden text-base font-semibold text-t1 min-[1133px]:inline">
          Terminal Portuário
        </span>
      </div>

      <Suspense fallback={<CampoBuscaPlaca termoAplicado="" />}>
        <BuscaPlacaDaUrl />
      </Suspense>

      <span className="hidden text-sm text-t3 lg:inline">
        <DataHora />
      </span>
      <MenuUsuario />
      {/* Ação global (Figma 10 · Shell / Top bar): contornada, 28 px, último item à direita. O formulário abre no Painel. */}
      {pode("registrar_chegada") && (
        <Acao href={montarHref("/dashboard", { registrar: "chegada" })} variante="outline" tamanho="xs">
          <Plus className="size-4" aria-hidden="true" />
          <span className="max-sm:sr-only">Registrar chegada</span>
        </Acao>
      )}
    </header>
  );
}
