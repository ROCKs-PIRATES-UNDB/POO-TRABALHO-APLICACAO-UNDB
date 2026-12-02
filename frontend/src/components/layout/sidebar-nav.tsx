"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BarChart3, LayoutDashboard, Gauge, LayoutGrid, ListOrdered, TriangleAlert, Users, type LucideIcon } from "lucide-react";
import { useAuth } from "@/auth/auth-provider";
import type { Permissao } from "@/auth/permissoes";
import { cn } from "@/lib/utils";

interface Item {
  href: string;
  rotulo: string;
  icone: LucideIcon;
  /** Só aparece para quem tem a permissão. */
  permissao?: Permissao;
}

interface Grupo {
  rotulo: string;
  itens: Item[];
}

/** Ordem e agrupamento do menu: operação ao vivo, registros e administração de acessos. */
const GRUPOS: Grupo[] = [
  {
    rotulo: "Operação",
    itens: [
      { href: "/dashboard", rotulo: "Painel", icone: LayoutDashboard },
      { href: "/fila", rotulo: "Fila", icone: ListOrdered },
      { href: "/patio", rotulo: "Pátio e docas", icone: LayoutGrid },
    ],
  },
  {
    rotulo: "Registros",
    itens: [
      { href: "/ocorrencias", rotulo: "Ocorrências", icone: TriangleAlert },
      { href: "/relatorios", rotulo: "Relatórios", icone: BarChart3 },
    ],
  },
  {
    rotulo: "Administração",
    itens: [
      { href: "/funcionarios", rotulo: "Funcionários", icone: Users, permissao: "gerenciar_funcionarios" },
      { href: "/capacidade", rotulo: "Capacidade", icone: Gauge, permissao: "adicionar_vagas" },
    ],
  },
];

export function SidebarNav() {
  const pathname = usePathname();
  const { pode } = useAuth();
  // Grupo sem item visível para este usuário não aparece (nem o rótulo).
  const grupos = GRUPOS.map((g) => ({ ...g, itens: g.itens.filter((i) => !i.permissao || pode(i.permissao)) })).filter(
    (g) => g.itens.length > 0,
  );
  const itens = grupos.flatMap((g) => g.itens);
  return (
    <>
    <nav
      aria-label="Navegação principal (compacta)"
      className="flex gap-1 overflow-x-auto border-b border-line bg-surface px-2 md:hidden"
    >
      {itens.map(({ href, rotulo, icone: Icone }) => {
        const ativo = pathname === href;
        return (
          <Link
            key={href}
            href={href}
            aria-current={ativo ? "page" : undefined}
            className={cn(
              "flex items-center gap-2 border-b-[3px] border-transparent px-3 py-3 text-sm whitespace-nowrap text-t2",
              ativo && "border-line-brand font-medium text-brand",
            )}
          >
            <Icone className="size-4" aria-hidden="true" />
            {rotulo}
          </Link>
        );
      })}
    </nav>
    <nav
      aria-label="Navegação principal"
      className="sticky top-14 hidden h-[calc(100vh-56px)] w-24 shrink-0 flex-col gap-1 border-r border-line bg-surface py-3 md:flex"
    >
      {grupos.map((grupo, indice) => (
        <div key={grupo.rotulo} className={cn("flex flex-col gap-1", indice > 0 && "mt-3")}>
          <p className="px-1 pb-1 text-center text-[10px] tracking-wide text-t3 uppercase">{grupo.rotulo}</p>
          {grupo.itens.map(({ href, rotulo, icone: Icone }) => {
            const ativo = pathname === href;
            return (
              <Link
                key={href}
                href={href}
                aria-current={ativo ? "page" : undefined}
                className={cn(
                  "flex flex-col items-center gap-1 border-l-[3px] border-transparent px-1 py-2.5 text-center text-xs text-t2 hover:bg-canvas",
                  ativo && "border-line-brand bg-selected font-medium text-brand hover:bg-selected",
                )}
              >
                <Icone className="size-5" aria-hidden="true" />
                {rotulo}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
    </>
  );
}
