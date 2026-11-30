import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, it } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { guardarSessao, reiniciarSessaoParaTestes } from "@/api/sessao";
import { operacoesApi } from "@/api";
import { instalarJanela, simularFetch } from "@/testes/ambiente";
import { adaptarOperacao } from "@/api/adaptadores";
import { operacao, operacaoAnterior } from "@/testes/fabrica";
import { DetalheCaminhao } from "./details";
import { ErroApi, mensagemDeErro } from "@/api/erros";
import {
  anexarPagina,
  AvisoHistoricoPorPlaca,
  estadoInicial,
  falharPagina,
  ListaOperacoesAnteriores,
  SecaoOperacoesAnteriores,
  type EstadoHistorico,
} from "./operacoes-anteriores";
import {
  TAMANHO_PAGINA_HISTORICO,
  placaParaHistorico,
} from "@/lib/historico";

const pronto = (
  itens = [operacaoAnterior()],
  total = itens.length,
): EstadoHistorico => ({
  ...estadoInicial("ABC1D23"),
  status: "pronto",
  itens,
  total,
});
const html = (
  estado: EstadoHistorico,
  extra: Partial<Parameters<typeof ListaOperacoesAnteriores>[0]> = {},
) =>
  renderToStaticMarkup(
    createElement(ListaOperacoesAnteriores, {
      placa: "ABC1D23",
      estado,
      hrefDe: (id: string) => `/fila?operacao=${id}&q=ABC1D23`,
      ...extra,
    }),
  );

describe("seção Operações anteriores", () => {
  it("título, descrição e separação da fila ativa", () => {
    const out = html(pronto());
    assert.match(out, /Operações anteriores/);
    assert.match(out, /Não fazem parte da fila ativa/);
  });

  it("operação concluída: placa, transportadora, chegada, liberação e espera formatadas", () => {
    const out = html(pronto());
    assert.match(out, /ABC1D23/);
    assert.match(out, /Concluída/);
    assert.match(out, /Rota Sul · chegou 20\/11,? 10:00/);
    assert.match(out, /Liberada 20\/11,? 11:30/);
    assert.match(out, /Espera: 25 min/);
    assert.doesNotMatch(out, /Motivo:/);
  });

  it("cancelada antes de iniciar: motivo, sem espera calculada e sem 0 min", () => {
    const o = operacaoAnterior({
      cancelada: true,
      iniciada_em: null,
      espera_minutos: null,
      motivo_cancelamento: "Desistiu da carga",
    });
    const out = html(pronto([o]));
    assert.match(out, /Cancelada antes do início/);
    assert.match(out, /Motivo: Desistiu da carga/);
    assert.match(out, /Espera: Não iniciada/);
    assert.doesNotMatch(out, /0 min/);
  });

  it("cancelada depois de iniciar: mostra a espera até o primeiro início", () => {
    const o = operacaoAnterior({
      cancelada: true,
      motivo_cancelamento: "Carga recusada",
      espera_minutos: 18,
    });
    const out = html(pronto([o]));
    assert.match(out, /Cancelada após o início/);
    assert.match(out, /Espera: 18 min/);
  });

  it("mantém a ordem da API (mais recente primeiro) e liga cada linha à operação pelo id", () => {
    const itens = [
      operacaoAnterior({ id: "nova", liberada_em: "2026-11-22T14:00:00Z" }),
      operacaoAnterior({ id: "velha", liberada_em: "2026-11-10T14:00:00Z" }),
    ];
    const out = html(pronto(itens));
    assert.ok(out.indexOf("operacao=nova") < out.indexOf("operacao=velha"));
    assert.match(out, /href="\/fila\?operacao=nova&amp;q=ABC1D23"/);
  });

  it("marca a operação selecionada (aria-current) e só ela", () => {
    const itens = [
      operacaoAnterior({ id: "a" }),
      operacaoAnterior({ id: "b" }),
    ];
    const out = html(pronto(itens), { selecionadoId: "b" });
    assert.equal(out.match(/aria-current="true"/g)?.length, 1);
    const ancora = out.match(/<a [^>]*aria-current="true"[^>]*>/)?.[0] ?? "";
    assert.match(ancora, /operacao=b/);
  });

  it("sem histórico: mensagem contextual para a placa", () => {
    const out = html(pronto([]));
    assert.match(
      out,
      /Nenhuma operação anterior encontrada para a placa ABC1D23/,
    );
  });

  it("carregando e erro seguem o padrão da página", () => {
    assert.match(
      html(estadoInicial("ABC1D23")),
      /role="status"[^>]*>Carregando operações anteriores/,
    );
    const erro = html(
      {
        ...estadoInicial("ABC1D23"),
        status: "erro",
        erro: "Servidor indisponível",
      },
      { aoTentarNovamente: () => {} },
    );
    assert.match(erro, /role="alert"/);
    assert.match(erro, /Servidor indisponível/);
    assert.match(erro, /Tentar novamente/);
    assert.doesNotMatch(erro, /Nenhuma operação anterior/);
  });

  it("paginação: contador parcial e 'Carregar mais' só quando há mais", () => {
    const parcial = html(pronto([operacaoAnterior()], 45), {
      aoCarregarMais: () => {},
    });
    assert.match(parcial, /1 de 45/);
    assert.match(parcial, /Carregar mais/);
    assert.doesNotMatch(
      html(pronto([operacaoAnterior()], 1), { aoCarregarMais: () => {} }),
      /Carregar mais/,
    );
  });
});

describe("consulta do histórico", () => {
  let restaurar: () => void = () => {};
  beforeEach(() => {
    instalarJanela();
    reiniciarSessaoParaTestes();
    guardarSessao({
      token: "tok",
      expiraEm: new Date(Date.now() + 3_600_000).toISOString(),
    });
  });
  afterEach(() => restaurar());

  it("chama GET /operations/history com a placa e a página pedida", async () => {
    const s = simularFetch(() => ({
      status: 200,
      corpo: {
        itens: [operacaoAnterior()],
        total: 1,
        limite: 20,
        deslocamento: 40,
      },
    }));
    restaurar = s.restaurar;
    const r = await operacoesApi.listarOperacoesAnteriores("ABC1D23", {
      limite: 20,
      deslocamento: 40,
    });
    const c = s.chamadas[0];
    assert.equal(c.metodo, "GET");
    assert.equal(c.url.pathname, "/api/v1/operations/history");
    assert.equal(c.url.searchParams.get("placa"), "ABC1D23");
    assert.equal(c.url.searchParams.get("limite"), "20");
    assert.equal(c.url.searchParams.get("deslocamento"), "40");
    assert.equal(r.itens[0].id, "ant-1");
  });

  it("422 de placa inválida vira mensagem amigável, sem texto técnico", async () => {
    const s = simularFetch(() => ({
      status: 422,
      corpo: { codigo: "DADO_INVALIDO", detail: "A placa informada é inválida." },
    }));
    restaurar = s.restaurar;
    const erro = await operacoesApi
      .listarOperacoesAnteriores("A")
      .then(() => null, (x: unknown) => x);
    assert.ok(erro instanceof ErroApi);
    assert.equal(erro.status, 422);
    const estado: EstadoHistorico = {
      ...estadoInicial("A"),
      status: "erro",
      erro: mensagemDeErro(erro, "Não foi possível carregar as operações anteriores."),
    };
    const out = html(estado, { aoTentarNovamente: () => {} });
    assert.match(out, /A placa informada é inválida\./);
    assert.doesNotMatch(out, /422|DADO_INVALIDO|undefined|\[object/);
  });

  it("falha de conexão: mensagem de indisponibilidade com 'Tentar novamente'", async () => {
    const s = simularFetch(() => {
      throw new TypeError("Failed to fetch");
    });
    restaurar = s.restaurar;
    const erro = await operacoesApi
      .listarOperacoesAnteriores("ABC1D23")
      .then(() => null, (x: unknown) => x);
    const estado: EstadoHistorico = {
      ...estadoInicial("ABC1D23"),
      status: "erro",
      erro: mensagemDeErro(erro, "Não foi possível carregar as operações anteriores."),
    };
    const out = html(estado, { aoTentarNovamente: () => {} });
    assert.match(out, /Não foi possível falar com o servidor/);
    assert.match(out, /Tentar novamente/);
    assert.doesNotMatch(out, /Failed to fetch|TypeError/);
  });

  it("o painel abre a operação pelo id selecionado (GET /operations/{id})", async () => {
    const s = simularFetch(() => ({ status: 200, corpo: {} }));
    restaurar = s.restaurar;
    await operacoesApi.consultarOperacao("ant-7");
    assert.equal(s.chamadas[0].url.pathname, "/api/v1/operations/ant-7");
  });
});

describe("integração com a Fila e a busca global", () => {
  const fonte = (caminho: string) =>
    readFileSync(new URL(caminho, import.meta.url), "utf8");

  it("a busca global continua indo para /fila?q=", () => {
    const topo = fonte("../layout/top-bar.tsx");
    assert.match(topo, /action="\/fila"/);
    assert.match(topo, /name="q"/);
  });

  it("a Fila só consulta o histórico para placas e mantém as seções ativas", () => {
    const fila = fonte("../views/fila-view.tsx");
    assert.match(fila, /placaParaHistorico\(q\)/);
    assert.match(fila, /\{placaHistorico \? \(/);
    assert.match(fila, /<AvisoHistoricoPorPlaca termo=\{q\} \/>/);
    for (const titulo of ["Na fila", "Pré-entrada", "Em operação e liberação"])
      assert.ok(fila.includes(titulo), titulo);
  });
});

describe("detalhe de operação anterior (painel existente)", () => {
  const renderizar = (
    extra: Parameters<typeof operacao>[0],
    anterior: Parameters<typeof DetalheCaminhao>[0]["anterior"],
  ) =>
    renderToStaticMarkup(
      createElement(DetalheCaminhao, {
        op: adaptarOperacao(
          operacao({ estado: "FINALIZADO", ...extra }),
          { vagas: [], docas: [], equipamentos: [] },
          new Date(),
        ),
        item: null,
        recursos: { vaga: null, doca: null, equipamento: null },
        etapa: { desde: "", media: null },
        ocorrencias: [],
        linkPatio: null,
        anterior,
      }),
    );

  it("mostra o resultado e o motivo e omite etapa atual e recursos (não são os da operação)", () => {
    const out = renderizar(
      { cancelada: true, motivo_cancelamento: "Carga recusada" },
      {
        resultado: "Cancelada após o início",
        liberadaEm: "2026-11-20T14:30:00Z",
        espera: "18 min",
        motivo: "Carga recusada",
      },
    );
    assert.match(out, /Cancelada após o início/);
    assert.match(out, /Motivo do cancelamento/);
    assert.match(out, /Carga recusada/);
    assert.match(out, /Espera até iniciar/);
    assert.match(out, /20\/11,? 11:30/);
    assert.doesNotMatch(
      out,
      /Etapa atual|Na etapa há|>Vaga<|>Doca<|>Equipamento<|Ver no Pátio/,
    );
  });

  it("operação ativa continua com o painel original (sem 'anterior')", () => {
    const out = renderizar({ estado: "EM_OPERACAO" }, undefined);
    assert.match(out, /Etapa atual/);
    assert.match(out, /Vaga/);
  });
});

const vinte = (prefixo: string, n = 20) =>
  Array.from({ length: n }, (_, i) =>
    operacaoAnterior({ id: `${prefixo}-${i}`, placa: prefixo.toUpperCase() }),
  );

describe("campos da linha: tipo e primeiro início", () => {
  it("mostra o tipo da operação e o primeiro início quando existe", () => {
    const out = html(pronto([operacaoAnterior({ tipo: "descarga" })]));
    assert.match(out, /Descarga · primeiro início 20\/11,? 10:25/);
    assert.match(
      html(pronto([operacaoAnterior({ tipo: "carga" })])),
      /Carga · primeiro início/,
    );
  });

  it("cancelada antes de iniciar: sem primeiro início, tipo e motivo visíveis, espera 'Não iniciada'", () => {
    const o = operacaoAnterior({
      tipo: "carga",
      cancelada: true,
      iniciada_em: null,
      espera_minutos: null,
      motivo_cancelamento: "Documentação recusada pelo cliente",
    });
    const out = html(pronto([o]));
    assert.match(out, /Carga</);
    assert.doesNotMatch(out, /primeiro início/);
    assert.match(out, /Motivo: Documentação recusada pelo cliente/);
    assert.match(out, /Espera: Não iniciada/);
    assert.match(out, /Cancelada antes do início/);
  });

  it("motivo e transportadora longos quebram linha (sem truncar nem estourar a largura)", () => {
    const o = operacaoAnterior({
      cancelada: true,
      motivo_cancelamento: "Motivo muito longo ".repeat(6),
    });
    const out = html(pronto([o]));
    assert.doesNotMatch(out, /class="[^"]*\btruncate\b[^"]*"/);
    assert.match(out, /break-words/);
  });
});

describe("paginação do histórico (20 por página)", () => {
  it("o tamanho da página é 20", () => assert.equal(TAMANHO_PAGINA_HISTORICO, 20));

  it("página cheia com mais registros: '20 de 45' e 'Carregar mais'", () => {
    const out = html(pronto(vinte("ABC1D23"), 45), { aoCarregarMais: () => {} });
    assert.match(out, /20 de 45/);
    assert.match(out, /Carregar mais/);
  });

  it("fim da paginação: total carregado, só o número e sem 'Carregar mais'", () => {
    const out = html(pronto(vinte("ABC1D23"), 20), { aoCarregarMais: () => {} });
    assert.doesNotMatch(out, /Carregar mais/);
    assert.doesNotMatch(out, /20 de 20/);
  });

  it("carregando mais mantém os itens já exibidos e desabilita só o botão", () => {
    const out = html(
      { ...pronto(vinte("ABC1D23"), 45), carregandoMais: true },
      { aoCarregarMais: () => {} },
    );
    assert.equal((out.match(/href="\/fila\?operacao=/g) ?? []).length, 20);
    assert.match(out, /<button[^>]*disabled[^>]*>Carregando…/);
  });

  it("anexarPagina junta a página seguinte, atualiza o total e não duplica", () => {
    const base = pronto(vinte("ABC1D23"), 45);
    const proxima = [...vinte("ABC1D23").slice(15), ...vinte("ABC1D23x", 15)];
    const novo = anexarPagina(base, "ABC1D23", proxima, 46);
    assert.equal(novo.itens.length, 35); // 20 + 15 novas (5 repetidas descartadas)
    assert.equal(new Set(novo.itens.map((i) => i.id)).size, 35);
    assert.equal(novo.total, 46);
    assert.equal(novo.carregandoMais, false);
  });

  it("troca de placa durante a consulta: resposta atrasada de outra placa é descartada", () => {
    const daNova = pronto(vinte("XYZ9K88", 3), 3); // estado já é de ABC1D23
    const atual = { ...daNova, placa: "XYZ9K88" };
    const depois = anexarPagina(atual, "ABC1D23", vinte("ABC1D23"), 40);
    assert.equal(depois, atual); // nada muda, nada se mistura
    assert.ok(depois.itens.every((i) => i.placa === "XYZ9K88"));
    assert.equal(
      falharPagina(atual, "ABC1D23", "falhou"),
      atual,
    );
  });

  it("falha ao carregar mais mantém os itens e mostra o erro sem esconder a lista", () => {
    const base = { ...pronto(vinte("ABC1D23"), 45), carregandoMais: true };
    const falho = falharPagina(base, "ABC1D23", "Não foi possível carregar mais operações.");
    assert.equal(falho.itens.length, 20);
    assert.equal(falho.carregandoMais, false);
    const out = html(falho, { aoCarregarMais: () => {} });
    assert.match(out, /Não foi possível carregar mais operações\./);
    assert.match(out, /Carregar mais/);
  });
});

describe("pesquisa por placa e estados sem consulta", () => {
  it("normaliza a grafia: hífen, espaço e minúsculas viram a mesma placa", () => {
    for (const bruta of ["ABC-1D23", "abc 1d23", " ABC1D23 "])
      assert.equal(placaParaHistorico(bruta), "ABC1D23");
  });

  it("termos que não são placa completa não consultam (sem correspondência parcial)", () => {
    for (const termo of ["", "ABC", "ABC1", "Rota Sul", "ABCDEFG", "1234567", "ABC1D23XYZ"])
      assert.equal(placaParaHistorico(termo), null, termo);
  });

  it("estado inicial (busca vazia): orienta a buscar a placa, sem lista nem erro", () => {
    const out = renderToStaticMarkup(createElement(AvisoHistoricoPorPlaca, { termo: "" }));
    assert.match(out, /Operações anteriores/);
    assert.match(out, /Busque uma placa completa/);
    assert.doesNotMatch(out, /role="alert"/);
  });

  it("placa inválida: mensagem amigável com o termo e o formato esperado", () => {
    const out = renderToStaticMarkup(createElement(AvisoHistoricoPorPlaca, { termo: "AB" }));
    assert.match(out, /“AB” não parece uma placa completa/);
    assert.match(out, /5 a 8 letras ou números/);
  });

  it("Seção de outra placa nasce 'carregando', sem itens de outra consulta", () => {
    const out = renderToStaticMarkup(
      createElement(SecaoOperacoesAnteriores, {
        placa: "XYZ9K88",
        hrefDe: (id: string) => `/fila?operacao=${id}`,
      }),
    );
    assert.match(out, /XYZ9K88/);
    assert.match(out, /Carregando operações anteriores/);
    assert.doesNotMatch(out, /ABC1D23|href="\/fila\?operacao=/);
  });

});
