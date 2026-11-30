"use client";

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { gestaoApi, type RelatorioResposta } from "@/api";
import { mensagemDeErro } from "@/api/erros";
import { Cartao, CabecalhoCartao, PageHeader } from "@/components/layout/page-header";
import {
  BlocoCaminhoesQueMaisEsperaram,
  BlocoCargasPorCaracteristica,
  BlocoChegadasPorHora,
  BlocoMaioresEsperas,
  BlocoProdutividadePorTipo,
  BlocoUsoEquipamentos,
  formatarDuracaoOperada,
} from "@/components/relatorio/blocos-relatorio";
import { BotaoAcao } from "@/components/terminal/actions";
import { CampoTexto, Erro } from "@/components/terminal/campos";
import { ROTULO_TIPO_OCORRENCIA } from "@/lib/terminal";
import type { TipoOcorrencia } from "@/types/terminal";

const dia = (d: Date) => {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};

/** Início do dia local (`yyyy-mm-dd`) como instante ISO com fuso. */
const inicioDoDia = (iso: string) => new Date(`${iso}T00:00:00`).toISOString();

function Indicador({ rotulo, valor, nota }: { rotulo: string; valor: string; nota?: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-ds-lg border border-line bg-surface p-4">
      <span className="text-sm text-t2">{rotulo}</span>
      <span className="font-mono text-2xl font-semibold text-t1">{valor}</span>
      {nota && <span className="text-xs text-t3">{nota}</span>}
    </div>
  );
}

/** Relatório do período (`GET /reports/summary`): operações liberadas no intervalo `[de, ate)`. */
export function RelatorioView() {
  const hoje = new Date();
  const [de, setDe] = useState(dia(new Date(hoje.getTime() - 6 * 86_400_000)));
  const [ate, setAte] = useState(dia(hoje));
  const [dados, setDados] = useState<RelatorioResposta | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(true);

  const consultar = useCallback(async (inicio: string, fim: string) => {
    setErro(null);
    if (!inicio || !fim || fim < inicio) {
      setErro("Informe um período válido: a data final não pode ser anterior à inicial.");
      return;
    }
    setCarregando(true);
    try {
      // O fim é inclusivo para quem escolhe a data: o servidor usa [de, ate), então vai até o início do dia seguinte.
      const seguinte = new Date(inicioDoDia(fim));
      seguinte.setDate(seguinte.getDate() + 1);
      setDados(await gestaoApi.consultarRelatorio(inicioDoDia(inicio), seguinte.toISOString()));
    } catch (x) {
      setDados(null);
      setErro(mensagemDeErro(x, "Não foi possível carregar o relatório."));
    } finally {
      setCarregando(false);
    }
  }, []);

  useEffect(() => {
    // Primeira consulta ao abrir a tela; as seguintes são pedidas pelo botão.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void consultar(de, ate);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const minutos = (v: number | null) => (v === null ? "—" : formatarDuracaoOperada(v));
  const tipos = Object.entries(dados?.ocorrencias_por_tipo ?? {}).sort((a, b) => b[1] - a[1]);

  return (
    <main className="flex flex-col gap-6 p-6">
      <PageHeader titulo="Relatórios" descricao="Operações liberadas no período, com tempos médios e ocorrências." />

      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void consultar(de, ate);
        }}
        className="flex flex-wrap items-end gap-3"
      >
        <CampoTexto rotulo="De" type="date" value={de} max={ate} onChange={(e) => setDe(e.target.value)} />
        <CampoTexto rotulo="Até" type="date" value={ate} min={de} onChange={(e) => setAte(e.target.value)} />
        <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={carregando}>
          <RefreshCw className="size-4" aria-hidden="true" />
          {carregando ? "Consultando…" : "Consultar"}
        </BotaoAcao>
      </form>

      {erro && (
        <div role="alert">
          <Erro>{erro}</Erro>
        </div>
      )}

      {dados && (
        <>
          <section aria-label="Resumo do período" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <Indicador rotulo="Caminhões atendidos" valor={String(dados.caminhoes_atendidos)} nota="placas distintas" />
            <Indicador rotulo="Concluídas" valor={String(dados.concluidas)} />
            <Indicador rotulo="Canceladas" valor={String(dados.canceladas)} />
            <Indicador rotulo="Interrupções" valor={String(dados.interrupcoes)} />
            <Indicador
              rotulo="Espera até iniciar"
              valor={minutos(dados.espera_media_ate_inicio_minutos)}
              nota="média"
            />
            <Indicador rotulo="Tempo operado" valor={minutos(dados.tempo_medio_operado_minutos)} nota="média" />
          </section>

          <div className="grid items-start gap-6 lg:grid-cols-2">
            <div className="flex min-w-0 flex-col gap-6">
              <BlocoMaioresEsperas itens={dados.maiores_esperas} />
              <BlocoCaminhoesQueMaisEsperaram
                itens={dados.caminhoes_que_mais_esperaram}
                semMedida={dados.operacoes_sem_espera_medida}
                semPlaca={dados.operacoes_sem_placa_valida}
              />
            </div>
            <BlocoUsoEquipamentos itens={dados.uso_de_equipamentos} />
          </div>

          <BlocoProdutividadePorTipo itens={dados.produtividade_por_tipo} />

          <Cartao>
            <CabecalhoCartao titulo="Ocorrências por tipo" contagem={`${tipos.reduce((n, [, q]) => n + q, 0)} no período`} />
            {tipos.length === 0 ? (
              <p className="px-5 py-4 text-sm text-t2">Nenhuma ocorrência registrada neste período.</p>
            ) : (
              <ul className="divide-y divide-line">
                {tipos.map(([tipo, qtd]) => (
                  <li key={tipo} className="flex items-center justify-between px-5 py-3 text-sm">
                    <span className="text-t1">{ROTULO_TIPO_OCORRENCIA[tipo as TipoOcorrencia] ?? tipo}</span>
                    <span className="font-mono text-t2">{qtd}</span>
                  </li>
                ))}
              </ul>
            )}
          </Cartao>

          <BlocoCargasPorCaracteristica itens={dados.cargas_por_caracteristica} totalOperacoes={dados.finalizadas} />

          <BlocoChegadasPorHora
            itens={dados.chegadas_por_hora}
            horasDePico={dados.horas_de_pico}
            fusoHorario={dados.fuso_horario}
          />
        </>
      )}
    </main>
  );
}
