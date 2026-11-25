import assert from "node:assert/strict";
import { test } from "node:test";
import type { AcaoOperacao } from "@/api/contrato";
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
  assert.deepEqual(r, { principal: null, principalPermitida: false, podeInterromper: false, podeCancelar: false });
});

test("a ação principal segue a ordem do fluxo", () => {
  for (const a of ACOES_PRINCIPAIS) {
    assert.equal(acoesDisponiveis({ estado: "x", acoes_permitidas: [a] }, com()).principal, a);
  }
});
