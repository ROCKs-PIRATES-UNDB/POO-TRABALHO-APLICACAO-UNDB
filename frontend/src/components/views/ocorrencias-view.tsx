"use client";

import { RefreshCw, ServerCrash } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { gestaoApi, type OcorrenciaGlobalResposta, type OcorrenciasResposta } from "@/api";
import { mensagemDeErro } from "@/api/erros";
import { ContextPanel } from "@/components/layout/context-panel";
import { Cartao, CabecalhoCartao, PageHeader } from "@/components/layout/page-header";
import { Acao, BotaoAcao, ChipLink } from "@/components/terminal/actions";
import { AcoesOcorrencia } from "@/components/terminal/acoes-recursos";
import { Campo, SecaoPainel } from "@/components/terminal/details";
import { SeverityIndicator } from "@/components/terminal/indicators";
import { OcorrenciaGlobalRow } from "@/components/terminal/rows";
import { Badge } from "@/components/ui/badge";
import {
  FILTRO_PADRAO,
  FILTROS,
  LIMITE_INICIAL,
  LIMITE_MAXIMO,
  MENSAGEM_VAZIA,
  ROTULO_TIPO_RECURSO,
  acharOcorrencia,
  atingiuOLimite,
  consultaDoFiltro,
  contagemDaAba,
  haMaisParaMostrar,
  lerFiltroEstado,
  operacaoFinalizada,
  proximoLimite,
  rotuloDaOperacao,
  type FiltroEstado,
} from "@/lib/ocorrencias-globais";
import {
  ROTULO_IMPACTO,
  ROTULO_SEVERIDADE,
  ROTULO_TIPO_OCORRENCIA,
  formatarDataHora,
  nivelVisual,
  parametro,
} from "@/lib/terminal";
import { montarHref } from "@/lib/terminal-contexto";
import { useParametros } from "@/store/use-contexto";
import { useFotoTerminal } from "@/store/use-terminal";

interface PaginaCarregada {
  filtro: FiltroEstado;
  dados: OcorrenciasResposta;
}

const LIMITES_INICIAIS: Record<FiltroEstado, number> = { ABERTA: LIMITE_INICIAL, RESOLVIDA: LIMITE_INICIAL, todas: LIMITE_INICIAL };

const hrefDaLista = (filtro: FiltroEstado, ocorrencia?: string) =>
  montarHref("/ocorrencias", { estado: filtro === FILTRO_PADRAO ? undefined : filtro, ocorrencia });

/** Painel lateral: tudo o que a API informa da ocorrência e da operação, mais a resolução. */
function PainelOcorrenciaGlobal({ item, aoResolver }: { item: OcorrenciaGlobalResposta; aoResolver: () => void }) {
  const { ocorrencia: o, operacao: op } = item;
  const aberta = o.estado === "ABERTA";
  return (
    <>
      <header className="flex flex-col gap-1">
        <div className="flex flex-wrap items-center gap-3">
          <SeverityIndicator nivel={nivelVisual(o.severidade)} rotulo={ROTULO_SEVERIDADE[o.severidade]} />
          <Badge variant={aberta ? "attention" : "neutral"}>{aberta ? "Aberta" : "Resolvida"}</Badge>
        </div>
        <h2 className="text-xl font-semibold text-t1">{ROTULO_TIPO_OCORRENCIA[o.tipo]}</h2>
        <p className="text-sm text-t2">{o.descricao}</p>
      </header>

      <dl>
        <Campo rotulo="Caminhão">
          <span className="font-mono font-medium">{op.placa}</span>
        </Campo>
        <Campo rotulo="Transportadora">{op.transportadora}</Campo>
        <Campo rotulo="Operação">
          {op.tipo === "carga" ? "Carga" : "Descarga"} · {rotuloDaOperacao(op)}
        </Campo>
        <Campo rotulo="Impacto">{ROTULO_IMPACTO[o.impacto]}</Campo>
        {o.recurso_tipo && <Campo rotulo="Recurso">{ROTULO_TIPO_RECURSO[o.recurso_tipo]}</Campo>}
        <Campo rotulo="Registrada">{formatarDataHora(o.criada_em)}</Campo>
        {o.resolvida_em && <Campo rotulo="Resolvida">{formatarDataHora(o.resolvida_em)}</Campo>}
      </dl>

      <SecaoPainel titulo="Operação relacionada">
        {operacaoFinalizada(op) ? (
          <p className="text-sm text-t2">
            Esta operação já foi finalizada e não aparece mais na Fila. A ocorrência e o histórico continuam registrados.
          </p>
        ) : (
          <Acao href={montarHref("/fila", { caminhao: op.placa })} variante="outline" tamanho="lg" scroll>
            Ver {op.placa} na Fila
          </Acao>
        )}
      </SecaoPainel>

      <div className="mt-auto flex flex-col gap-3 pt-2">
        {aberta ? (
          <AcoesOcorrencia id={o.id} operacaoId={op.id} tipo={o.tipo} aberta aoResolver={aoResolver} />
        ) : (
          <p className="text-xs text-t3">Ocorrência resolvida. O registro permanece consultável.</p>
        )}
      </div>
    </>
  );
}

function Carregando() {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className="flex flex-col gap-px bg-line">
      {[0, 1, 2].map((i) => (
        <div key={i} className="h-[88px] animate-pulse bg-surface" />
      ))}
      <span className="sr-only">Carregando ocorrências…</span>
    </div>
  );
}

function ErroDeCarga({ mensagem, aoTentar }: { mensagem: string; aoTentar: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3">
      <div className="flex items-start gap-3 rounded-ds-lg border-[1.5px] border-critical bg-surface p-4 text-sm text-t1">
        <ServerCrash className="mt-0.5 size-5 shrink-0 text-critical" aria-hidden="true" />
        <div className="flex flex-col gap-1">
          <p className="font-medium">Não foi possível carregar as ocorrências</p>
          <p className="text-t2">{mensagem}</p>
        </div>
      </div>
      <BotaoAcao variante="outline" onClick={aoTentar}>
        <RefreshCw className="size-4" aria-hidden="true" />
        Tentar novamente
      </BotaoAcao>
    </div>
  );
}

/**
 * Gestão global de ocorrências (E6.2): todas as ocorrências do terminal, inclusive as de operações
 * já finalizadas, com filtro por estado, detalhe e resolução. Os dados vêm de `GET /occurrences`;
 * a resolução é a ação que já existia (`resolve`), autorizada pelo servidor.
 */
export function OcorrenciasView() {
  const sp = useParametros();
  const router = useRouter();
  const foto = useFotoTerminal();
  const filtro = lerFiltroEstado(parametro(sp, "estado"));
  const idSelecionado = parametro(sp, "ocorrencia");

  const [limites, setLimites] = useState(LIMITES_INICIAIS);
  const limite = limites[filtro];
  const [pagina, setPagina] = useState<PaginaCarregada | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const sequencia = useRef(0);

  const carregar = useCallback(async () => {
    const minha = ++sequencia.current;
    try {
      const dados = await gestaoApi.listarOcorrencias(consultaDoFiltro(filtro, limite));
      if (minha !== sequencia.current) return; // chegou depois de uma consulta mais nova
      setPagina({ filtro, dados });
      setErro(null);
    } catch (x) {
      if (minha !== sequencia.current) return;
      setErro(mensagemDeErro(x, "Não foi possível carregar as ocorrências. Tente novamente."));
    }
  }, [filtro, limite]);

  // Relê ao abrir, ao trocar de aba, ao pedir mais e sempre que o terminal for relido (depois de
  // qualquer ação e na atualização periódica).
  useEffect(() => {
    // A leitura só altera o estado depois da resposta (assíncrono); mesmo padrão de FuncionariosView.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void carregar();
  }, [carregar, foto.atualizadoEm]);

  const tentarNovamente = () => {
    setErro(null);
    void carregar();
  };

  const daAba = pagina?.filtro === filtro ? pagina.dados : null;
  const selecionada = acharOcorrencia(daAba, idSelecionado);
  const aoResolver = () => {
    void carregar();
    // Na aba "Abertas" a ocorrência resolvida sai da lista: fecha o painel. Nas demais, continua
    // à vista já com o estado novo.
    if (filtro === FILTRO_PADRAO) router.replace(hrefDaLista(filtro), { scroll: false });
  };

  const total = pagina ? contagemDaAba(pagina.dados, filtro) : undefined;

  return (
    <div className="flex">
      <main className="flex min-w-0 flex-1 flex-col gap-6 p-6">
        <PageHeader
          titulo="Ocorrências"
          descricao="Todas as ocorrências do terminal, inclusive as de operações já finalizadas."
        />

        <nav aria-label="Filtrar por estado" className="flex flex-wrap gap-2">
          {FILTROS.map((f) => (
            <ChipLink
              key={f.valor}
              href={hrefDaLista(f.valor)}
              selecionado={f.valor === filtro}
              contagem={pagina ? contagemDaAba(pagina.dados, f.valor) : undefined}
            >
              {f.rotulo}
            </ChipLink>
          ))}
        </nav>

        {erro && (daAba === null ? <ErroDeCarga mensagem={erro} aoTentar={tentarNovamente} /> : (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-ds-lg border border-attention bg-surface px-4 py-2 text-sm text-t1">
            <span>Dados desatualizados. {erro}</span>
            <BotaoAcao variante="outline" tamanho="sm" onClick={tentarNovamente}>Tentar novamente</BotaoAcao>
          </div>
        ))}

        {(daAba !== null || !erro) && (
          <Cartao>
            <CabecalhoCartao
              titulo={FILTROS.find((f) => f.valor === filtro)?.rotulo ?? "Ocorrências"}
              contagem={daAba && total !== undefined ? `${daAba.itens.length}${haMaisParaMostrar(daAba) ? ` de ${daAba.total}` : ""}` : undefined}
            />
            {daAba === null ? (
              <Carregando />
            ) : daAba.itens.length === 0 ? (
              <p className="px-5 py-8 text-sm text-t2">{MENSAGEM_VAZIA[filtro]}</p>
            ) : (
              daAba.itens.map(({ ocorrencia: o, operacao: op }) => (
                <OcorrenciaGlobalRow
                  key={o.id}
                  href={hrefDaLista(filtro, o.id)}
                  selecionado={o.id === idSelecionado}
                  nivel={nivelVisual(o.severidade)}
                  rotuloSeveridade={ROTULO_SEVERIDADE[o.severidade]}
                  aberta={o.estado === "ABERTA"}
                  titulo={ROTULO_TIPO_OCORRENCIA[o.tipo]}
                  descricao={o.descricao}
                  placa={op.placa}
                  operacao={rotuloDaOperacao(op)}
                  registrada={formatarDataHora(o.criada_em)}
                />
              ))
            )}
          </Cartao>
        )}

        {daAba && haMaisParaMostrar(daAba) && (
          <div className="flex flex-col items-start gap-2">
            {atingiuOLimite(daAba, limite) ? (
              <p className="text-sm text-t2">
                Mostrando as {LIMITE_MAXIMO} mais recentes de {daAba.total}. Use as abas para reduzir a lista.
              </p>
            ) : (
              <BotaoAcao variante="outline" onClick={() => setLimites((l) => ({ ...l, [filtro]: proximoLimite(l[filtro]) }))}>
                Mostrar mais
              </BotaoAcao>
            )}
          </div>
        )}
      </main>

      {daAba && idSelecionado && (
        <ContextPanel rotulo="Detalhe da ocorrência" fecharHref={hrefDaLista(filtro)}>
          {selecionada ? (
            <PainelOcorrenciaGlobal item={selecionada} aoResolver={aoResolver} />
          ) : (
            <div className="flex flex-col gap-3">
              <h2 className="text-xl font-semibold text-t1">Ocorrência não encontrada nesta lista</h2>
              <p className="text-sm text-t2">
                Ela pode ter sido resolvida, estar em outra aba ou além das ocorrências já carregadas.
              </p>
              <Acao href={hrefDaLista("todas")} variante="outline" tamanho="lg">
                Ver todas as ocorrências
              </Acao>
            </div>
          )}
        </ContextPanel>
      )}
    </div>
  );
}
