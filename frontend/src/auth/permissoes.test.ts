import assert from "node:assert/strict";
import { describe, test } from "node:test";
import type { AcaoOperacao, TipoOperacao } from "@/api/contrato";
import { ACOES_PRINCIPAIS, PERMISSAO_DA_ACAO, PERMISSOES, acoesDisponiveis, type Permissao } from "./permissoes";

const todas: AcaoOperacao[] = ["documentation", "inspection", "yard-entry", "start", "interrupt", "cancel", "finish", "release"];
const com = (...p: Permissao[]) => (x: Permissao) => p.includes(x);

test("toda ação do fluxo aponta para uma permissão conhecida", () => {
  for (const a of todas) assert.ok(PERMISSOES.includes(PERMISSAO_DA_ACAO[a]), a);
  assert.deepEqual(Object.keys(PERMISSAO_DA_ACAO).sort(), [...todas].sort());
});

test("sem a permissão, o botão principal não é liberado mesmo que o estado permita", () => {
  const op = { estado: "NO_PATIO", acoes_permitidas: ["start", "interrupt", "cancel"] as AcaoOperacao[] };
  const supervisor = acoesDisponiveis(op, com("interromper", "cancelar", "finalizar_operacao"));
  assert.equal(supervisor.principal, "start");
  assert.equal(supervisor.principalPermitida, false);
  const operador = acoesDisponiveis(op, com("iniciar_operacao", "interromper"));
  assert.equal(operador.principalPermitida, true);
  assert.equal(operador.podeCancelar, false);
});

test("interromper só é oferecido em execução e com permissão", () => {
  const emOperacao = { estado: "EM_OPERACAO", acoes_permitidas: ["finish", "interrupt"] as AcaoOperacao[] };
  assert.equal(acoesDisponiveis(emOperacao, com("interromper")).podeInterromper, true);
  assert.equal(acoesDisponiveis(emOperacao, com()).podeInterromper, false);
  const noPatio = { estado: "NO_PATIO", acoes_permitidas: ["start", "interrupt", "cancel"] as AcaoOperacao[] };
  assert.equal(acoesDisponiveis(noPatio, com("interromper")).podeInterromper, false);
});

test("etapa sem ação principal (finalizada) não oferece nada", () => {
  const r = acoesDisponiveis({ estado: "FINALIZADO", acoes_permitidas: [] }, com(...PERMISSOES));
  assert.deepEqual(r, { principal: null, principalPermitida: false, podeInterromper: false, podeCancelar: false, habilitacaoFaltando: null });
});

test("a ação principal segue a ordem do fluxo", () => {
  for (const a of ACOES_PRINCIPAIS) {
    assert.equal(acoesDisponiveis({ estado: "x", acoes_permitidas: [a] }, com()).principal, a);
  }
});

test("a permissão de cada ação é a do contrato (D4-P): só o OPERADOR inicia, recepção cancela e libera", () => {
  assert.deepEqual(PERMISSAO_DA_ACAO, {
    documentation: "validar_documentacao",
    inspection: "registrar_inspecao",
    "yard-entry": "autorizar_entrada",
    start: "iniciar_operacao",
    interrupt: "interromper",
    cancel: "cancelar",
    finish: "finalizar_operacao",
    release: "liberar_caminhao",
  });
});

test("retomada: AGUARDANDO_RECURSO oferece 'start' e exige a mesma permissão de iniciar", () => {
  const op = { estado: "AGUARDANDO_RECURSO", acoes_permitidas: ["start", "cancel"] as AcaoOperacao[] };
  assert.equal(acoesDisponiveis(op, com("iniciar_operacao")).principalPermitida, true);
  assert.equal(acoesDisponiveis(op, com("interromper", "cancelar", "finalizar_operacao")).principalPermitida, false);
});

describe("habilitação para iniciar (RF03)", () => {
  const iniciar = (tipo: TipoOperacao) => ({ estado: "NO_PATIO", acoes_permitidas: ["start", "cancel"] as AcaoOperacao[], tipo });
  const operador = com("iniciar_operacao", "interromper");

  test("operador sem habilitação para o tipo da operação: falta a habilitação daquele tipo", () => {
    assert.equal(acoesDisponiveis(iniciar("descarga"), operador, []).habilitacaoFaltando, "descarga");
    assert.equal(acoesDisponiveis(iniciar("carga"), operador, ["descarga"]).habilitacaoFaltando, "carga");
  });
  test("habilitado para o tipo: nada falta", () => {
    assert.equal(acoesDisponiveis(iniciar("carga"), operador, ["carga"]).habilitacaoFaltando, null);
    assert.equal(acoesDisponiveis(iniciar("descarga"), operador, ["carga", "descarga"]).habilitacaoFaltando, null);
  });
  test("a habilitação é do tipo da operação: só descarga não inicia carga, mas inicia descarga", () => {
    assert.equal(acoesDisponiveis(iniciar("carga"), operador, ["descarga"]).habilitacaoFaltando, "carga");
    assert.equal(acoesDisponiveis(iniciar("descarga"), operador, ["descarga"]).habilitacaoFaltando, null);
  });
  test("retomada (AGUARDANDO_RECURSO) segue a mesma regra", () => {
    const op = { estado: "AGUARDANDO_RECURSO", acoes_permitidas: ["start"] as AcaoOperacao[], tipo: "carga" as TipoOperacao };
    assert.equal(acoesDisponiveis(op, operador, []).habilitacaoFaltando, "carga");
  });
  test("quem não tem a permissão de iniciar não recebe aviso de habilitação (a mensagem é a de outra função)", () => {
    const r = acoesDisponiveis(iniciar("carga"), com("interromper"), []);
    assert.equal(r.principalPermitida, false);
    assert.equal(r.habilitacaoFaltando, null);
  });
  test("habilitações desconhecidas não bloqueiam: o servidor decide", () => {
    assert.equal(acoesDisponiveis(iniciar("carga"), operador).habilitacaoFaltando, null);
  });
  test("outras ações principais não dependem de habilitação", () => {
    const op = { estado: "EM_OPERACAO", acoes_permitidas: ["finish", "interrupt"] as AcaoOperacao[], tipo: "carga" as TipoOperacao };
    assert.equal(acoesDisponiveis(op, com("finalizar_operacao", "interromper"), []).habilitacaoFaltando, null);
  });
});
