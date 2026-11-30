import type {
  CaminhaoQueMaisEsperouResposta,
  CargaPorCaracteristicaResposta,
  ChegadasPorHoraResposta,
  EsperaOperacaoResposta,
  ProdutividadePorTipoResposta,
  UsoEquipamentoResposta,
} from "@/api";
import { Cartao, CabecalhoCartao } from "@/components/layout/page-header";
import { ROTULO_TIPO_OPERACAO } from "@/lib/historico";
import { formatarDataHora, rotuloCaracteristica } from "@/lib/terminal";

/** Largura (0–100) da barra de `valor` em relação ao maior valor da lista; sem uso, sem barra. */
export function larguraRelativa(valor: number, maximo: number): number {
  if (maximo <= 0 || valor <= 0) return 0;
  return Math.min(100, (valor / maximo) * 100);
}

const doisDigitos = (n: number) => String(n).padStart(2, "0");

/** Faixa de uma hora do dia, ex.: `8` -> `08h–09h`; `23` -> `23h–00h`. */
export const faixaDaHora = (hora: number) => `${doisDigitos(hora)}h–${doisDigitos((hora + 1) % 24)}h`;

/** Lista de faixas em português: `08h–09h`, `08h–09h e 15h–16h`, `08h–09h, 12h–13h e 15h–16h`. */
export function listarFaixas(horas: number[]): string {
  const faixas = horas.map(faixaDaHora);
  if (faixas.length <= 1) return faixas.join("");
  return `${faixas.slice(0, -1).join(", ")} e ${faixas[faixas.length - 1]}`;
}

export const pluralChegadas = (n: number) => `${n} ${n === 1 ? "chegada" : "chegadas"}`;

export const pluralOperacoes = (n: number) => `${n} ${n === 1 ? "operação" : "operações"}`;

const formatadorTaxa = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });

/** Operações por hora operada, ex.: `2 op/h`, `8,57 op/h`; sem taxa calculável, `—` (nunca 0, ∞ ou NaN). */
export function formatarProdutividade(opPorHora: number | null): string {
  return opPorHora === null || !Number.isFinite(opPorHora) ? "—" : `${formatadorTaxa.format(opPorHora)} op/h`;
}

/**
 * Duração exibida nos blocos do relatório (`formatarDuracao`, compartilhada com outros módulos, não é usada aqui nem muda).
 * Abaixo de 1 min: segundos (`40 s`); depois, minutos inteiros (`5 min`); a partir de 1 h, `1 h 15 min`
 * (sem `0 min` quando não sobra minuto). O arredondamento é só de exibição e é feito UMA vez, na unidade
 * final, para que o limite seguinte seja normalizado: 59,6 s vira `1 min`; 59 min 30 s vira `1 h`.
 */
export function formatarDuracaoOperada(minutos: number): string {
  if (!Number.isFinite(minutos) || minutos < 0) return "—";
  const segundos = Math.round(minutos * 60);
  if (segundos < 60) return `${segundos} s`;
  const totalMin = Math.round(segundos / 60);
  if (totalMin < 60) return `${totalMin} min`;
  const horas = Math.floor(totalMin / 60);
  const resto = totalMin % 60;
  return resto === 0 ? `${horas} h` : `${horas} h ${resto} min`;
}

/** Tempo operado total de um tipo; sem operações elegíveis, `—`. */
export const formatarTempoOperadoTotal = (operacoes: number, minutos: number): string =>
  operacoes > 0 ? formatarDuracaoOperada(minutos) : "—";

/**
 * Ranking de operações pela espera entre a chegada e o PRIMEIRO início. A ordem e o limite vêm da API;
 * o tempo é exibido como recebido (nada é recalculado aqui).
 */
export function BlocoMaioresEsperas({ itens }: { itens: EsperaOperacaoResposta[] }) {
  const maximo = itens.reduce((m, e) => Math.max(m, e.espera_minutos), 0);
  return (
    <Cartao>
      <CabecalhoCartao titulo="Operações com maior espera até início" contagem={itens.length ? `${itens.length} no ranking` : undefined} />
      <p className="border-b border-line px-5 py-3 text-xs text-t3">
        Tempo entre a chegada ao terminal e o primeiro início da operação. Cada linha representa uma operação; a mesma
        placa pode aparecer mais de uma vez. Considera operações finalizadas e liberadas que chegaram a iniciar.
        Operações que ainda estão aguardando o início não entram neste ranking.
      </p>
      {itens.length === 0 ? (
        <p className="px-5 py-4 text-sm text-t2">Nenhuma operação com espera até o início neste período.</p>
      ) : (
        <ol className="divide-y divide-line">
          {itens.map((e, i) => (
            <li key={e.operacao_id} className="flex items-start gap-3 px-5 py-3 text-sm">
              <span
                className={`mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full font-mono text-xs ${
                  i < 3 ? "bg-selected font-semibold text-t1" : "text-t3"
                }`}
              >
                {i + 1}
              </span>
              <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="font-mono text-base font-semibold tracking-wide text-t1">{e.placa}</span>
                  <span className="shrink-0 font-mono text-base font-semibold text-t1">
                    {formatarDuracaoOperada(e.espera_minutos)}
                  </span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-line" aria-hidden="true">
                  <div
                    className={`h-full rounded-full ${i === 0 ? "bg-primary" : "bg-primary/55"}`}
                    style={{ width: `${larguraRelativa(e.espera_minutos, maximo)}%` }}
                  />
                </div>
                <span className="break-words text-xs text-t2">{e.transportadora}</span>
                <span className="text-xs text-t3">chegou {formatarDataHora(e.chegada_em)}</span>
              </div>
            </li>
          ))}
        </ol>
      )}
    </Cartao>
  );
}

/**
 * Ranking por CAMINHÃO (placa): soma da espera de todas as operações que chegaram no período. Ordem,
 * limite e totais vêm da API; nada é recalculado aqui. `semMedida` avisa quantas operações ficaram de
 * fora por não ser possível medir a espera.
 */
export function BlocoCaminhoesQueMaisEsperaram({
  itens,
  semMedida = 0,
  semPlaca = 0,
}: {
  itens: CaminhaoQueMaisEsperouResposta[];
  semMedida?: number;
  semPlaca?: number;
}) {
  return (
    <Cartao>
      <CabecalhoCartao titulo="Caminhões que mais esperaram" contagem={itens.length ? `${itens.length} no ranking` : undefined} />
      <p className="border-b border-line px-5 py-3 text-xs text-t3">
        Soma, por placa, a espera das operações que chegaram no período. Para operações ainda não iniciadas, o tempo é
        contado até agora; para canceladas antes do início, até o cancelamento. Cada placa aparece uma única vez.
      </p>
      {itens.length === 0 ? (
        <p className="px-5 py-4 text-sm text-t2">Nenhum caminhão com espera medida neste período.</p>
      ) : (
        <ol className="divide-y divide-line">
          {itens.map((c, i) => (
            <li key={c.placa} className="flex items-center gap-3 px-5 py-3 text-sm">
              <span className="w-5 shrink-0 text-right font-mono text-xs text-t3">{i + 1}</span>
              <div className="flex min-w-0 flex-1 flex-col">
                <span className="font-mono font-semibold tracking-wide text-t1">{c.placa}</span>
                <span className="truncate text-xs text-t2">
                  {pluralOperacoes(c.operacoes)} · maior espera {formatarDuracaoOperada(c.maior_espera_minutos)}
                </span>
              </div>
              <span className="shrink-0 rounded-ds-md bg-selected px-2 py-1 font-mono text-sm font-semibold text-t1">
                {formatarDuracaoOperada(c.espera_total_minutos)}
              </span>
            </li>
          ))}
        </ol>
      )}
      {(semMedida > 0 || semPlaca > 0) && (
        <div className="space-y-1 border-t border-line px-5 py-3 text-xs text-t3">
          {semMedida > 0 && (
            <p>
              {pluralOperacoes(semMedida)} não {semMedida === 1 ? "entrou" : "entraram"} no ranking por não ser possível
              medir a espera (ex.: cancelamento sem horário registrado).
            </p>
          )}
          {semPlaca > 0 && (
            <p>
              {pluralOperacoes(semPlaca)} não {semPlaca === 1 ? "entrou" : "entraram"} no ranking por placa ausente ou
              inválida.
            </p>
          )}
        </div>
      )}
    </Cartao>
  );
}

/** Tempo de uso por equipamento no período, com barras proporcionais ao maior valor retornado. */
export function BlocoUsoEquipamentos({ itens }: { itens: UsoEquipamentoResposta[] }) {
  const maximo = itens.reduce((m, u) => Math.max(m, u.tempo_de_uso_minutos), 0);
  return (
    <Cartao>
      <CabecalhoCartao titulo="Uso de equipamentos" contagem={itens.length ? `${itens.length} equipamentos` : undefined} />
      <p className="border-b border-line px-5 py-3 text-xs text-t3">
        Tempo em que cada equipamento esteve alocado dentro do período, mesmo que a operação tenha sido liberada depois.
      </p>
      {itens.length === 0 ? (
        <p className="px-5 py-4 text-sm text-t2">Nenhum equipamento cadastrado no terminal.</p>
      ) : (
        <ul className="divide-y divide-line">
          {itens.map((u) => {
            const semUso = u.tempo_de_uso_minutos <= 0;
            const lider = !semUso && u.tempo_de_uso_minutos === maximo;
            return (
              <li key={u.equipamento_id} className="flex flex-col gap-2 px-5 py-3 text-sm">
                <div className="flex items-baseline justify-between gap-3">
                  <span className={`min-w-0 break-words font-medium ${semUso ? "text-t2" : "text-t1"}`}>{u.nome}</span>
                  <span className={`shrink-0 font-mono text-base font-semibold ${semUso ? "text-t3" : "text-t1"}`}>
                    {formatarDuracaoOperada(u.tempo_de_uso_minutos)}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-line" aria-hidden="true">
                    <div
                      className={`h-full rounded-full ${lider ? "bg-primary" : "bg-primary/55"}`}
                      style={{ width: `${larguraRelativa(u.tempo_de_uso_minutos, maximo)}%` }}
                    />
                  </div>
                  <span className="w-24 shrink-0 text-right text-xs text-t2">{pluralOperacoes(u.operacoes_atendidas)}</span>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Cartao>
  );
}

/**
 * Operações liberadas no período por característica da carga. As características se combinam, então uma
 * operação pode contar em mais de uma linha e a soma das linhas pode passar do total; `totalOperacoes`
 * (o mesmo "Liberadas" do resumo) é exibido à parte e as barras são proporcionais a ele. A ordem vem da API.
 */
export function BlocoCargasPorCaracteristica({
  itens,
  totalOperacoes,
}: {
  itens: CargaPorCaracteristicaResposta[];
  totalOperacoes: number;
}) {
  return (
    <Cartao>
      <CabecalhoCartao
        titulo="Cargas por característica"
        contagem={totalOperacoes > 0 ? `${pluralOperacoes(totalOperacoes)} no período` : undefined}
      />
      <p className="border-b border-line px-5 py-3 text-xs text-t3">
        Operações liberadas no período, por característica da carga. Uma carga pode ter mais de uma característica e
        aparecer em mais de uma linha, então a soma das linhas pode ser maior que o total de operações.
      </p>
      {totalOperacoes === 0 || itens.length === 0 ? (
        <p className="px-5 py-4 text-sm text-t2">Nenhuma operação liberada neste período.</p>
      ) : (
        <ul className="divide-y divide-line">
          {itens.map((c) => (
            <li key={c.caracteristica} className="flex flex-col gap-2 px-5 py-3 text-sm">
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 truncate font-medium text-t1">{rotuloCaracteristica(c.caracteristica)}</span>
                <span className="shrink-0 font-mono font-semibold text-t1">{pluralOperacoes(c.operacoes)}</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-line" aria-hidden="true">
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: `${larguraRelativa(c.operacoes, totalOperacoes)}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </Cartao>
  );
}

/**
 * Demanda de chegada por hora do dia (`chegada_em`, no fuso do terminal), somada entre os dias do período.
 * As 24 horas, a ordem, os zeros e as horas de pico vêm da API; aqui só se desenha. O pico é indicado por cor,
 * pelo número acima da coluna, pelo rótulo em destaque e pelo texto-resumo (nunca só pela cor).
 */
export function BlocoChegadasPorHora({
  itens,
  horasDePico,
  fusoHorario,
}: {
  itens: ChegadasPorHoraResposta[];
  horasDePico: number[];
  fusoHorario: string;
}) {
  const total = itens.reduce((n, i) => n + i.chegadas, 0);
  const maximo = itens.reduce((m, i) => Math.max(m, i.chegadas), 0);
  const picos = new Set(horasDePico);
  return (
    <Cartao>
      <CabecalhoCartao titulo="Períodos de maior movimento" contagem={total > 0 ? `${pluralChegadas(total)} no período` : undefined} />
      <p className="border-b border-line px-5 py-3 text-xs text-t3">
        Chegadas ao terminal por hora do dia ({fusoHorario}), somadas em todos os dias do período. Mede a demanda de chegada,
        não o início das operações.
      </p>
      {total === 0 || itens.length === 0 ? (
        <p className="px-5 py-4 text-sm text-t2">Nenhuma chegada registrada neste período.</p>
      ) : (
        <div className="flex flex-col gap-4 px-5 py-4">
          {horasDePico.length > 0 && (
            <p className="text-sm text-t1">
              <span className="font-semibold">{horasDePico.length > 1 ? "Horários de pico: " : "Horário de pico: "}</span>
              {listarFaixas(horasDePico)}
              <span className="text-t2">
                {" "}
                · {pluralChegadas(maximo)}
                {horasDePico.length > 1 ? " em cada" : ""}
              </span>
            </p>
          )}
          <ol aria-label="Chegadas por hora do dia" className="flex h-44 items-stretch gap-0.5 sm:gap-1">
            {itens.map((i) => {
              const pico = picos.has(i.hora);
              const rotulo = `${faixaDaHora(i.hora)}: ${pluralChegadas(i.chegadas)}${pico ? " (pico)" : ""}`;
              return (
                <li key={i.hora} aria-label={rotulo} title={rotulo} className="flex min-w-0 flex-1 flex-col items-center justify-end gap-1">
                  <span className="h-2.5 font-mono text-[10px] leading-none font-bold text-t1" aria-hidden="true">
                    {pico ? i.chegadas : ""}
                  </span>
                  <div className="flex w-full flex-1 items-end" aria-hidden="true">
                    <div
                      className={`w-full rounded-t-sm ${pico ? "bg-primary" : "bg-primary/35"}`}
                      style={{ height: i.chegadas > 0 ? `${Math.max(larguraRelativa(i.chegadas, maximo), 4)}%` : "0%" }}
                    />
                  </div>
                  <span
                    className={`font-mono text-[10px] leading-none ${pico ? "font-bold text-t1" : "text-t3"} ${
                      pico || i.hora % 6 === 0 ? "" : "invisible sm:visible"
                    }`}
                    aria-hidden="true"
                  >
                    {doisDigitos(i.hora)}
                  </span>
                </li>
              );
            })}
          </ol>
          <p className="text-xs text-t3">Colunas em destaque: horário(s) de maior movimento. Horas sem chegada ficam sem coluna.</p>
        </div>
      )}
    </Cartao>
  );
}

/**
 * Produtividade de carga e descarga: operações por hora de tempo EFETIVAMENTE operado. Valores, ordem e a
 * população (a mesma para N e tempo) vêm da API; aqui só se formata. Sem operação elegível: `—`.
 */
export function BlocoProdutividadePorTipo({ itens }: { itens: ProdutividadePorTipoResposta[] }) {
  const semDados = itens.every((i) => i.operacoes === 0);
  return (
    <Cartao>
      <CabecalhoCartao titulo="Produtividade por tipo de operação" />
      <p className="border-b border-line px-5 py-3 text-xs text-t3">
        Operações por hora de tempo efetivamente operado (op/h), separadas por carga e descarga. O tempo operado não
        inclui as interrupções. Não é operações por hora de relógio nem a capacidade total do terminal. Considera
        operações iniciadas, não canceladas e com tempo operado maior que zero. O tempo operado médio inclui também
        operações canceladas após o início e tempos iguais a zero; por isso os valores podem diferir.
      </p>
      {semDados ? (
        <p className="px-5 py-4 text-sm text-t2">Nenhuma operação concluída com tempo operado neste período.</p>
      ) : (
        <ul className="grid divide-y divide-line sm:grid-cols-2 sm:divide-x sm:divide-y-0">
          {itens.map((i) => (
            <li key={i.tipo} className="flex min-w-0 flex-col gap-3 px-5 py-4" aria-label={ROTULO_TIPO_OPERACAO[i.tipo]}>
              <span className="text-sm font-medium text-t1">{ROTULO_TIPO_OPERACAO[i.tipo]}</span>
              <span className="break-words font-mono text-2xl font-semibold text-t1">
                {formatarProdutividade(i.operacoes_por_hora)}
              </span>
              <dl className="grid grid-cols-2 gap-3 text-xs">
                <div className="min-w-0">
                  <dt className="text-t3">Operações</dt>
                  <dd className="font-mono text-sm font-semibold text-t1">{i.operacoes}</dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-t3">Tempo operado</dt>
                  <dd className="font-mono text-sm font-semibold text-t1">
                    {formatarTempoOperadoTotal(i.operacoes, i.tempo_operado_minutos)}
                  </dd>
                </div>
              </dl>
            </li>
          ))}
        </ul>
      )}
    </Cartao>
  );
}

export interface OcorrenciaDoPeriodo {
  tipo: string;
  rotulo: string;
  quantidade: number;
}

/**
 * Ocorrências do período por tipo. A ordem (maior quantidade primeiro) e os rótulos vêm de quem monta a
 * lista; aqui só se desenha. As barras são proporcionais à maior quantidade, como nos demais blocos.
 */
export function BlocoOcorrenciasPorTipo({ itens }: { itens: OcorrenciaDoPeriodo[] }) {
  const total = itens.reduce((n, i) => n + i.quantidade, 0);
  const maximo = itens.reduce((m, i) => Math.max(m, i.quantidade), 0);
  return (
    <Cartao>
      <CabecalhoCartao titulo="Ocorrências por tipo" contagem={`${total} no período`} />
      {itens.length === 0 ? (
        <p className="px-5 py-4 text-sm text-t2">Nenhuma ocorrência registrada neste período.</p>
      ) : (
        <ul className="divide-y divide-line">
          {itens.map((i) => (
            <li key={i.tipo} className="flex flex-col gap-2 px-5 py-3 text-sm">
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 break-words text-t1">{i.rotulo}</span>
                <span className="shrink-0 font-mono font-semibold text-t2">{i.quantidade}</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-line" aria-hidden="true">
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: `${larguraRelativa(i.quantidade, maximo)}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </Cartao>
  );
}
