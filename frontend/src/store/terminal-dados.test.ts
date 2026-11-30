import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import type { UsuarioResposta } from "@/api/contrato";
import { guardarSessao, reiniciarSessaoParaTestes } from "@/api/sessao";
import { instalarJanela, simularFetch, type ChamadaRegistrada } from "../testes/ambiente";
import { contagemFinalizadas, itemFila, operacao, painel, recursos } from "../testes/fabrica";
import { atualizar, iniciarDados, lerFoto, reiniciarDadosParaTestes } from "./terminal-dados";

let restaurar: () => void = () => {};
beforeEach(() => {
  instalarJanela();
  reiniciarSessaoParaTestes();
  reiniciarDadosParaTestes();
  guardarSessao({ token: "tok-1", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
});
afterEach(() => {
  reiniciarDadosParaTestes();
  restaurar();
});

const usuario = { id: "u-1", nome: "Marina", funcao: "RECEPCAO", permissoes: [] } as unknown as UsuarioResposta;

function servidor() {
  const s = simularFetch((c) => {
    const caminho = c.url.pathname.replace("/api/v1", "");
    if (caminho === "/resources") return { status: 200, corpo: recursos() };
    if (caminho === "/dashboard") return { status: 200, corpo: painel() };
    if (caminho === "/queue") return { status: 200, corpo: [itemFila()] };
    if (caminho === "/operations/active-details") return { status: 200, corpo: [operacao({ id: "op-1" }), operacao({ id: "op-2" })] };
    if (caminho === "/reports/finalized-count") return { status: 200, corpo: contagemFinalizadas() };
    if (caminho === "/occurrences") return { status: 200, corpo: { itens: [], total: 0, abertas: 0, resolvidas: 0, limite: 500, deslocamento: 0 } };
    return { status: 404, corpo: { codigo: "NAO_ENCONTRADO", detail: caminho } };
  });
  restaurar = s.restaurar;
  return s;
}

const lotes = (chamadas: ChamadaRegistrada[]) => chamadas.filter((c) => c.url.pathname.endsWith("/operations/active-details")).length;
const individuais = (chamadas: ChamadaRegistrada[]) =>
  chamadas.filter((c) => /\/operations\/(?!active-details$)[^/]+$/.test(c.url.pathname)).length;

test("a primeira leitura monta a fotografia com 1 chamada em lote e nenhuma individual", async () => {
  const s = servidor();
  iniciarDados(usuario);
  await atualizar();
  assert.equal(lerFoto().status, "pronto");
  assert.equal(lerFoto().terminal?.operacoes.length, 2);
  assert.equal(lotes(s.chamadas), 1);
  assert.equal(individuais(s.chamadas), 0);
});

test("atualizações simultâneas (polling) compartilham a leitura em andamento: um único lote", async () => {
  const s = servidor();
  iniciarDados(usuario);
  await Promise.all([atualizar(), atualizar(), atualizar()]);
  assert.equal(lotes(s.chamadas), 1);
});

test("cada ciclo de atualização faz exatamente um lote, sem chamadas individuais", async () => {
  const s = servidor();
  iniciarDados(usuario);
  await atualizar();
  await atualizar();
  await atualizar();
  assert.equal(lotes(s.chamadas), 3);
  assert.equal(individuais(s.chamadas), 0);
});

test("a atualização forçada (depois de uma ação) faz uma nova leitura completa em lote", async () => {
  const s = servidor();
  iniciarDados(usuario);
  const primeira = atualizar();
  const forcada = atualizar(true); // espera a primeira terminar e lê de novo
  await Promise.all([primeira, forcada]);
  assert.equal(lotes(s.chamadas), 2);
  assert.equal(individuais(s.chamadas), 0);
  assert.equal(lerFoto().erro, null);
});
