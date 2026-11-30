import assert from "node:assert/strict";
import { describe, test } from "node:test";
import type { BuscaDeMotoristaResposta } from "@/api/contrato";
import {
  BuscaDeMotorista,
  TEXTO_DO_AVISO,
  avisoVigente,
  chaveDoDocumento,
  comNomeDoCadastro,
  nomeAposMudarDocumento,
  nomeConformeCadastro,
  type ResultadoDaBusca,
} from "./motorista-por-documento";

const MARIA = { id: "m-1", nome: "Maria da Silva", documento: "12345678909" };
const achado = (m = MARIA): BuscaDeMotoristaResposta => ({ motorista: m });
const nenhum: BuscaDeMotoristaResposta = { motorista: null };

describe("nomes e avisos", () => {
  test("a chave ignora pontuação, espaços e caixa", () => {
    assert.equal(chaveDoDocumento("123.456.789-09"), "12345678909");
    assert.equal(chaveDoDocumento(" 123 456 789 09 "), "12345678909");
    assert.equal(chaveDoDocumento("ab-12345"), "AB12345");
    assert.equal(chaveDoDocumento(" . - "), "");
  });

  test("campo vazio: o nome do cadastro é preenchido", () => {
    assert.deepEqual(nomeConformeCadastro("", "Maria da Silva"), { nome: "Maria da Silva", aviso: "preenchido" });
    assert.deepEqual(nomeConformeCadastro("   ", "Maria da Silva"), { nome: "Maria da Silva", aviso: "preenchido" });
  });

  test("o nome do banco prevalece sobre o digitado, mesmo diferente", () => {
    assert.deepEqual(nomeConformeCadastro("Maria S.", "Maria da Silva"), { nome: "Maria da Silva", aviso: "atualizado" });
    assert.deepEqual(nomeConformeCadastro("joão", "Maria da Silva"), { nome: "Maria da Silva", aviso: "atualizado" });
  });

  test("nome digitado igual ao do cadastro: só confirma", () => {
    assert.deepEqual(nomeConformeCadastro(" Maria da Silva ", "Maria da Silva"), { nome: "Maria da Silva", aviso: "conforme" });
  });

  test("os textos dos avisos citam o cadastro existente", () => {
    for (const texto of Object.values(TEXTO_DO_AVISO)) assert.match(texto, /cadastro existente/);
    assert.match(TEXTO_DO_AVISO.atualizado, /atualizado/);
  });

  test("o aviso só vale enquanto o nome do campo é o do cadastro", () => {
    const origem = { nome: "Maria da Silva", aviso: "atualizado" as const };
    assert.equal(avisoVigente("Maria da Silva", origem), "atualizado");
    assert.equal(avisoVigente("Maria da Silva Souza", origem), null);
    assert.equal(avisoVigente("Maria da Silva", null), null);
  });

  test("mudar o documento limpa o nome que o sistema escreveu", () => {
    for (const aviso of ["preenchido", "atualizado"] as const) {
      assert.equal(nomeAposMudarDocumento("Maria da Silva", { nome: "Maria da Silva", aviso }), "");
    }
  });

  test("mudar o documento preserva o que a pessoa escreveu", () => {
    const origem = { nome: "Maria da Silva", aviso: "preenchido" as const };
    assert.equal(nomeAposMudarDocumento("Maria S. Silva", origem), "Maria S. Silva"); // editado depois
    assert.equal(nomeAposMudarDocumento("João", null), "João"); // sem consulta
    assert.equal(
      nomeAposMudarDocumento("Maria da Silva", { nome: "Maria da Silva", aviso: "conforme" }),
      "Maria da Silva", // já era o nome dela
    );
  });

  test("aplicar o nome do cadastro não toca em nenhum outro campo (placa, transportadora…)", () => {
    const rascunho = {
      placa: "ABC1D23",
      nome_motorista: "digitado",
      documento_motorista: "123.456.789-09",
      transportadora: "Rota Sul",
      tipo: "carga" as const,
      descricao_carga: "Soja",
      caracteristicas: ["comum" as const],
      documentacao_regular: true,
      exige_inspecao: false,
    };
    const depois = comNomeDoCadastro(rascunho, "Maria da Silva");
    assert.deepEqual({ ...depois, nome_motorista: "digitado" }, rascunho);
    assert.equal(depois.nome_motorista, "Maria da Silva");
    assert.equal(rascunho.nome_motorista, "digitado"); // não muda o original
  });
});

/** Uma consulta pendente que o teste resolve ou rejeita quando quiser. */
function pendente() {
  let resolver!: (r: BuscaDeMotoristaResposta) => void;
  let rejeitar!: (e: unknown) => void;
  const promessa = new Promise<BuscaDeMotoristaResposta>((res, rej) => {
    resolver = res;
    rejeitar = rej;
  });
  return { promessa, resolver, rejeitar };
}

/** Deixa as promessas já resolvidas entregarem seus resultados. */
const assentar = () => new Promise<void>((r) => setImmediate(r));

function montar(respostas: Array<ReturnType<typeof pendente>>, documentoNoCampo?: () => string) {
  const chamadas: Array<{ documento: string; signal: AbortSignal }> = [];
  const concluidos: ResultadoDaBusca[] = [];
  let atual = "";
  const busca = new BuscaDeMotorista(
    (documento, signal) => {
      chamadas.push({ documento, signal });
      const p = respostas[chamadas.length - 1];
      assert.ok(p, "consulta inesperada");
      return p.promessa;
    },
    documentoNoCampo ?? (() => atual),
    (r) => concluidos.push(r),
  );
  return {
    busca,
    chamadas,
    concluidos,
    /** Simula digitar no campo e depois sair dele (a página chama `invalidar` a cada mudança). */
    digitarESair(documento: string) {
      busca.invalidar();
      atual = documento;
      busca.consultar(documento);
    },
    sair(documento: string) {
      busca.consultar(documento);
    },
    definirCampo(documento: string) {
      atual = documento;
    },
  };
}

describe("consulta ao sair do campo", () => {
  test("motorista encontrado: entrega o cadastro, com o documento sem espaços nas pontas", async () => {
    const p = pendente();
    const t = montar([p]);
    t.digitarESair("  123.456.789-09 ");
    assert.equal(t.chamadas.length, 1);
    assert.equal(t.chamadas[0].documento, "123.456.789-09");
    p.resolver(achado());
    await assentar();
    assert.deepEqual(t.concluidos, [{ chave: "12345678909", motorista: MARIA }]);
  });

  test("documento sem cadastro: entrega motorista nulo (o nome segue livre)", async () => {
    const p = pendente();
    const t = montar([p]);
    t.digitarESair("999");
    p.resolver(nenhum);
    await assentar();
    assert.deepEqual(t.concluidos, [{ chave: "999", motorista: null }]);
  });

  test("documento vazio ou só pontuação não faz requisição", () => {
    const t = montar([]);
    for (const d of ["", "   ", " . - / "]) t.digitarESair(d);
    assert.equal(t.chamadas.length, 0);
  });

  test("a mesma consulta não se repete enquanto está em andamento, nem depois de concluída", async () => {
    const p = pendente();
    const t = montar([p]);
    t.digitarESair("123.456.789-09");
    t.sair("12345678909"); // outra grafia do mesmo documento, ainda pendente
    t.sair("123.456.789-09");
    assert.equal(t.chamadas.length, 1);
    p.resolver(achado());
    await assentar();
    t.sair("123.456.789-09"); // já consultado
    assert.equal(t.chamadas.length, 1);
    assert.equal(t.concluidos.length, 1);
  });
});

describe("resultado de consulta antiga", () => {
  test("alterar o documento aborta a consulta e descarta a resposta", async () => {
    const p = pendente();
    const t = montar([p]);
    t.digitarESair("111");
    const { signal } = t.chamadas[0];
    t.busca.invalidar(); // o usuário voltou a editar o documento
    assert.equal(signal.aborted, true);
    p.resolver(achado());
    await assentar();
    assert.deepEqual(t.concluidos, []);
  });

  test("resposta atrasada de um documento não preenche o resultado do documento novo", async () => {
    const antiga = pendente();
    const nova = pendente();
    const t = montar([antiga, nova]);
    t.digitarESair("111");
    t.digitarESair("222"); // muda o documento e consulta de novo
    assert.equal(t.chamadas[0].signal.aborted, true);
    assert.equal(t.chamadas[1].signal.aborted, false);
    nova.resolver(achado({ id: "m-2", nome: "Carlos Lima", documento: "222" }));
    await assentar();
    antiga.resolver(achado({ id: "m-1", nome: "Maria da Silva", documento: "111" })); // chega depois
    await assentar();
    assert.deepEqual(
      t.concluidos.map((r) => [r.chave, r.motorista?.nome]),
      [["222", "Carlos Lima"]],
    );
  });

  test("a resposta da consulta antiga que chega ANTES da nova também não vale", async () => {
    const antiga = pendente();
    const nova = pendente();
    const t = montar([antiga, nova]);
    t.digitarESair("111");
    t.digitarESair("222");
    antiga.resolver(achado());
    await assentar();
    assert.deepEqual(t.concluidos, []);
    nova.resolver(nenhum);
    await assentar();
    assert.deepEqual(t.concluidos, [{ chave: "222", motorista: null }]);
  });

  test("se o campo já não tem o documento consultado, a resposta é descartada", async () => {
    const p = pendente();
    let noCampo = "111";
    const t = montar([p], () => noCampo);
    t.sair("111");
    noCampo = "999"; // mudou sem passar por invalidar
    p.resolver(achado());
    await assentar();
    assert.deepEqual(t.concluidos, []);
  });

  test("a falha de uma consulta obsoleta não derruba a vigente nem repete requisição", async () => {
    const antiga = pendente();
    const nova = pendente();
    const t = montar([antiga, nova]);
    t.digitarESair("111");
    t.digitarESair("222");
    antiga.rejeitar(new Error("abortada"));
    await assentar();
    t.sair("222"); // continua em andamento: sem nova requisição
    assert.equal(t.chamadas.length, 2);
    nova.resolver(achado());
    await assentar();
    assert.equal(t.concluidos.length, 1);
  });
});

describe("falhas", () => {
  test("falha de rede ou de permissão não preenche nada e permite tentar de novo", async () => {
    const falha = pendente();
    const ok = pendente();
    const t = montar([falha, ok]);
    t.digitarESair("111");
    falha.rejeitar(new Error("fetch failed"));
    await assentar();
    assert.deepEqual(t.concluidos, []);
    t.sair("111"); // o usuário sai do campo de novo
    assert.equal(t.chamadas.length, 2);
    ok.resolver(achado());
    await assentar();
    assert.equal(t.concluidos.length, 1);
  });

  test("depois de invalidar, o mesmo documento pode ser consultado de novo", async () => {
    const a = pendente();
    const b = pendente();
    const t = montar([a, b]);
    t.digitarESair("111");
    a.resolver(achado());
    await assentar();
    t.digitarESair("111"); // editou e voltou ao mesmo documento
    assert.equal(t.chamadas.length, 2);
  });
});
