"use client";

import { useId, useState } from "react";
import { reagirATecla, sugestoesVisiveis } from "@/lib/lista-de-sugestoes";
import { cn } from "@/lib/utils";
import { Erro, Rotulo, borda, controle } from "./campos";

/**
 * Campo de texto livre com uma lista de sugestões abaixo (padrão WAI-ARIA combobox, foco sempre no
 * campo). As sugestões só ajudam a preencher: a pessoa pode digitar qualquer coisa, e o texto só é
 * escrito pelo campo quando ela escolhe uma opção (clique, ou Enter sobre uma opção destacada).
 *
 * - aparece com o campo focado e opções compatíveis com o texto; some quando nada corresponde, quando
 *   a única opção é o próprio texto, ao perder o foco, com Esc ou Tab, e ao escolher;
 * - sem sugestões (`sugestoes` vazio) é só um campo de texto, igual ao `CampoTexto`.
 * Os tokens e a estrutura (rótulo, erro, descrição) são os de `CampoTexto`.
 */
export interface CampoComSugestoesProps extends Omit<React.ComponentProps<"input">, "id" | "role" | "value"> {
  rotulo: string;
  erro?: string;
  value: string;
  sugestoes: readonly string[];
  /** A pessoa escolheu uma sugestão: escrever `nome` no campo. */
  aoEscolher: (nome: string) => void;
}

export function CampoComSugestoes({
  rotulo,
  erro,
  value,
  sugestoes,
  aoEscolher,
  className,
  onChange,
  onFocus,
  onBlur,
  onKeyDown,
  ...props
}: CampoComSugestoesProps) {
  const id = useId();
  const listaId = `${id}-lista`;
  const [focado, setFocado] = useState(false);
  // Fechada pela pessoa (Esc ou escolha): só volta ao digitar, ao reentrar no campo ou com ↓.
  const [fechada, setFechada] = useState(false);
  const [destaque, setDestaque] = useState<number | null>(null);

  const visiveis = sugestoesVisiveis(sugestoes, value);
  const aberta = focado && !fechada && visiveis.length > 0;
  const ativa = aberta && destaque !== null && destaque < visiveis.length ? destaque : null;

  const escolher = (nome: string) => {
    aoEscolher(nome);
    setFechada(true);
    setDestaque(null);
  };

  const aoTeclar = (e: React.KeyboardEvent<HTMLInputElement>) => {
    onKeyDown?.(e);
    if (e.defaultPrevented) return;
    const r = reagirATecla(e.key, { aberta, total: visiveis.length, destaque: ativa });
    if (r.impedirPadrao) e.preventDefault();
    if (r.pararPropagacao) e.stopPropagation(); // Esc fecha só a lista, não o painel do formulário
    setDestaque(r.destaque);
    if (r.abrir) setFechada(false);
    if (r.fechar) setFechada(true);
    if (r.selecionar !== null) escolher(visiveis[r.selecionar]);
  };

  return (
    <div className="flex flex-col gap-1.5">
      <Rotulo htmlFor={id}>{rotulo}</Rotulo>
      <div className="relative">
        <input
          id={id}
          value={value}
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={aberta}
          aria-controls={aberta ? listaId : undefined}
          aria-activedescendant={ativa !== null ? `${id}-opcao-${ativa}` : undefined}
          aria-invalid={erro ? true : undefined}
          aria-describedby={erro ? `${id}-erro` : undefined}
          className={cn(controle, "h-10", borda(erro), className)}
          onChange={(e) => {
            setFechada(false);
            setDestaque(null);
            onChange?.(e);
          }}
          onFocus={(e) => {
            setFocado(true);
            setFechada(false);
            onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocado(false);
            setDestaque(null);
            onBlur?.(e);
          }}
          onKeyDown={aoTeclar}
          {...props}
        />
        {aberta && (
          <ul
            id={listaId}
            role="listbox"
            aria-label={`Sugestões para ${rotulo}`}
            className="absolute inset-x-0 top-full z-10 mt-1 flex flex-col rounded-ds-lg border border-line bg-surface p-1 shadow-md"
          >
            {visiveis.map((nome, i) => (
              <li
                key={nome}
                id={`${id}-opcao-${i}`}
                role="option"
                aria-selected={ativa === i}
                // O mouse/toque não pode tirar o foco do campo: o blur fecharia a lista antes do clique.
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => escolher(nome)}
                className={cn(
                  "cursor-pointer rounded-ds-md border-l-2 border-transparent px-3 py-2 text-sm text-t1",
                  // Com uma opção ativa pelo teclado, só ela é realçada: o hover não cria um segundo destaque.
                  ativa === null && "hover:bg-selected",
                  ativa === i && "border-brand bg-selected font-medium",
                )}
              >
                {nome}
              </li>
            ))}
          </ul>
        )}
      </div>
      {erro && <Erro id={`${id}-erro`}>{erro}</Erro>}
    </div>
  );
}
