import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { CaminhaoQueMaisEsperouResposta, CargaPorCaracteristicaResposta, ChegadasPorHoraResposta, EsperaOperacaoResposta, ProdutividadePorTipoResposta, UsoEquipamentoResposta } from "@/api";
import { relatorio } from "@/testes/fabrica";
import {
  BlocoCaminhoesQueMaisEsperaram,
  BlocoCargasPorCaracteristica,
  BlocoChegadasPorHora,
  BlocoMaioresEsperas,
  BlocoOcorrenciasPorTipo,
  BlocoProdutividadePorTipo,
  BlocoUsoEquipamentos,
  faixaDaHora,
  formatarDuracaoOperada,
  formatarProdutividade,
  formatarTempoOperadoTotal,
  larguraRelativa,
  listarFaixas,
  pluralChegadas,
  pluralOperacoes,
} from "./blocos-relatorio";

const espera = (extra: Partial<EsperaOperacaoResposta> = {}): EsperaOperacaoResposta => ({
  operacao_id: "op-1",
  placa: "ABC1D23",
  transportadora: "Rota Sul",
  chegada_em: "2026-11-25T13:30:00Z", // 10:30 em São Paulo
  espera_minutos: 95,
  ...extra,
});
const uso = (extra: Partial<UsoEquipamentoResposta> = {}): UsoEquipamentoResposta => ({
  equipamento_id: "eq-1",
  nome: "Empilhadeira 1",
  tempo_de_uso_minutos: 90,
  operacoes_atendidas: 3,
  ...extra,
});
const carga = (extra: Partial<CargaPorCaracteristicaResposta> = {}): CargaPorCaracteristicaResposta => ({
  caracteristica: "frágil",
  operacoes: 2,
  ...extra,
});
const caminhao = (extra: Partial<CaminhaoQueMaisEsperouResposta> = {}): CaminhaoQueMaisEsperouResposta => ({
  placa: "ABC1D23",
  espera_total_minutos: 95,
  operacoes: 2,
  maior_espera_minutos: 60,
  ...extra,
});
const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);
const posicao = (texto: string, trecho: string) => texto.indexOf(trecho);

describe("BlocoCaminhoesQueMaisEsperaram", () => {
  it("mostra título, placa, total, operações e maior espera", () => {
    const out = html(createElement(BlocoCaminhoesQueMaisEsperaram, { itens: [caminhao()] }));
    assert.match(out, /Caminhões que mais esperaram/);
    assert.match(out, /Soma, por placa, a espera das operações que chegaram no período/);
    assert.match(out, /Para operações ainda não iniciadas, o tempo é\s+contado até agora/);
    assert.match(out, /para canceladas antes do início, até o cancelamento/);
    assert.match(out, /Cada placa aparece uma única vez/);
    // não herda a descrição do ranking por operação
    assert.doesNotMatch(out, /Considera operações finalizadas e liberadas/);
    assert.doesNotMatch(out, /não entram neste ranking/);
    assert.match(out, /ABC1D23/);
    assert.match(out, />1 h 35 min</); // total: 95 min
    assert.match(out, /2 operações · maior espera 1 h</);
    assert.doesNotMatch(out, /não\s+entr/);
  });

  it("preserva a ordem da API, numera e usa o singular", () => {
    const itens = [
      caminhao({ placa: "AAA1A11", espera_total_minutos: 50, operacoes: 1, maior_espera_minutos: 50 }),
      caminhao({ placa: "BBB2B22", espera_total_minutos: 30 }),
    ];
    const out = html(createElement(BlocoCaminhoesQueMaisEsperaram, { itens }));
    assert.ok(posicao(out, "AAA1A11") < posicao(out, "BBB2B22"));
    assert.match(out, /1 operação · /);
    assert.match(out, /2 no ranking/);
  });

  it("estado vazio quando não há caminhões", () => {
    const out = html(createElement(BlocoCaminhoesQueMaisEsperaram, { itens: [] }));
    assert.match(out, /Nenhum caminhão com espera medida neste período/);
    assert.doesNotMatch(out, /<ol/);
  });

  it("avisa as operações que ficaram de fora por falta de medida", () => {
    const um = html(createElement(BlocoCaminhoesQueMaisEsperaram, { itens: [caminhao()], semMedida: 1 }));
    assert.match(um, /1 operação não\s+entrou no ranking/);
    const dois = html(createElement(BlocoCaminhoesQueMaisEsperaram, { itens: [], semMedida: 2 }));
    assert.match(dois, /2 operações não\s+entraram no ranking por não ser possível\s+medir a espera/);
    assert.doesNotMatch(dois, /placa ausente/);
  });

  it("avisa separadamente as operações sem placa válida, sem chamá-las de espera não medida", () => {
    const out = html(createElement(BlocoCaminhoesQueMaisEsperaram, { itens: [caminhao()], semPlaca: 1 }));
    assert.match(out, /1 operação não\s+entrou no ranking por placa ausente ou\s+inválida/);
    assert.doesNotMatch(out, /medir a espera/);
    const ambos = html(
      createElement(BlocoCaminhoesQueMaisEsperaram, { itens: [], semMedida: 2, semPlaca: 3 }),
    );
    assert.match(ambos, /2 operações não\s+entraram[^<]*medir a espera/);
    assert.match(ambos, /3 operações não\s+entraram[^<]*placa ausente/);
  });
});

describe("BlocoMaioresEsperas", () => {
  it("mostra título, descrição, placa, transportadora, chegada formatada e duração", () => {
    const out = html(createElement(BlocoMaioresEsperas, { itens: [espera()] }));
    assert.match(out, /Operações com maior espera até início/);
    assert.match(out, /a mesma\s+placa pode aparecer mais de uma vez/);
    assert.match(out, /Considera operações finalizadas e liberadas que chegaram a iniciar/);
    assert.match(out, /Operações que ainda estão aguardando o início não entram neste ranking/);
    // não herda a descrição do ranking por caminhão
    assert.doesNotMatch(out, /contado até agora/);
    assert.doesNotMatch(out, /até o cancelamento/);
    assert.doesNotMatch(out, /Cada placa aparece uma única vez/);
    assert.match(out, /ABC1D23/);
    assert.match(out, /Rota Sul/);
    assert.match(out, /25\/11,? 10:30/);
    assert.match(out, />1 h 35 min</); // 95 min
  });

  it("não recalcula: exibe o tempo recebido, ainda que incoerente com a chegada", () => {
    const out = html(createElement(BlocoMaioresEsperas, { itens: [espera({ espera_minutos: 7 })] }));
    assert.match(out, />7 min</);
  });

  it("preserva a ordem da API e aceita a mesma placa em operações distintas", () => {
    const itens = [
      espera({ operacao_id: "a", placa: "AAA1A11", espera_minutos: 10 }),
      espera({ operacao_id: "b", placa: "ZZZ9Z99", espera_minutos: 50 }),
      espera({ operacao_id: "c", placa: "AAA1A11", espera_minutos: 30 }),
    ];
    const out = html(createElement(BlocoMaioresEsperas, { itens }));
    assert.equal(out.match(/AAA1A11/g)?.length, 2);
    assert.ok(posicao(out, "AAA1A11") < posicao(out, "ZZZ9Z99")); // a API manda, a UI não reordena
    assert.match(out, /3 no ranking/);
  });

  it("renderiza os 10 registros recebidos", () => {
    const itens = Array.from({ length: 10 }, (_, i) => espera({ operacao_id: `o${i}`, placa: `PL${i}` }));
    assert.equal(html(createElement(BlocoMaioresEsperas, { itens })).match(/<li/g)?.length, 10);
  });

  it("barra proporcional à maior espera, com destaque só na primeira posição", () => {
    const itens = [
      espera({ operacao_id: "a", espera_minutos: 120 }),
      espera({ operacao_id: "b", espera_minutos: 30 }),
    ];
    const out = html(createElement(BlocoMaioresEsperas, { itens }));
    assert.match(out, /width:100%/);
    assert.match(out, /width:25%/);
    assert.equal(out.match(/bg-primary"/g)?.length, 1); // só a líder usa a cor cheia
    assert.equal(out.match(/bg-primary\/55/g)?.length, 1);
  });

  it("diferencia só as três primeiras posições e não corta transportadora nem chegada", () => {
    const itens = Array.from({ length: 5 }, (_, i) => espera({ operacao_id: `o${i}`, placa: `PL${i}` }));
    const out = html(createElement(BlocoMaioresEsperas, { itens }));
    assert.equal(out.match(/bg-selected font-semibold/g)?.length, 3);
    assert.doesNotMatch(out, /truncate/);
    assert.match(out, /chegou 25\/11,? 10:30/);
  });

  it("espera igual a zero não gera barra", () => {
    const out = html(createElement(BlocoMaioresEsperas, { itens: [espera({ espera_minutos: 0 })] }));
    assert.match(out, /width:0%/);
    assert.match(out, />0 s</);
  });

  it("estado vazio contextual", () => {
    const out = html(createElement(BlocoMaioresEsperas, { itens: [] }));
    assert.match(out, /Nenhuma operação com espera até o início neste período/);
    assert.doesNotMatch(out, /<li/);
  });
});

describe("BlocoUsoEquipamentos", () => {
  it("mostra nome, tempo formatado e operações atendidas", () => {
    const out = html(createElement(BlocoUsoEquipamentos, { itens: [uso()] }));
    assert.match(out, /Uso de equipamentos/);
    assert.match(out, /Empilhadeira 1/);
    assert.match(out, />1 h 30 min</);
    assert.match(out, /3 operações/);
  });

  it("exibe equipamento sem uso com 0 s e 0 operações, sem ocultá-lo", () => {
    const itens = [uso(), uso({ equipamento_id: "eq-2", nome: "Empilhadeira 2", tempo_de_uso_minutos: 0, operacoes_atendidas: 0 })];
    const out = html(createElement(BlocoUsoEquipamentos, { itens }));
    assert.match(out, /Empilhadeira 2/);
    assert.match(out, />0 s</);
    assert.match(out, /0 operações/);
    assert.match(out, /width:0%/);
  });

  it("singular para uma operação e barras proporcionais ao maior valor", () => {
    const itens = [uso({ tempo_de_uso_minutos: 120, operacoes_atendidas: 1 }), uso({ equipamento_id: "eq-2", nome: "E2", tempo_de_uso_minutos: 30 })];
    const out = html(createElement(BlocoUsoEquipamentos, { itens }));
    assert.match(out, /1 operação</);
    assert.match(out, /width:100%/);
    assert.match(out, /width:25%/);
  });

  it("destaca o equipamento mais usado (e empatados) e atenua os demais", () => {
    const itens = [
      uso({ equipamento_id: "a", nome: "A", tempo_de_uso_minutos: 100 }),
      uso({ equipamento_id: "b", nome: "B", tempo_de_uso_minutos: 100 }),
      uso({ equipamento_id: "c", nome: "C", tempo_de_uso_minutos: 40 }),
      uso({ equipamento_id: "d", nome: "D", tempo_de_uso_minutos: 0, operacoes_atendidas: 0 }),
    ];
    const out = html(createElement(BlocoUsoEquipamentos, { itens }));
    assert.equal(out.match(/bg-primary"/g)?.length, 2);
    assert.equal(out.match(/bg-primary\/55/g)?.length, 2);
    assert.match(out, /text-t3">0 s</); // sem uso: presente, porém discreto
  });

  it("todos zerados: nenhum destaque, todos listados", () => {
    const itens = [uso({ tempo_de_uso_minutos: 0, operacoes_atendidas: 0 }), uso({ equipamento_id: "e2", tempo_de_uso_minutos: 0, operacoes_atendidas: 0 })];
    const out = html(createElement(BlocoUsoEquipamentos, { itens }));
    assert.equal(out.match(/<li/g)?.length, 2);
    assert.doesNotMatch(out, /bg-primary"/);
  });

  it("nome longo quebra linha em vez de ser cortado", () => {
    const out = html(createElement(BlocoUsoEquipamentos, { itens: [uso({ nome: "Empilhadeira Retrátil Elétrica de Alta Capacidade 7 toneladas" })] }));
    assert.doesNotMatch(out, /truncate/);
    assert.match(out, /break-words/);
  });

  it("preserva a ordem da API", () => {
    const itens = [uso({ equipamento_id: "x", nome: "Zeta" }), uso({ equipamento_id: "y", nome: "Alfa" })];
    const out = html(createElement(BlocoUsoEquipamentos, { itens }));
    assert.ok(posicao(out, "Zeta") < posicao(out, "Alfa"));
  });

  it("estado vazio não se confunde com equipamentos zerados", () => {
    const out = html(createElement(BlocoUsoEquipamentos, { itens: [] }));
    assert.match(out, /Nenhum equipamento cadastrado/);
    assert.doesNotMatch(out, />0 s</);
  });

  it("formata durações: minutos, horas e arredondamento", () => {
    const out = html(createElement(BlocoUsoEquipamentos, { itens: [uso({ tempo_de_uso_minutos: 59.6 }), uso({ equipamento_id: "e2", tempo_de_uso_minutos: 125.4 })] }));
    assert.match(out, />1 h</);
    assert.match(out, />2 h 5 min</);
  });
});

describe("BlocoCargasPorCaracteristica", () => {
  const itens = [
    carga({ caracteristica: "prioritária", operacoes: 3 }),
    carga({ caracteristica: "frágil", operacoes: 2 }),
    carga({ caracteristica: "comum", operacoes: 0 }),
  ];

  it("mostra título, rótulos capitalizados, contagens e o total de operações à parte", () => {
    const out = html(createElement(BlocoCargasPorCaracteristica, { itens, totalOperacoes: 4 }));
    assert.match(out, /Cargas por característica/);
    assert.match(out, /Prioritária/);
    assert.match(out, /3 operações/);
    assert.match(out, /2 operações/);
    assert.match(out, /4 operações no período/);
    assert.match(out, /pode ser maior que o total de operações/);
  });

  it("não soma as categorias: o total exibido é o recebido, mesmo menor que a soma das linhas", () => {
    const out = html(createElement(BlocoCargasPorCaracteristica, { itens, totalOperacoes: 4 }));
    assert.doesNotMatch(out, /5 operações no período/); // 3 + 2 + 0
  });

  it("preserva a ordem da API e mantém a característica zerada visível", () => {
    const out = html(createElement(BlocoCargasPorCaracteristica, { itens, totalOperacoes: 4 }));
    assert.ok(posicao(out, "Prioritária") < posicao(out, "Frágil"));
    assert.ok(posicao(out, "Frágil") < posicao(out, "Comum"));
    assert.match(out, /0 operações/);
  });

  it("barras proporcionais ao total de operações, nunca acima de 100%", () => {
    const out = html(createElement(BlocoCargasPorCaracteristica, { itens, totalOperacoes: 4 }));
    assert.match(out, /width:75%/); // 3 de 4
    assert.match(out, /width:50%/); // 2 de 4
    assert.match(out, /width:0%/);
  });

  it("período sem operações mostra estado vazio em vez de linhas zeradas", () => {
    const out = html(createElement(BlocoCargasPorCaracteristica, { itens: [carga({ operacoes: 0 })], totalOperacoes: 0 }));
    assert.match(out, /Nenhuma operação liberada neste período/);
    assert.doesNotMatch(out, /Frágil/);
  });
});

describe("helpers", () => {
  it("larguraRelativa", () => {
    assert.equal(larguraRelativa(50, 200), 25);
    assert.equal(larguraRelativa(0, 200), 0);
    assert.equal(larguraRelativa(10, 0), 0);
    assert.equal(larguraRelativa(300, 200), 100);
  });
  it("pluralOperacoes", () => {
    assert.equal(pluralOperacoes(0), "0 operações");
    assert.equal(pluralOperacoes(1), "1 operação");
  });
});

describe("compatibilidade com a resposta da API", () => {
  it("a fábrica de relatório traz os campos novos e os indicadores antigos intactos", () => {
    const r = relatorio();
    assert.deepEqual(r.maiores_esperas, []);
    assert.deepEqual(r.uso_de_equipamentos, []);
    assert.deepEqual(r.cargas_por_caracteristica, []);
    assert.equal(r.finalizadas, 4);
    assert.equal(r.caminhoes_atendidos, 2); // placas distintas, não o total de operações
    assert.equal(r.espera_media_ate_inicio_minutos, 25.5);
  });
});

const horas = (valores: Record<number, number> = {}): ChegadasPorHoraResposta[] =>
  Array.from({ length: 24 }, (_, hora) => ({ hora, chegadas: valores[hora] ?? 0 }));
const bloco = (valores: Record<number, number>, pico: number[], fuso = "America/Sao_Paulo") =>
  html(createElement(BlocoChegadasPorHora, { itens: horas(valores), horasDePico: pico, fusoHorario: fuso }));

describe("BlocoChegadasPorHora", () => {
  it("desenha as 24 horas em ordem cronológica, inclusive as sem chegada", () => {
    const out = bloco({ 8: 3, 15: 1 }, [8]);
    assert.equal((out.match(/<li /g) ?? []).length, 24);
    const rotulos = [...out.matchAll(/aria-label="(\d{2})h–\d{2}h: /g)].map((m) => Number(m[1]));
    assert.deepEqual(rotulos, Array.from({ length: 24 }, (_, h) => h));
    assert.match(out, /aria-label="00h–01h: 0 chegadas"/);
    assert.match(out, /aria-label="23h–00h: 0 chegadas"/);
  });

  it("destaca o pico por texto e rótulo, não só por cor", () => {
    const out = bloco({ 8: 3, 15: 1 }, [8]);
    assert.match(out, /Horário de pico: <\/span>08h–09h/);
    assert.match(out, /3 chegadas/);
    assert.match(out, /aria-label="08h–09h: 3 chegadas \(pico\)"/);
    assert.doesNotMatch(out, /aria-label="15h–16h: 1 chegada \(pico\)"/);
    assert.match(out, /aria-label="15h–16h: 1 chegada"/);
  });

  it("empate: destaca todas as horas empatadas", () => {
    const out = bloco({ 9: 2, 15: 2, 11: 1 }, [9, 15]);
    assert.match(out, /Horários de pico: <\/span>09h–10h e 15h–16h/);
    assert.match(out, /2 chegadas em cada/);
    assert.match(out, /aria-label="09h–10h: 2 chegadas \(pico\)"/);
    assert.match(out, /aria-label="15h–16h: 2 chegadas \(pico\)"/);
    assert.doesNotMatch(out, /aria-label="11h–12h: 1 chegada \(pico\)"/);
  });

  it("altura da coluna é proporcional ao maior valor; hora sem chegada não tem coluna", () => {
    const out = bloco({ 8: 4, 9: 2 }, [8]);
    assert.match(out, /height:100%/);
    assert.match(out, /height:50%/);
    assert.match(out, /height:0%/);
  });

  it("mostra o fuso e o total no cabeçalho", () => {
    const out = bloco({ 8: 3, 15: 1 }, [8], "America/Sao_Paulo");
    assert.match(out, /Períodos de maior movimento/);
    assert.match(out, /4 chegadas no período/);
    assert.match(out, /America\/Sao_Paulo/);
  });

  it("período sem chegadas mostra estado vazio em vez de 24 colunas zeradas", () => {
    const out = bloco({}, []);
    assert.match(out, /Nenhuma chegada registrada neste período/);
    assert.doesNotMatch(out, /<li /);
    assert.doesNotMatch(out, /no período<\/span>/);
  });
});

describe("helpers de horário", () => {
  it("faixaDaHora vira a faixa de uma hora, com virada da meia-noite", () => {
    assert.equal(faixaDaHora(0), "00h–01h");
    assert.equal(faixaDaHora(8), "08h–09h");
    assert.equal(faixaDaHora(23), "23h–00h");
  });
  it("listarFaixas", () => {
    assert.equal(listarFaixas([]), "");
    assert.equal(listarFaixas([8]), "08h–09h");
    assert.equal(listarFaixas([8, 15]), "08h–09h e 15h–16h");
    assert.equal(listarFaixas([8, 12, 15]), "08h–09h, 12h–13h e 15h–16h");
  });
  it("pluralChegadas", () => {
    assert.equal(pluralChegadas(1), "1 chegada");
    assert.equal(pluralChegadas(0), "0 chegadas");
  });
  it("a fábrica de relatório traz as 24 horas, sem pico e com o fuso", () => {
    const r = relatorio();
    assert.equal(r.chegadas_por_hora.length, 24);
    assert.deepEqual(r.horas_de_pico, []);
    assert.equal(r.fuso_horario, "America/Sao_Paulo");
  });
});

const prod = (extra: Partial<ProdutividadePorTipoResposta> = {}): ProdutividadePorTipoResposta => ({
  tipo: "carga",
  operacoes: 4,
  tempo_operado_minutos: 120,
  operacoes_por_hora: 2,
  ...extra,
});
const semDados = (tipo: "carga" | "descarga") =>
  prod({ tipo, operacoes: 0, tempo_operado_minutos: 0, operacoes_por_hora: null });
const htmlProd = (itens: ProdutividadePorTipoResposta[]) =>
  renderToStaticMarkup(createElement(BlocoProdutividadePorTipo, { itens }));

describe("BlocoProdutividadePorTipo", () => {
  it("mostra carga e descarga com N, tempo operado total e op/h", () => {
    const out = htmlProd([prod(), prod({ tipo: "descarga", operacoes: 3, tempo_operado_minutos: 21, operacoes_por_hora: 60 / 7 })]);
    assert.match(out, /Produtividade por tipo de operação/);
    assert.match(out, /aria-label="Carga"/);
    assert.match(out, /aria-label="Descarga"/);
    assert.match(out, /2 op\/h/); // 4 operações em 120 min
    assert.match(out, /8,57 op\/h/); // 60/7, duas casas
    assert.match(out, />2 h</); // tempo operado total da carga (120 min), sem "0 min"
    assert.match(out, /21 min/);
    assert.match(out, /<dt[^>]*>Operações<\/dt><dd[^>]*>4<\/dd>/);
    assert.match(out, /<dt[^>]*>Tempo operado<\/dt>/);
  });

  it("explica a métrica: op por hora operada, sem interrupções, sem hora de relógio nem capacidade", () => {
    const out = htmlProd([prod(), semDados("descarga")]);
    assert.match(out, /hora de tempo efetivamente operado/);
    assert.match(out, /não inclui as interrupções/);
    assert.match(out, /Não é operações por hora de relógio nem a capacidade total do terminal/);
  });

  it("esclarece a população: iniciadas, não canceladas e com tempo maior que zero; o tempo operado médio inclui outras", () => {
    const out = htmlProd([prod(), semDados("descarga")]);
    assert.match(
      out,
      /Considera operações iniciadas, não canceladas e com tempo operado maior que zero\. O tempo operado médio inclui também operações canceladas após o início e tempos iguais a zero; por isso os valores podem diferir\./,
    );
    // o texto preexistente continua junto, no mesmo parágrafo
    assert.match(out, /capacidade total do terminal\. Considera operações iniciadas/);
  });

  it("a explicação da população aparece também sem dados, junto da descrição do bloco", () => {
    const out = htmlProd([semDados("carga"), semDados("descarga")]);
    assert.match(out, /por isso os valores podem diferir/);
    assert.match(out, /Nenhuma operação concluída com tempo operado neste período/);
  });

  it("só carga com dados: descarga mostra — sem taxa inventada", () => {
    const out = htmlProd([prod(), semDados("descarga")]);
    const descarga = out.slice(out.indexOf('aria-label="Descarga"'));
    assert.match(descarga, /—/);
    assert.doesNotMatch(descarga, /op\/h/);
    assert.doesNotMatch(out, /Nenhuma operação concluída/);
  });

  it("só descarga com dados: carga mostra —", () => {
    const out = htmlProd([semDados("carga"), prod({ tipo: "descarga", operacoes_por_hora: 4, operacoes: 2, tempo_operado_minutos: 30 })]);
    const carga = out.slice(out.indexOf('aria-label="Carga"'), out.indexOf('aria-label="Descarga"'));
    assert.match(carga, /—/);
    assert.doesNotMatch(carga, /op\/h/);
    assert.match(out, /4 op\/h/);
  });

  it("ambos sem dados: estado vazio, sem colunas", () => {
    const out = htmlProd([semDados("carga"), semDados("descarga")]);
    assert.match(out, /Nenhuma operação concluída com tempo operado neste período\./);
    assert.doesNotMatch(out, /aria-label="Carga"|aria-label="Descarga"/);
  });

  it("estrutura responsiva: uma coluna no mobile, duas a partir de sm, sem largura fixa", () => {
    const out = htmlProd([prod(), prod({ tipo: "descarga" })]);
    assert.match(out, /sm:grid-cols-2/);
    assert.match(out, /break-words/);
    assert.match(out, /min-w-0/);
    assert.doesNotMatch(out, /overflow-x|w-\[\d+px\]/);
  });

  it("não deixa a taxa nula ser exibida como 0, NaN ou infinito", () => {
    const out = htmlProd([prod({ operacoes: 2, tempo_operado_minutos: 30, operacoes_por_hora: null }), semDados("descarga")]);
    assert.doesNotMatch(out, /NaN|Infinity|∞|0 op\/h/);
  });
});

describe("formatarProdutividade / formatarTempoOperadoTotal", () => {
  it("formata op/h em pt-BR com até duas casas", () => {
    assert.equal(formatarProdutividade(2), "2 op/h");
    assert.equal(formatarProdutividade(2.5), "2,5 op/h");
    assert.equal(formatarProdutividade(60 / 7), "8,57 op/h");
    assert.equal(formatarProdutividade(1234.5), "1.234,5 op/h");
  });
  it("sem taxa calculável, —", () => {
    assert.equal(formatarProdutividade(null), "—");
    assert.equal(formatarProdutividade(Number.NaN), "—");
    assert.equal(formatarProdutividade(Number.POSITIVE_INFINITY), "—");
  });
  it("tempo total: — sem operações; duração formatada com operações", () => {
    assert.equal(formatarTempoOperadoTotal(0, 0), "—");
    assert.equal(formatarTempoOperadoTotal(3, 125), "2 h 5 min");
    assert.equal(formatarTempoOperadoTotal(1, 45), "45 min");
  });
});

describe("compatibilidade: produtividade na resposta do relatório", () => {
  it("a fábrica traz os dois tipos sem dados, e os indicadores antigos continuam iguais", () => {
    const r = relatorio();
    assert.deepEqual(r.produtividade_por_tipo.map((i) => i.tipo), ["carga", "descarga"]);
    assert.ok(r.produtividade_por_tipo.every((i) => i.operacoes_por_hora === null));
    assert.equal(r.concluidas, 3);
    assert.equal(r.tempo_medio_operado_minutos, null);
  });
});

describe("formatarDuracaoOperada (tempo operado total do bloco)", () => {
  const seg = (s: number) => s / 60; // a API entrega minutos

  it("menos de 1 minuto: segundos, arredondados ao mais próximo, nunca `1 min`", () => {
    assert.equal(formatarDuracaoOperada(seg(5)), "5 s");
    assert.equal(formatarDuracaoOperada(seg(19.3)), "19 s");
    assert.equal(formatarDuracaoOperada(0.6595664666666666), "40 s"); // 39,6 s: o caso real da validação
    assert.equal(formatarDuracaoOperada(seg(59)), "59 s");
    assert.equal(formatarDuracaoOperada(seg(59.2)), "59 s");
    assert.equal(formatarDuracaoOperada(0), "0 s");
  });

  it("1 minuto ou mais e menos de 1 hora: minutos", () => {
    assert.equal(formatarDuracaoOperada(1), "1 min");
    assert.equal(formatarDuracaoOperada(5.4), "5 min");
    assert.equal(formatarDuracaoOperada(32), "32 min");
    assert.equal(formatarDuracaoOperada(59), "59 min");
  });

  it("1 hora ou mais: horas e minutos; sem minuto residual, só horas", () => {
    assert.equal(formatarDuracaoOperada(60), "1 h");
    assert.equal(formatarDuracaoOperada(75), "1 h 15 min");
    assert.equal(formatarDuracaoOperada(150), "2 h 30 min");
    assert.equal(formatarDuracaoOperada(480), "8 h");
    assert.equal(formatarDuracaoOperada(24 * 60 + 10), "24 h 10 min");
    assert.equal(formatarDuracaoOperada(1246 * 60 + 7), "1246 h 7 min");
  });

  it("normaliza o arredondamento no limite da unidade seguinte", () => {
    assert.equal(formatarDuracaoOperada(seg(59.6)), "1 min"); // não `60 s`
    assert.equal(formatarDuracaoOperada(seg(59.5)), "1 min");
    assert.equal(formatarDuracaoOperada(seg(59.49)), "59 s");
    assert.equal(formatarDuracaoOperada(59.5), "1 h"); // 59 min 30 s: não `60 min`
    assert.equal(formatarDuracaoOperada(59.49), "59 min");
    assert.equal(formatarDuracaoOperada(119.5), "2 h");
    assert.equal(formatarDuracaoOperada(seg(89)), "1 min");
    assert.equal(formatarDuracaoOperada(seg(90)), "2 min");
  });

  it("valor inválido vira — (nunca NaN, Infinity ou negativo)", () => {
    assert.equal(formatarDuracaoOperada(Number.NaN), "—");
    assert.equal(formatarDuracaoOperada(Number.POSITIVE_INFINITY), "—");
    assert.equal(formatarDuracaoOperada(-5), "—");
  });

  it("não vaza para o formatter compartilhado: formatarDuracao segue igual", async () => {
    const { formatarDuracao } = await import("@/lib/terminal");
    assert.equal(formatarDuracao(0.66), "1 min");
    assert.equal(formatarDuracao(125), "2h05");
  });
});

describe("bloco de produtividade com o novo formato de tempo", () => {
  it("39,6 s aparece como 40 s; a taxa e o N não mudam", () => {
    const out = htmlProd([
      semDados("carga"),
      prod({ tipo: "descarga", operacoes: 3, tempo_operado_minutos: 0.6595664666666666, operacoes_por_hora: 272.90653648553183 }),
    ]);
    assert.match(out, />40 s</);
    assert.doesNotMatch(out, />1 min</);
    assert.match(out, /272,91 op\/h/);
    assert.match(out, /<dt[^>]*>Operações<\/dt><dd[^>]*>3<\/dd>/);
  });
  it("mistura de unidades por tipo; sem dados continua —; estado vazio intacto", () => {
    const out = htmlProd([prod({ tipo: "carga", operacoes: 2, tempo_operado_minutos: 75, operacoes_por_hora: 1.6 }), semDados("descarga")]);
    assert.match(out, />1 h 15 min</);
    const descarga = out.slice(out.indexOf('aria-label="Descarga"'));
    assert.match(descarga, /—/);
    assert.match(htmlProd([semDados("carga"), semDados("descarga")]), /Nenhuma operação concluída com tempo operado neste período\./);
  });
});

describe("durações do relatório: mesmo formatador nos blocos (sem falso zero)", () => {
  // Saída esperada de `formatarDuracaoOperada` (a mesma regra da Produtividade), não uma segunda regra.
  const casos: [number, string][] = [
    [0, "0 s"],
    [0.1, "6 s"],
    [0.2, "12 s"],
    [0.3, "18 s"],
    [0.7, "42 s"],
    [1.4, "1 min"],
    [5.4, "5 min"],
    [59.6, "1 h"],
    [75, "1 h 15 min"],
    [1500, "25 h"],
    [1530, "25 h 30 min"],
  ];

  for (const [minutos, esperado] of casos) {
    it(`${minutos} min: ${esperado} em Maiores esperas, Caminhões que mais esperaram e Equipamentos`, () => {
      const maiores = html(createElement(BlocoMaioresEsperas, { itens: [espera({ espera_minutos: minutos })] }));
      assert.match(maiores, new RegExp(`>${esperado}<`));

      const caminhoes = html(
        createElement(BlocoCaminhoesQueMaisEsperaram, {
          itens: [caminhao({ espera_total_minutos: minutos, maior_espera_minutos: minutos })],
        }),
      );
      assert.match(caminhoes, new RegExp(`>${esperado}<`)); // espera total
      assert.match(caminhoes, new RegExp(`maior espera ${esperado}<`));

      const equipamentos = html(createElement(BlocoUsoEquipamentos, { itens: [uso({ tempo_de_uso_minutos: minutos })] }));
      assert.match(equipamentos, new RegExp(`>${esperado}<`));
    });
  }

  it("valores abaixo de 1 min não aparecem como `0 min` nem `1 min` em nenhum bloco", () => {
    for (const m of [0.1, 0.2, 0.3, 0.7]) {
      const out = [
        html(createElement(BlocoMaioresEsperas, { itens: [espera({ espera_minutos: m })] })),
        html(createElement(BlocoCaminhoesQueMaisEsperaram, { itens: [caminhao({ espera_total_minutos: m, maior_espera_minutos: m })] })),
        html(createElement(BlocoUsoEquipamentos, { itens: [uso({ tempo_de_uso_minutos: m })] })),
      ].join("");
      assert.doesNotMatch(out, /\b[01] min</);
    }
  });

  it("equipamento com uso mínimo não é tratado como sem uso: critério vem do número, não do texto", () => {
    const itens = [
      uso({ equipamento_id: "e1", nome: "Com uso mínimo", tempo_de_uso_minutos: 0.2, operacoes_atendidas: 1 }),
      uso({ equipamento_id: "e2", nome: "Sem uso", tempo_de_uso_minutos: 0, operacoes_atendidas: 0 }),
    ];
    const out = html(createElement(BlocoUsoEquipamentos, { itens }));
    assert.match(out, />12 s</);
    assert.match(out, /text-t3">0 s</); // só o sem uso é esmaecido
    assert.equal(out.match(/text-t3">0 s</g)?.length, 1);
    assert.match(out, /bg-primary"/); // o de uso mínimo é o líder, com barra cheia
  });
});

describe("BlocoOcorrenciasPorTipo", () => {
  const itens = [
    { tipo: "EQUIPAMENTO_QUEBRADO", rotulo: "Equipamento quebrado", quantidade: 4 },
    { tipo: "DOCUMENTACAO_IRREGULAR", rotulo: "Documentação irregular", quantidade: 2 },
  ];

  it("mostra título, total, rótulos e quantidades, na ordem recebida", () => {
    const out = html(createElement(BlocoOcorrenciasPorTipo, { itens }));
    assert.match(out, /Ocorrências por tipo/);
    assert.match(out, /6 no período/);
    assert.match(out, /Equipamento quebrado/);
    assert.ok(posicao(out, "Equipamento quebrado") < posicao(out, "Documentação irregular"));
  });

  it("barras proporcionais à maior quantidade, nunca acima de 100%", () => {
    const out = html(createElement(BlocoOcorrenciasPorTipo, { itens }));
    assert.match(out, /width:100%/); // 4 de 4
    assert.match(out, /width:50%/); // 2 de 4
  });

  it("sem ocorrências: estado vazio, 0 no período e nenhuma barra", () => {
    const out = html(createElement(BlocoOcorrenciasPorTipo, { itens: [] }));
    assert.match(out, /0 no período/);
    assert.match(out, /Nenhuma ocorrência registrada neste período/);
    assert.doesNotMatch(out, /width:/);
  });
});
