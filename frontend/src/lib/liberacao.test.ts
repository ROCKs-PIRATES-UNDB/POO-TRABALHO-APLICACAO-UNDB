import assert from "node:assert/strict";
import { describe, test } from "node:test";
import type { Ocorrencia } from "@/types/terminal";
import { avisoDeOcorrenciasAbertas, ocorrenciasAbertasNaLiberacao } from "./liberacao";

const oc = (tipo: Ocorrencia["tipo"], estado: Ocorrencia["estado"]) => ({ tipo, estado });

describe("ocorrenciasAbertasNaLiberacao", () => {
  test("só as abertas entram; as resolvidas não", () => {
    const r = ocorrenciasAbertasNaLiberacao([oc("CAMINHAO_COM_PROBLEMA", "ABERTA"), oc("ATRASO", "RESOLVIDA")]);
    assert.deepEqual(r, [oc("CAMINHAO_COM_PROBLEMA", "ABERTA")]);
  });
  test("a ocorrência de cancelamento não conta (o diálogo já informa o cancelamento)", () => {
    assert.deepEqual(ocorrenciasAbertasNaLiberacao([oc("CANCELAMENTO", "ABERTA")]), []);
  });
  test("sem ocorrências, nada a avisar", () => {
    assert.deepEqual(ocorrenciasAbertasNaLiberacao([]), []);
  });
  test("preserva a ordem recebida", () => {
    const a = oc("EQUIPAMENTO_QUEBRADO", "ABERTA");
    const b = oc("ACIDENTE", "ABERTA");
    assert.deepEqual(ocorrenciasAbertasNaLiberacao([a, oc("ATRASO", "RESOLVIDA"), b]), [a, b]);
  });
});

test("o aviso concorda no singular e no plural", () => {
  assert.match(avisoDeOcorrenciasAbertas(1), /1 ocorrência aberta\. Liberar o caminhão não a resolve/);
  assert.match(avisoDeOcorrenciasAbertas(3), /3 ocorrências abertas\. Liberar o caminhão não as resolve/);
});
