import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, test } from "node:test";
import { operacoesApi } from "@/api";
import { ErroApi } from "@/api/erros";
import { guardarSessao, reiniciarSessaoParaTestes } from "@/api/sessao";
import { instalarJanela, simularFetch, type ChamadaRegistrada } from "../testes/ambiente";
import { contagemFinalizadas, itemFila, operacao, painel, recursos } from "../testes/fabrica";
import { carregarRespostas, periodoDeHoje } from "./carregar-terminal";
import { montarTerminal } from "./terminal-modelo";

let restaurar: () => void = () => {};
beforeEach(() => {
  instalarJanela();
  reiniciarSessaoParaTestes();
  guardarSessao({ token: "tok-1", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
});
afterEach(() => restaurar());

const usuario = { id: "u-1", nome: "Marina", funcao: "RECEPCAO" as const, permissoes: [] as string[] };

function servidor(falhar?: (c: ChamadaRegistrada) => boolean, ativas: unknown[] = [operacao()]) {
  const s = simularFetch((c) => {
    if (falhar?.(c)) return { status: 500, corpo: { codigo: "ERRO_INTERNO", detail: "falhou" } };
    const caminho = c.url.pathname.replace("/api/v1", "");
    if (caminho === "/resources") return { status: 200, corpo: recursos() };
    if (caminho === "/dashboard") return { status: 200, corpo: painel() };
    if (caminho === "/queue") return { status: 200, corpo: [itemFila()] };
    if (caminho === "/operations/active-details") return { status: 200, corpo: ativas };
    if (caminho === "/reports/finalized-count") {
      return { status: 200, corpo: contagemFinalizadas({ finalizadas: 9, de: c.url.searchParams.get("de")!, ate: c.url.searchParams.get("ate")! }) };
    }
    if (caminho === "/occurrences") return { status: 200, corpo: { itens: [], total: 0, abertas: 0, resolvidas: 0, limite: 500, deslocamento: 0 } };
    return { status: 404, corpo: { codigo: "NAO_ENCONTRADO", detail: caminho } };
  });
  restaurar = s.restaurar;
  return s;
}

const caminhosDe = (s: { chamadas: ChamadaRegistrada[] }) => s.chamadas.map((c) => c.url.pathname.replace("/api/v1", ""));

test("o detalhe das operações ativas vem de UMA chamada em lote (GET /operations/active-details)", async () => {
  const s = servidor(undefined, [operacao({ id: "op-1" }), operacao({ id: "op-2" }), operacao({ id: "op-3" })]);
  const r = await carregarRespostas(usuario);
  const caminhos = caminhosDe(s);
  assert.equal(caminhos.filter((p) => p === "/operations/active-details").length, 1);
  assert.deepEqual(r.operacoes.map((o) => o.id), ["op-1", "op-2", "op-3"]);
});

test("não há chamada individual por operação nem a lista de resumos (sem N+1)", async () => {
  const s = servidor(undefined, Array.from({ length: 12 }, (_, i) => operacao({ id: `op-${i + 1}` })));
  const r = await carregarRespostas(usuario);
  const caminhos = caminhosDe(s);
  assert.equal(r.operacoes.length, 12);
  assert.equal(caminhos.some((p) => /^\/operations\/(?!active-details$)[^/]+$/.test(p)), false, "nenhum GET /operations/{id}");
  assert.equal(caminhos.includes("/operations"), false, "o resumo não é mais lido pelo Terminal");
  // 12 operações, e o total de chamadas é o mesmo de 1: recursos, painel, fila, lote, contagem, ocorrências.
  assert.equal(caminhos.length, 6);
});

test("os campos do detalhe chegam intactos e o Terminal é montado com eles", async () => {
  servidor(undefined, [
    operacao({
      id: "op-9",
      historico: [{ id: "h1", tipo: "MUDANCA_ESTADO", descricao: "Início", ocorrido_em: "2026-11-25T09:30:00Z", responsavel_id: "u-1", estado_anterior: "NO_PATIO", estado_novo: "EM_OPERACAO" }],
      carga: { descricao: "Bobinas de aço", caracteristicas: ["frágil"] },
    }),
  ]);
  const r = await carregarRespostas(usuario);
  assert.equal(r.operacoes[0].historico.length, 1);
  assert.equal(r.operacoes[0].carga.descricao, "Bobinas de aço");
  assert.equal(r.operacoes[0].motorista.documento, "123456");
  const t = montarTerminal(r, new Date("2026-11-25T12:00:00Z"));
  assert.equal(t.operacoes[0].id, "op-9");
  assert.equal(t.operacoes[0].historico[0].estado_novo, "EM_OPERACAO");
  assert.equal(t.operacoes[0].carga.descricao, "Bobinas de aço");
});

test("sem operações ativas: lista vazia, e o Terminal monta sem operações", async () => {
  servidor(undefined, []);
  const r = await carregarRespostas(usuario);
  assert.deepEqual(r.operacoes, []);
  const t = montarTerminal(r, new Date("2026-11-25T12:00:00Z"));
  assert.equal(t.operacoes.length, 0);
  assert.equal(t.ocorrencias.length, 0);
});

test("erro no endpoint em lote rejeita o carregamento como ErroApi (mesmo fluxo de erro da fotografia)", async () => {
  servidor((c) => c.url.pathname.endsWith("/operations/active-details"));
  await assert.rejects(carregarRespostas(usuario), (e) => e instanceof ErroApi && e.status === 500);
});

test("o endpoint individual segue disponível para consultas específicas (operações anteriores)", async () => {
  const s = simularFetch(() => ({ status: 200, corpo: operacao({ id: "ant-7" }) }));
  restaurar = s.restaurar;
  const o = await operacoesApi.consultarOperacao("ant-7");
  assert.equal(o.id, "ant-7");
  assert.equal(s.chamadas[0].url.pathname, "/api/v1/operations/ant-7");
});

test("o carregamento do Terminal pede /reports/finalized-count e NÃO pede /reports/summary", async () => {
  const s = servidor();
  await carregarRespostas(usuario);
  const caminhos = s.chamadas.map((c) => c.url.pathname.replace("/api/v1", ""));
  assert.equal(caminhos.filter((p) => p === "/reports/finalized-count").length, 1);
  assert.equal(caminhos.some((p) => p.startsWith("/reports/summary")), false);
  assert.equal(caminhos.some((p) => p === "/reports/summary"), false);
});

test("o período enviado é o de hoje (início do dia no fuso do navegador até agora + 1 min)", async () => {
  const s = servidor();
  const antes = new Date();
  await carregarRespostas(usuario);
  const depois = new Date();
  const q = s.chamadas.find((c) => c.url.pathname.endsWith("/reports/finalized-count"))!.url.searchParams;
  const de = new Date(q.get("de")!);
  const ate = new Date(q.get("ate")!);
  assert.equal(de.getHours() + de.getMinutes() + de.getSeconds() + de.getMilliseconds(), 0, "começa à meia-noite local");
  assert.ok(ate.getTime() >= antes.getTime() + 60_000 && ate.getTime() <= depois.getTime() + 60_000);
  assert.ok(de.getTime() <= antes.getTime());
  assert.deepEqual(periodoDeHoje(new Date("2026-11-25T15:30:00Z")).ate, "2026-11-25T15:31:00.000Z");
});

test("a contagem chega ao Painel como finalizados_hoje; os demais dados continuam carregando", async () => {
  servidor();
  const r = await carregarRespostas(usuario);
  assert.equal(r.finalizadas.finalizadas, 9);
  assert.equal("relatorio" in r, false);
  assert.equal(r.operacoes.length, 1);
  assert.equal(r.fila.length, 1);
  assert.equal(r.funcionarios[0].nome, "Marina");
  const t = montarTerminal(r, new Date("2026-11-25T12:00:00Z"));
  assert.equal(t.dashboard.finalizados_hoje, 9);
  assert.equal(t.operacoes.length, 1);
});

test("erro na contagem rejeita o carregamento como ErroApi (o fluxo de erro/desatualizado da fotografia segue o mesmo)", async () => {
  servidor((c) => c.url.pathname.endsWith("/reports/finalized-count"));
  await assert.rejects(carregarRespostas(usuario), (e) => e instanceof ErroApi && e.status === 500);
});

test("separação: Terminal usa a contagem leve; a página Relatórios segue no relatório completo", () => {
  const ler = (f: string) => readFileSync(new URL(f, import.meta.url), "utf8");
  const carga = ler("./carregar-terminal.ts");
  assert.match(carga, /consultarFinalizadas\(/);
  assert.match(carga, /listarDetalhesDasOperacoesAtivas\(/);
  assert.doesNotMatch(carga, /consultarOperacao\(/);
  assert.doesNotMatch(carga, /emLotes|CONCORRENCIA/);
  assert.doesNotMatch(carga, /consultarRelatorio/);
  const relatorio = ler("../components/views/relatorio-view.tsx");
  assert.match(relatorio, /gestaoApi\.consultarRelatorio\(/);
  assert.doesNotMatch(relatorio, /consultarFinalizadas/);
});
