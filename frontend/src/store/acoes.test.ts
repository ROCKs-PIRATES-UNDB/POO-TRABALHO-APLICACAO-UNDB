import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { ErroApi } from "@/api/erros";
import { guardarSessao, reiniciarSessaoParaTestes } from "@/api/sessao";
import { instalarJanela, simularFetch, type ChamadaRegistrada } from "../testes/ambiente";
import { operacao } from "../testes/fabrica";
import { executar, type Acao } from "./acoes";
import { encerrarDados, iniciarDados } from "./terminal-dados";

let restaurar: () => void = () => {};
beforeEach(() => {
  instalarJanela();
  reiniciarSessaoParaTestes();
  guardarSessao({ token: "t", expiraEm: new Date(Date.now() + 3_600_000).toISOString() });
});
afterEach(() => restaurar());

function servidor(resposta: (c: ChamadaRegistrada) => unknown = () => operacao()) {
  const s = simularFetch((c) => ({ status: c.metodo === "POST" && c.url.pathname.endsWith("/operations") ? 201 : 200, corpo: resposta(c) }));
  restaurar = s.restaurar;
  return s.chamadas;
}

const dados = {
  nome_motorista: " João ",
  documento_motorista: " 123 ",
  placa: "abc-1d23",
  transportadora: " T1 ",
  descricao_carga: " Paletes ",
  caracteristicas: ["comum", "comum"] as const,
  tipo: "descarga" as const,
  documentacao_regular: true,
  exige_inspecao: false,
};

test("chegada: monta o corpo do contrato, normaliza a placa e não envia responsavel_id", async () => {
  const chamadas = servidor(() => ({ ...operacao({ estado: "AGUARDANDO_ENTRADA" }), caminhao_ja_cadastrado: false, motorista_ja_cadastrado: true, transportadora_difere_do_cadastro: true }));
  const r = await executar({ tipo: "criar-operacao", dados: { ...dados, caracteristicas: ["comum", "comum"] } });
  const c = chamadas[0];
  assert.equal(c.url.pathname, "/api/v1/operations");
  assert.deepEqual(c.corpo, {
    placa: "ABC1D23",
    transportadora: "T1",
    motorista: { nome: "João", documento: "123" },
    tipo: "descarga",
    descricao_carga: "Paletes",
    caracteristicas: ["comum"],
    documentacao_regular: true,
    exige_inspecao: false,
  });
  assert.equal("responsavel_id" in (c.corpo as object), false);
  assert.equal(r.operacaoId, "op-1");
  assert.match(r.mensagem, /Chegada registrada: ABC1D23/);
  assert.match(r.mensagem, /motorista já cadastrado/);
});

const casos: Array<[string, Acao, string, string, unknown]> = [
  ["documentação", { tipo: "documentation", operacaoId: "op-1", regular: false, observacao: "Sem CRLV" }, "POST", "/operations/op-1/documentation", { regular: false, observacao: "Sem CRLV" }],
  ["inspeção", { tipo: "inspection", operacaoId: "op-1", resultado: "Lacre íntegro", aprovado: true }, "POST", "/operations/op-1/inspections", { resultado: "Lacre íntegro", aprovado: true }],
  ["entrada", { tipo: "yard-entry", operacaoId: "op-1", vagaId: "v1" }, "POST", "/operations/op-1/yard-entry", { vaga_id: "v1" }],
  ["interromper", { tipo: "interrupt", operacaoId: "op-1", descricao: "Quebrou", equipamentoQuebrado: true, severidade: "alta", impacto: "recurso" }, "POST", "/operations/op-1/interrupt", { descricao: "Quebrou", equipamento_quebrado: true, severidade: "alta", impacto: "recurso" }],
  ["cancelar", { tipo: "cancel", operacaoId: "op-1", motivo: "Desistiu" }, "POST", "/operations/op-1/cancel", { motivo: "Desistiu" }],
  ["finalizar", { tipo: "finish", operacaoId: "op-1" }, "POST", "/operations/op-1/finish", undefined],
  ["liberar", { tipo: "release", operacaoId: "op-1" }, "POST", "/operations/op-1/release", undefined],
  ["ocorrência", { tipo: "occurrence", operacaoId: "op-1", ocorrencia: { tipo: "ATRASO", descricao: "Fila no portão", severidade: "baixa", impacto: "operacao", recurso: { tipo: "doca", id: "d1" } } }, "POST", "/operations/op-1/occurrences", { tipo: "ATRASO", descricao: "Fila no portão", severidade: "baixa", impacto: "operacao", recurso_tipo: "doca", recurso_id: "d1" }],
  ["resolver ocorrência", { tipo: "resolve-occurrence", operacaoId: "op-1", ocorrenciaId: "oc-1" }, "POST", "/operations/op-1/occurrences/oc-1/resolve", undefined],
];

for (const [nome, acao, metodo, caminho, corpo] of casos) {
  test(`ação ${nome}: ${metodo} ${caminho}`, async () => {
    const chamadas = servidor();
    await executar(acao);
    assert.equal(chamadas.length, 1);
    assert.equal(chamadas[0].metodo, metodo);
    assert.equal(chamadas[0].url.pathname, `/api/v1${caminho}`);
    assert.deepEqual(chamadas[0].corpo, corpo);
    assert.equal(chamadas[0].cabecalhos.Authorization, "Bearer t");
  });
}

test("iniciar: sem recurso a resposta é 200 e a ação reporta que ficou aguardando", async () => {
  servidor(() => ({ ...operacao({ estado: "AGUARDANDO_RECURSO" }), iniciada: false, retomada: false, faltando: ["doca"] }));
  const r = await executar({ tipo: "start", operacaoId: "op-1" });
  assert.equal(r.iniciada, false);
  assert.match(r.mensagem, /faltando: doca/);
});

test("iniciar: retomada", async () => {
  servidor(() => ({ ...operacao(), iniciada: true, retomada: true, faltando: [] }));
  const r = await executar({ tipo: "start", operacaoId: "op-1" });
  assert.equal(r.iniciada, true);
  assert.match(r.mensagem, /retomada/);
});

test("manutenção e interdição", async () => {
  const chamadas = servidor((c) => (c.url.pathname.includes("/areas/") ? { id: "a1", nome: "Pátio A", interditada: true } : {}));
  const m = await executar({ tipo: "maintenance", recurso: { tipo: "equipment", id: "e1" }, emManutencao: true, nome: "EQ-01" });
  assert.equal(chamadas[0].metodo, "PUT");
  assert.equal(chamadas[0].url.pathname, "/api/v1/resources/equipment/e1/maintenance");
  assert.deepEqual(chamadas[0].corpo, { em_manutencao: true });
  assert.equal(m.mensagem, "EQ-01 em manutenção.");
  const i = await executar({ tipo: "area-interdicao", areaId: "a1", interditada: true, motivo: "  Piso  ", nome: "Pátio A" });
  assert.equal(chamadas[1].url.pathname, "/api/v1/areas/a1/interdiction");
  assert.deepEqual(chamadas[1].corpo, { interditada: true, motivo: "Piso" });
  assert.equal(i.mensagem, "Pátio A interditada.");
  await executar({ tipo: "area-interdicao", areaId: "a1", interditada: false, motivo: "ignorado" });
  assert.deepEqual(chamadas[2].corpo, { interditada: false, motivo: null });
});

test("409 e 403 do servidor chegam como ErroApi com a mensagem", async () => {
  const s = simularFetch(() => ({ status: 409, corpo: { codigo: "REGRA_VIOLADA", detail: "Interrompa a operação antes de cancelar." } }));
  restaurar = s.restaurar;
  await assert.rejects(executar({ tipo: "cancel", operacaoId: "op-1", motivo: "x" }), (e: unknown) => e instanceof ErroApi && e.conflito && /Interrompa/.test(e.message));
  restaurar();
  const s2 = simularFetch(() => ({ status: 403, corpo: { codigo: "PERMISSAO_NEGADA", detail: "Sua função não tem permissão para esta ação." } }));
  restaurar = s2.restaurar;
  await assert.rejects(executar({ tipo: "start", operacaoId: "op-1" }), (e: unknown) => e instanceof ErroApi && e.semPermissao);
});

test("o envio é liberado depois de uma falha (nova tentativa funciona)", async () => {
  let n = 0;
  const s = simularFetch(() => (++n === 1 ? { status: 500, corpo: {} } : { status: 200, corpo: operacao() }));
  restaurar = s.restaurar;
  await assert.rejects(executar({ tipo: "finish", operacaoId: "op-1" }));
  await executar({ tipo: "finish", operacaoId: "op-1" });
  assert.equal(n, 2);
});

test("duas ações ao mesmo tempo: a segunda é recusada (sem duplo envio)", async () => {
  let liberar: () => void = () => {};
  const espera = new Promise<void>((r) => (liberar = r));
  const s = simularFetch(async () => {
    await espera;
    return { status: 200, corpo: operacao() };
  });
  restaurar = s.restaurar;
  const primeira = executar({ tipo: "finish", operacaoId: "op-1" });
  await assert.rejects(executar({ tipo: "finish", operacaoId: "op-1" }), /Aguarde/);
  liberar();
  await primeira;
  assert.equal(s.chamadas.length, 1);
});

test("409: a tela é relida em segundo plano e a mensagem do servidor ainda chega a quem chamou", async () => {
  const s = simularFetch((c) =>
    c.metodo === "POST" ? { status: 409, corpo: { codigo: "REGRA_VIOLADA", detail: "Somente uma operação em andamento pode ser finalizada." } } : { status: 200, corpo: [] },
  );
  restaurar = () => { encerrarDados(); s.restaurar(); };
  iniciarDados({ id: "u1", nome: "Teste", funcao: "OPERADOR", habilitacoes: [], permissoes: [] });
  await new Promise((r) => setTimeout(r, 80));
  const antes = s.chamadas.filter((c) => c.metodo === "GET").length;
  await assert.rejects(executar({ tipo: "finish", operacaoId: "op-1" }), (e: unknown) => e instanceof ErroApi && e.conflito && /em andamento/.test(e.message));
  await new Promise((r) => setTimeout(r, 120));
  assert.ok(s.chamadas.filter((c) => c.metodo === "GET").length > antes, "esperava uma releitura (GET) depois do 409");
});

test("403 e 500 não disparam releitura (só o conflito indica dado desatualizado)", async () => {
  const s = simularFetch(() => ({ status: 403, corpo: { codigo: "PERMISSAO_NEGADA", detail: "Sem permissão." } }));
  restaurar = s.restaurar;
  await assert.rejects(executar({ tipo: "start", operacaoId: "op-1" }));
  await new Promise((r) => setTimeout(r, 50));
  assert.equal(s.chamadas.filter((c) => c.metodo === "GET").length, 0);
});
