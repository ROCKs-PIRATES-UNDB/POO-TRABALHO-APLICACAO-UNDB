"use client";

import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { operacoesApi, type OperacaoAnteriorResposta } from "@/api";
import { mensagemDeErro } from "@/api/erros";
import { Cartao, CabecalhoCartao } from "@/components/layout/page-header";
import { BotaoAcao } from "@/components/terminal/actions";
import { Erro } from "@/components/terminal/campos";
import { Badge } from "@/components/ui/badge";
import {
  ROTULO_RESULTADO,
  ROTULO_TIPO_OPERACAO,
  TAMANHO_PAGINA_HISTORICO,
  mensagemSemConsultaDeHistorico,
  resultadoAnterior,
  rotuloEsperaAnterior,
} from "@/lib/historico";
import { formatarDataHora } from "@/lib/terminal";
import { cn } from "@/lib/utils";

export interface EstadoHistorico {
  /** Placa a que o estado pertence; outra placa selecionada = ainda carregando. */
  placa: string;
  status: "carregando" | "pronto" | "erro";
  itens: OperacaoAnteriorResposta[];
  total: number;
  erro: string | null;
  /** Carregando uma página adicional (os itens já carregados continuam visíveis). */
  carregandoMais: boolean;
}

export const estadoInicial = (placa: string): EstadoHistorico => ({
  placa,
  status: "carregando",
  itens: [],
  total: 0,
  erro: null,
  carregandoMais: false,
});

/**
 * Anexa uma página ao estado SÓ se ele ainda é da mesma placa (uma resposta atrasada de outra
 * placa é descartada, nunca misturada) e sem repetir operações já listadas.
 */
export function anexarPagina(
  estado: EstadoHistorico,
  placa: string,
  itens: OperacaoAnteriorResposta[],
  total: number,
): EstadoHistorico {
  if (estado.placa !== placa) return estado;
  const vistos = new Set(estado.itens.map((i) => i.id));
  return {
    ...estado,
    itens: [...estado.itens, ...itens.filter((i) => !vistos.has(i.id))],
    total,
    carregandoMais: false,
    erro: null,
  };
}

/** Falha ao carregar mais: mantém os itens e só registra o erro, e só para a mesma placa. */
export function falharPagina(
  estado: EstadoHistorico,
  placa: string,
  erro: string,
): EstadoHistorico {
  return estado.placa !== placa
    ? estado
    : { ...estado, carregandoMais: false, erro };
}

function LinhaAnterior({
  o,
  href,
  selecionada,
}: {
  o: OperacaoAnteriorResposta;
  href: string;
  selecionada: boolean;
}) {
  const resultado = resultadoAnterior(o);
  return (
    <Link
      href={href}
      scroll={false}
      aria-current={selecionada ? "true" : undefined}
      className={cn(
        "relative flex flex-col gap-1 border-b border-line px-5 py-3 transition-colors last:border-b-0 hover:bg-canvas active:bg-selected sm:flex-row sm:items-center sm:gap-4",
        selecionada &&
          "bg-selected before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-line-brand before:content-[''] hover:bg-selected",
      )}
    >
      <div className="flex shrink-0 flex-col items-start gap-1 sm:w-[190px]">
        <span className="font-mono text-sm font-medium text-t1">{o.placa}</span>
        <Badge variant={resultado === "concluida" ? "neutral" : "attention"}>
          {ROTULO_RESULTADO[resultado]}
        </Badge>
      </div>
      <div className="min-w-0 flex-1 text-[13px] text-t2">
        <p className="break-words">
          {o.transportadora} · chegou {formatarDataHora(o.chegada_em)}
        </p>
        <p className="break-words text-t3">
          {ROTULO_TIPO_OPERACAO[o.tipo]}
          {o.iniciada_em &&
            ` · primeiro início ${formatarDataHora(o.iniciada_em)}`}
        </p>
        {o.cancelada && o.motivo_cancelamento && (
          <p className="break-words text-t3">Motivo: {o.motivo_cancelamento}</p>
        )}
      </div>
      <div className="flex shrink-0 flex-row items-baseline gap-3 sm:flex-col sm:items-end sm:gap-0">
        <span className="text-[13px] text-t1">
          {o.liberada_em
            ? `Liberada ${formatarDataHora(o.liberada_em)}`
            : "Liberação sem registro"}
        </span>
        <span className="text-xs text-t3">
          Espera: {rotuloEsperaAnterior(o.espera_minutos)}
        </span>
      </div>
      <ChevronRight
        className="hidden size-5 shrink-0 text-brand sm:block"
        aria-hidden="true"
      />
    </Link>
  );
}

/** Apresentação da seção, sem buscar nada (a busca está em `SecaoOperacoesAnteriores`). */
export function ListaOperacoesAnteriores({
  placa,
  estado,
  hrefDe,
  selecionadoId,
  aoCarregarMais,
  aoTentarNovamente,
}: {
  placa: string;
  estado: EstadoHistorico;
  hrefDe: (operacaoId: string) => string;
  selecionadoId?: string;
  aoCarregarMais?: () => void;
  aoTentarNovamente?: () => void;
}) {
  const { status, itens, total } = estado;
  return (
    <Cartao>
      <CabecalhoCartao
        titulo="Operações anteriores"
        contagem={
          status === "pronto"
            ? total === itens.length
              ? String(total)
              : `${itens.length} de ${total}`
            : undefined
        }
      />
      <p className="border-b border-line px-5 py-3 text-xs text-t3">
        Operações já liberadas ou canceladas da placa{" "}
        <span className="font-mono text-t2">{placa}</span>, da mais recente para
        a mais antiga. Não fazem parte da fila ativa.
      </p>
      {status === "carregando" && (
        <p role="status" className="px-5 py-4 text-sm text-t2">
          Carregando operações anteriores…
        </p>
      )}
      {status === "erro" && (
        <div role="alert" className="flex flex-col items-start gap-3 px-5 py-4">
          <Erro>
            {estado.erro ??
              "Não foi possível carregar as operações anteriores."}
          </Erro>
          {aoTentarNovamente && (
            <BotaoAcao variante="outline" onClick={aoTentarNovamente}>
              Tentar novamente
            </BotaoAcao>
          )}
        </div>
      )}
      {status === "pronto" && itens.length === 0 && (
        <p className="px-5 py-4 text-sm text-t2">
          Nenhuma operação anterior encontrada para a placa {placa}.
        </p>
      )}
      {status === "pronto" && itens.length > 0 && (
        <>
          <div>
            {itens.map((o) => (
              <LinhaAnterior
                key={o.id}
                o={o}
                href={hrefDe(o.id)}
                selecionada={o.id === selecionadoId}
              />
            ))}
          </div>
          {itens.length < total && aoCarregarMais && (
            <div className="flex flex-col items-start gap-2 border-t border-line px-5 py-3">
              {estado.erro && (
                <div role="alert">
                  <Erro>{estado.erro}</Erro>
                </div>
              )}
              <BotaoAcao
                variante="outline"
                onClick={aoCarregarMais}
                disabled={estado.carregandoMais}
              >
                {estado.carregandoMais ? "Carregando…" : "Carregar mais"}
              </BotaoAcao>
            </div>
          )}
        </>
      )}
    </Cartao>
  );
}

/** Estado sem consulta: busca vazia ou termo que não é uma placa completa. */
export function AvisoHistoricoPorPlaca({ termo }: { termo: string }) {
  return (
    <Cartao>
      <CabecalhoCartao titulo="Operações anteriores" />
      <p className="px-5 py-4 text-sm text-t2">
        {mensagemSemConsultaDeHistorico(termo)}
      </p>
    </Cartao>
  );
}

/**
 * Seção "Operações anteriores" da Fila: consulta `GET /operations/history` uma vez por placa
 * (mudar filtros ou selecionar uma linha não refaz a consulta) e pagina com "Carregar mais".
 */
export function SecaoOperacoesAnteriores({
  placa,
  hrefDe,
  selecionadoId,
}: {
  placa: string;
  hrefDe: (operacaoId: string) => string;
  selecionadoId?: string;
}) {
  const [guardado, setEstado] = useState<EstadoHistorico>(() =>
    estadoInicial(placa),
  );
  const [tentativa, setTentativa] = useState(0);
  // Estado de outra placa nunca aparece sob a placa atual: conta como "carregando".
  const estado = guardado.placa === placa ? guardado : estadoInicial(placa);

  useEffect(() => {
    const controle = new AbortController();
    operacoesApi
      .listarOperacoesAnteriores(
        placa,
        { limite: TAMANHO_PAGINA_HISTORICO },
        controle.signal,
      )
      .then((r) =>
        setEstado({
          ...estadoInicial(placa),
          status: "pronto",
          itens: r.itens,
          total: r.total,
        }),
      )
      .catch((x) => {
        if (controle.signal.aborted) return;
        setEstado({
          ...estadoInicial(placa),
          status: "erro",
          erro: mensagemDeErro(
            x,
            "Não foi possível carregar as operações anteriores.",
          ),
        });
      });
    return () => controle.abort();
  }, [placa, tentativa]);

  const carregarMais = useCallback(async () => {
    setEstado((e) =>
      e.placa === placa ? { ...e, carregandoMais: true, erro: null } : e,
    );
    try {
      const r = await operacoesApi.listarOperacoesAnteriores(placa, {
        limite: TAMANHO_PAGINA_HISTORICO,
        deslocamento: estado.itens.length,
      });
      setEstado((e) => anexarPagina(e, placa, r.itens, r.total));
    } catch (x) {
      setEstado((e) =>
        falharPagina(
          e,
          placa,
          mensagemDeErro(x, "Não foi possível carregar mais operações."),
        ),
      );
    }
  }, [placa, estado.itens.length]);

  return (
    <ListaOperacoesAnteriores
      placa={placa}
      estado={estado}
      hrefDe={hrefDe}
      selecionadoId={selecionadoId}
      aoCarregarMais={() => void carregarMais()}
      aoTentarNovamente={() => {
        setEstado(estadoInicial(placa));
        setTentativa((n) => n + 1);
      }}
    />
  );
}
