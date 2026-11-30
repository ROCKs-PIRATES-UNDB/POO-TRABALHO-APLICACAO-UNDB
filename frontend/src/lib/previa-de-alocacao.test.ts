import assert from "node:assert/strict";
import { describe, mock, test } from "node:test";
import type { PrevisaoResposta } from "@/api";
import {
  INTERVALO_DA_PREVIA_MS,
  LIMITE_DA_CONSULTA_MS,
  PREVIA_INICIAL,
  aplicarConsulta,
  assinaturaDaPrevia,
  chaveExibidaDaPrevia,
  criarPrevia,
  iniciarAtualizacaoPeriodica,
  rotuloDoBotaoIniciar,
  type AmbienteDeVisibilidade,
  type EstadoPrevia,
} from "./previa-de-alocacao";

const area = { area_id: "a1", area_nome: "Pátio A" };
const vaga = (id = "v1", codigo = "V-01") => ({ id, codigo, ...area, area_refrigerada: false });
const doca = (id = "d1", codigo = "D-01") => ({ id, codigo, ...area });
const equip = (id = "e1", nome = "Empilhadeira 1") => ({ id, nome });

const completa = (extra: Partial<PrevisaoResposta> = {}): PrevisaoResposta => ({
  completa: true,
  vaga: vaga(),
  doca: doca(),
  equipamento: equip(),
  faltando: [],
  ...extra,
});
const semDoca = (): PrevisaoResposta => ({ completa: false, vaga: vaga(), doca: null, equipamento: equip(), faltando: ["doca"] });

const MANTER = { manterDadosNaFalha: true };
const SUBSTITUIR = { manterDadosNaFalha: false };
const pronto = (p: PrevisaoResposta, extra: Partial<EstadoPrevia> = {}): EstadoPrevia => ({ ...PREVIA_INICIAL, status: "pronto", dados: p, ...extra });

describe("assinaturaDaPrevia", () => {
  test("ignora o que não muda a alocação: códigos, nomes, áreas e a ordem de 'faltando'", () => {
    const a = assinaturaDaPrevia(completa());
    assert.equal(assinaturaDaPrevia(completa({ doca: doca("d1", "D-01 (renomeada)"), equipamento: equip("e1", "Outro nome") })), a);
    const duas = { ...semDoca(), faltando: ["doca", "equipamento"] };
    assert.equal(assinaturaDaPrevia(duas), assinaturaDaPrevia({ ...duas, faltando: ["equipamento", "doca"] }));
  });

  test("muda com a completude, com qualquer recurso previsto e com o que falta", () => {
    const base = assinaturaDaPrevia(completa());
    assert.notEqual(assinaturaDaPrevia(semDoca()), base);
    assert.notEqual(assinaturaDaPrevia(completa({ doca: doca("d2", "D-02") })), base);
    assert.notEqual(assinaturaDaPrevia(completa({ vaga: vaga("v2") })), base);
    assert.notEqual(assinaturaDaPrevia(completa({ equipamento: equip("e2") })), base);
    assert.notEqual(assinaturaDaPrevia({ ...semDoca(), faltando: ["equipamento"] }), assinaturaDaPrevia(semDoca()));
  });
});

describe("chaveExibidaDaPrevia", () => {
  test("muda com o que a tela mostra (código da vaga e da doca, nome do equipamento)", () => {
    const base = chaveExibidaDaPrevia(completa());
    assert.notEqual(chaveExibidaDaPrevia(completa({ vaga: vaga("v1", "V-01-B") })), base);
    assert.notEqual(chaveExibidaDaPrevia(completa({ doca: doca("d1", "D-01-B") })), base);
    assert.notEqual(chaveExibidaDaPrevia(completa({ equipamento: equip("e1", "Outro nome") })), base);
  });

  test("não muda com o que a tela não mostra (a área)", () => {
    const outraArea = { area_id: "a2", area_nome: "Pátio B" };
    assert.equal(chaveExibidaDaPrevia(completa({ doca: { ...doca(), ...outraArea } })), chaveExibidaDaPrevia(completa()));
  });
});

describe("aplicarConsulta", () => {
  test("a primeira consulta mostra a prévia e não avisa mudança", () => {
    const e = aplicarConsulta(PREVIA_INICIAL, { dados: completa() }, MANTER);
    assert.equal(e.status, "pronto");
    assert.equal(e.mudou, false);
    assert.equal(e.atualizacaoFalhou, false);
  });

  test("resultado igual no que a tela mostra não avisa e devolve o mesmo estado (sem renderizar de novo)", () => {
    const antes = pronto(completa());
    assert.equal(aplicarConsulta(antes, { dados: completa() }, MANTER), antes);
    const outraArea = { area_id: "a2", area_nome: "Pátio B" }; // a área não aparece na tela
    assert.equal(aplicarConsulta(antes, { dados: completa({ doca: { ...doca(), ...outraArea } }) }, MANTER), antes);
  });

  test("código ou nome exibido mudou com a mesma alocação: atualiza a tela, sem aviso de mudança", () => {
    const antes = pronto(completa());
    const depois = aplicarConsulta(
      antes,
      { dados: completa({ doca: doca("d1", "D-01 (renomeada)"), equipamento: equip("e1", "Empilhadeira 1B") }) },
      MANTER,
    );
    assert.notEqual(depois, antes);
    assert.equal(depois.dados?.doca?.codigo, "D-01 (renomeada)");
    assert.equal(depois.dados?.equipamento?.nome, "Empilhadeira 1B");
    assert.equal(depois.mudou, false);
    assert.equal(aplicarConsulta(depois, { dados: depois.dados! }, MANTER), depois); // e estabiliza
  });

  test("metadado atualizado depois de um aviso real não apaga o aviso nem cria outro", () => {
    const comAviso = aplicarConsulta(pronto(completa()), { dados: semDoca() }, MANTER);
    const renomeada = { ...semDoca(), vaga: vaga("v1", "V-01-B") };
    const e = aplicarConsulta(comAviso, { dados: renomeada }, MANTER);
    assert.equal(e.mudou, true);
    assert.equal(e.dados?.vaga?.codigo, "V-01-B");
  });

  test("mudança real de disponibilidade avisa e troca os dados", () => {
    const e = aplicarConsulta(pronto(completa()), { dados: semDoca() }, MANTER);
    assert.equal(e.mudou, true);
    assert.equal(e.dados?.completa, false);
  });

  test("mudança do recurso previsto (outra doca) também avisa", () => {
    const e = aplicarConsulta(pronto(completa()), { dados: completa({ doca: doca("d2", "D-02") }) }, MANTER);
    assert.equal(e.mudou, true);
    assert.equal(e.dados?.doca?.codigo, "D-02");
  });

  test("o aviso permanece se o resultado volta ao anterior (não pisca)", () => {
    const mudou = aplicarConsulta(pronto(completa()), { dados: semDoca() }, MANTER);
    const voltou = aplicarConsulta(mudou, { dados: completa() }, MANTER);
    assert.equal(voltou.mudou, true);
    assert.equal(voltou.dados?.completa, true);
    assert.equal(aplicarConsulta(voltou, { dados: completa() }, MANTER).mudou, true);
  });

  test("falha na releitura mantém a última prévia e não vira 'sem recursos'", () => {
    const e = aplicarConsulta(pronto(completa()), { erro: "rede" }, MANTER);
    assert.equal(e.status, "pronto");
    assert.equal(e.dados?.completa, true);
    assert.equal(e.atualizacaoFalhou, true);
    assert.equal(e.erro, null);
    assert.equal(aplicarConsulta(e, { erro: "rede" }, MANTER), e); // falhas repetidas não re-renderizam
  });

  test("a releitura bem-sucedida limpa o aviso de falha", () => {
    const falhou = aplicarConsulta(pronto(completa()), { erro: "rede" }, MANTER);
    const e = aplicarConsulta(falhou, { dados: completa() }, MANTER);
    assert.equal(e.atualizacaoFalhou, false);
    assert.equal(e.mudou, false);
  });

  test("falha na primeira consulta (sem dados) é erro, com a mensagem", () => {
    const e = aplicarConsulta(PREVIA_INICIAL, { erro: "Não foi possível consultar os recursos." }, MANTER);
    assert.equal(e.status, "erro");
    assert.equal(e.dados, null);
    assert.equal(e.erro, "Não foi possível consultar os recursos.");
  });

  test("sem 'manterDadosNaFalha' (painel) a falha substitui a prévia, como antes", () => {
    const e = aplicarConsulta(pronto(completa()), { erro: "rede" }, SUBSTITUIR);
    assert.equal(e.status, "erro");
    assert.equal(e.dados, null);
  });
});

/** Promise que o teste resolve/rejeita quando quiser, para ordenar respostas fora de ordem. */
function pendente<T>() {
  let resolver!: (v: T) => void;
  let rejeitar!: (e: unknown) => void;
  const promessa = new Promise<T>((res, rej) => {
    resolver = res;
    rejeitar = rej;
  });
  return { promessa, resolver, rejeitar };
}
const turno = () => new Promise<void>((r) => setImmediate(r));

describe("criarPrevia", () => {
  function montar(manterDadosNaFalha = true) {
    const consultas: Array<ReturnType<typeof pendente<PrevisaoResposta>>> = [];
    const sinais: AbortSignal[] = [];
    const estados: EstadoPrevia[] = [];
    const mensagens: unknown[] = [];
    const relogio = { agora: 1_000, avancar(ms: number) { this.agora += ms; } };
    const controle = criarPrevia({
      agora: () => relogio.agora,
      // como o fetch real: abortar rejeita a promessa com AbortError
      consultar: (signal) => {
        const p = pendente<PrevisaoResposta>();
        consultas.push(p);
        sinais.push(signal);
        signal.addEventListener("abort", () => p.rejeitar(new DOMException("Aborted", "AbortError")));
        return p.promessa;
      },
      mensagemDeErro: (x) => {
        mensagens.push(x);
        return "falhou";
      },
      aoMudar: (e) => estados.push(e),
      manterDadosNaFalha,
    });
    return { consultas, sinais, estados, mensagens, controle, relogio };
  }

  test("carrega ao atualizar e entrega o estado pronto", async () => {
    const { consultas, estados, controle } = montar();
    controle.atualizar();
    assert.equal(consultas.length, 1);
    consultas[0].resolver(completa());
    await turno();
    assert.equal(estados.length, 1);
    assert.equal(estados[0].status, "pronto");
  });

  test("descarta resposta atrasada de consulta anterior (substituída depois do limite)", async () => {
    const { consultas, estados, controle, relogio } = montar();
    controle.atualizar(); // 0
    relogio.avancar(LIMITE_DA_CONSULTA_MS);
    controle.atualizar(); // 1 (mais recente)
    consultas[1].resolver(semDoca());
    await turno();
    consultas[0].resolver(completa()); // chega depois, mas é velha
    await turno();
    assert.equal(estados.length, 1);
    assert.equal(estados[0].dados?.completa, false);
  });

  test("falha de consulta antiga não apaga a prévia mais nova", async () => {
    const { consultas, estados, controle, relogio } = montar();
    controle.atualizar();
    relogio.avancar(LIMITE_DA_CONSULTA_MS);
    controle.atualizar();
    consultas[1].resolver(completa());
    await turno();
    consultas[0].rejeitar(new Error("rede"));
    await turno();
    assert.equal(estados.length, 1);
    assert.equal(estados[0].atualizacaoFalhou, false);
  });

  test("falha numa releitura mantém os dados; avisa mudança só na segunda consulta", async () => {
    const { consultas, estados, controle } = montar();
    controle.atualizar();
    consultas[0].resolver(completa());
    await turno();
    controle.atualizar();
    consultas[1].rejeitar(new Error("rede"));
    await turno();
    controle.atualizar();
    consultas[2].resolver(semDoca());
    await turno();
    assert.deepEqual(
      estados.map((e) => [e.status, e.mudou, e.atualizacaoFalhou]),
      [
        ["pronto", false, false],
        ["pronto", false, true],
        ["pronto", true, false],
      ],
    );
    assert.equal(estados[1].dados?.completa, true, "a falha não vira 'sem recursos'");
  });

  test("resposta igual não emite estado novo (sem flicker)", async () => {
    const { consultas, estados, controle } = montar();
    controle.atualizar();
    consultas[0].resolver(completa());
    await turno();
    controle.atualizar();
    consultas[1].resolver(completa());
    await turno();
    assert.equal(estados.length, 1);
  });

  test("com uma consulta pendente, novas chamadas não geram outra requisição", async () => {
    const { consultas, estados, controle } = montar();
    controle.atualizar();
    controle.atualizar();
    controle.atualizar();
    assert.equal(consultas.length, 1);
    consultas[0].resolver(completa());
    await turno();
    assert.equal(estados.length, 1);
  });

  test("terminada a consulta, a próxima é liberada", async () => {
    const { consultas, controle } = montar();
    controle.atualizar();
    consultas[0].resolver(completa());
    await turno();
    controle.atualizar();
    assert.equal(consultas.length, 2);
  });

  test("terminada com falha, a próxima também é liberada (o polling não fica bloqueado)", async () => {
    const { consultas, estados, controle } = montar();
    controle.atualizar();
    consultas[0].rejeitar(new Error("rede"));
    await turno();
    assert.equal(estados[0].status, "erro");
    controle.atualizar();
    assert.equal(consultas.length, 2);
    consultas[1].resolver(completa());
    await turno();
    assert.equal(estados[1].status, "pronto");
  });

  test("consulta sem resposta por mais que o limite não bloqueia para sempre; a antiga é descartada", async () => {
    const { consultas, estados, controle, relogio } = montar();
    controle.atualizar();
    relogio.avancar(LIMITE_DA_CONSULTA_MS - 1);
    controle.atualizar();
    assert.equal(consultas.length, 1, "ainda dentro do limite");
    relogio.avancar(1);
    controle.atualizar();
    assert.equal(consultas.length, 2, "passou do limite: libera outra");
    controle.atualizar();
    assert.equal(consultas.length, 2, "e a nova volta a bloquear as seguintes");
    consultas[1].resolver(semDoca());
    await turno();
    consultas[0].resolver(completa()); // a travada responde tarde
    await turno();
    assert.equal(estados.length, 1);
    assert.equal(estados[0].dados?.completa, false);
  });

  test("a resposta de uma consulta substituída não libera a vigente", async () => {
    const { consultas, controle, relogio } = montar();
    controle.atualizar();
    relogio.avancar(LIMITE_DA_CONSULTA_MS);
    controle.atualizar(); // 1 vigente
    consultas[0].resolver(completa()); // velha responde, descartada
    await turno();
    controle.atualizar();
    assert.equal(consultas.length, 2, "a vigente ainda está pendente");
  });

  test("atualização de metadado exibido emite novo estado sem aviso de mudança", async () => {
    const { consultas, estados, controle } = montar();
    controle.atualizar();
    consultas[0].resolver(completa());
    await turno();
    controle.atualizar();
    consultas[1].resolver(completa({ doca: doca("d1", "D-01 (renomeada)") }));
    await turno();
    assert.equal(estados.length, 2);
    assert.equal(estados[1].dados?.doca?.codigo, "D-01 (renomeada)");
    assert.equal(estados[1].mudou, false);
  });

  test("consulta substituída pela válvula é abortada; a substituta segue normal", async () => {
    const { consultas, sinais, estados, controle, relogio } = montar();
    controle.atualizar();
    relogio.avancar(LIMITE_DA_CONSULTA_MS - 1);
    controle.atualizar(); // dentro do limite: não inicia nem aborta nada
    assert.equal(sinais.length, 1);
    assert.equal(sinais[0].aborted, false);
    relogio.avancar(1);
    controle.atualizar(); // vence a válvula
    assert.equal(sinais.length, 2);
    assert.equal(sinais[0].aborted, true, "a antiga foi abortada");
    assert.equal(sinais[1].aborted, false, "a nova não");
    await turno(); // a rejeição por abort da antiga chega
    consultas[1].resolver(completa());
    await turno();
    assert.equal(estados.length, 1);
    assert.equal(estados[0].status, "pronto");
    assert.equal(estados[0].dados?.completa, true);
  });

  test("a rejeição por abort da consulta antiga não vira erro, não altera dados nem libera a trava da nova", async () => {
    const { consultas, sinais, estados, mensagens, controle, relogio } = montar();
    controle.atualizar();
    consultas[0].resolver(completa());
    await turno();
    relogio.avancar(60_000);
    controle.atualizar(); // 1 pendente
    relogio.avancar(LIMITE_DA_CONSULTA_MS);
    controle.atualizar(); // 2 substitui 1 (aborta)
    assert.equal(sinais[1].aborted, true);
    await turno(); // AbortError de 1 chega
    assert.equal(estados.length, 1, "nenhum estado novo (nem erro nem atualizacaoFalhou)");
    assert.equal(estados[0].atualizacaoFalhou, false);
    assert.deepEqual(mensagens, [], "abort não passa por mensagemDeErro");
    controle.atualizar();
    assert.equal(consultas.length, 3, "a trava continua com a consulta 2: nada novo");
    consultas[2].resolver(semDoca());
    await turno();
    assert.equal(estados[1].dados?.completa, false);
    controle.atualizar();
    assert.equal(consultas.length, 4, "respondida a 2, a trava é liberada");
  });

  test("invalidar aborta a consulta pendente e nada vira estado nem erro", async () => {
    const { consultas, sinais, estados, mensagens, controle } = montar();
    controle.atualizar();
    controle.invalidar();
    assert.equal(sinais[0].aborted, true);
    await turno();
    consultas[0].resolver(completa()); // tarde demais
    await turno();
    assert.equal(estados.length, 0);
    assert.deepEqual(mensagens, []);
    controle.atualizar();
    assert.equal(sinais.length, 1, "e não consulta mais");
  });

  test("invalidar sem consulta pendente é seguro (nada a abortar)", () => {
    const { sinais, controle } = montar();
    assert.doesNotThrow(() => controle.invalidar());
    assert.equal(sinais.length, 0);
  });

  test("consulta já respondida não é abortada pela seguinte; uma falha real continua sendo erro", async () => {
    const { consultas, sinais, estados, mensagens, controle } = montar();
    controle.atualizar();
    consultas[0].resolver(completa());
    await turno();
    controle.atualizar();
    assert.equal(sinais[0].aborted, false, "só se aborta o que está sendo substituído (o abort numa já respondida seria no-op)");
    consultas[1].rejeitar(new Error("rede"));
    await turno();
    assert.equal(mensagens.length, 1);
    assert.equal(estados[1].atualizacaoFalhou, true);
  });

  test("depois de invalidar (diálogo fechado) respostas pendentes são ignoradas e não há novas consultas", async () => {
    const { consultas, estados, controle } = montar();
    controle.atualizar();
    controle.invalidar();
    consultas[0].resolver(completa());
    await turno();
    controle.atualizar();
    assert.equal(estados.length, 0);
    assert.equal(consultas.length, 1);
  });
});

describe("iniciarAtualizacaoPeriodica", () => {
  function ambienteFalso(visivelInicial = true) {
    let visivel = visivelInicial;
    const ouvintes = new Set<() => void>();
    const ambiente: AmbienteDeVisibilidade = {
      visivel: () => visivel,
      aoMudarVisibilidade: (cb) => {
        ouvintes.add(cb);
        return () => ouvintes.delete(cb);
      },
    };
    return {
      ambiente,
      ouvintes,
      mudar(v: boolean) {
        visivel = v;
        [...ouvintes].forEach((o) => o());
      },
    };
  }

  test("o intervalo padrão é de 10 s (o polling global do terminal continua de 30 s)", () => {
    assert.equal(INTERVALO_DA_PREVIA_MS, 10_000);
  });

  test("atualiza a cada intervalo com a aba visível e para ao fechar o diálogo", (t) => {
    t.mock.timers.enable({ apis: ["setInterval"] });
    const { ambiente, ouvintes } = ambienteFalso();
    const atualizar = mock.fn();
    const parar = iniciarAtualizacaoPeriodica(atualizar, ambiente);
    assert.equal(atualizar.mock.callCount(), 0, "a consulta inicial é de quem abre o diálogo, não do intervalo");
    t.mock.timers.tick(9_999);
    assert.equal(atualizar.mock.callCount(), 0);
    t.mock.timers.tick(1);
    assert.equal(atualizar.mock.callCount(), 1);
    t.mock.timers.tick(20_000);
    assert.equal(atualizar.mock.callCount(), 3);
    parar();
    assert.equal(ouvintes.size, 0, "o ouvinte de visibilidade é removido");
    t.mock.timers.tick(60_000);
    assert.equal(atualizar.mock.callCount(), 3, "sem consultas depois de parar");
  });

  test("pausa com a aba oculta e atualiza na hora quando ela volta", (t) => {
    t.mock.timers.enable({ apis: ["setInterval"] });
    const amb = ambienteFalso();
    const atualizar = mock.fn();
    iniciarAtualizacaoPeriodica(atualizar, amb.ambiente);
    amb.mudar(false); // ocultar não consulta
    assert.equal(atualizar.mock.callCount(), 0);
    t.mock.timers.tick(60_000); // aba oculta: nenhum tick consulta
    assert.equal(atualizar.mock.callCount(), 0);
    amb.mudar(true); // voltou: consulta imediata
    assert.equal(atualizar.mock.callCount(), 1);
    t.mock.timers.tick(10_000);
    assert.equal(atualizar.mock.callCount(), 2);
  });

  test("intervalo configurável", (t) => {
    t.mock.timers.enable({ apis: ["setInterval"] });
    const atualizar = mock.fn();
    iniciarAtualizacaoPeriodica(atualizar, ambienteFalso().ambiente, 1_000);
    t.mock.timers.tick(3_000);
    assert.equal(atualizar.mock.callCount(), 3);
  });
  test("com a consulta pendente, o tick e o retorno à aba não acumulam requisições; depois de responder, voltam a consultar", async (t) => {
    t.mock.timers.enable({ apis: ["setInterval"] });
    const amb = ambienteFalso();
    const consultas: Array<ReturnType<typeof pendente<PrevisaoResposta>>> = [];
    const controle = criarPrevia({
      consultar: () => {
        const p = pendente<PrevisaoResposta>();
        consultas.push(p);
        return p.promessa;
      },
      mensagemDeErro: () => "falhou",
      aoMudar: () => {},
      manterDadosNaFalha: true,
    });
    controle.atualizar(); // consulta inicial ao abrir o diálogo
    iniciarAtualizacaoPeriodica(controle.atualizar, amb.ambiente);
    t.mock.timers.tick(10_000); // tick com a inicial ainda pendente
    amb.mudar(false);
    amb.mudar(true); // retorno à aba com a consulta pendente
    t.mock.timers.tick(10_000);
    assert.equal(consultas.length, 1, "nenhuma consulta concorrente");
    consultas[0].rejeitar(new Error("rede")); // termina (com falha)
    await turno();
    amb.mudar(false);
    amb.mudar(true); // retorno à aba, agora livre: consulta na hora
    assert.equal(consultas.length, 2);
    t.mock.timers.tick(10_000); // tick com a nova pendente: nada
    assert.equal(consultas.length, 2);
    consultas[1].resolver(completa());
    await turno();
    t.mock.timers.tick(10_000);
    assert.equal(consultas.length, 3, "o intervalo de 10 s segue funcionando");
  });
});

describe("rotuloDoBotaoIniciar", () => {
  const comDados = (p: PrevisaoResposta, extra: Partial<EstadoPrevia> = {}) => pronto(p, extra);
  const erroInicial: EstadoPrevia = { ...PREVIA_INICIAL, status: "erro", erro: "Não foi possível consultar os recursos." };

  test("prévia completa: Iniciar ou Retomar operação", () => {
    assert.equal(rotuloDoBotaoIniciar(comDados(completa()), false), "Iniciar operação");
    assert.equal(rotuloDoBotaoIniciar(comDados(completa()), true), "Retomar operação");
  });

  test("prévia realmente incompleta: Aguardar recursos", () => {
    assert.equal(rotuloDoBotaoIniciar(comDados(semDoca()), false), "Aguardar recursos");
    assert.equal(rotuloDoBotaoIniciar(comDados(semDoca()), true), "Aguardar recursos");
  });

  test("primeira consulta falhou (sem dados): Tentar iniciar, sem afirmar disponibilidade", () => {
    assert.equal(rotuloDoBotaoIniciar(erroInicial, false), "Tentar iniciar");
    assert.equal(rotuloDoBotaoIniciar(erroInicial, true), "Tentar iniciar");
  });

  test("carregando: rótulo neutro (o botão fica desabilitado)", () => {
    assert.equal(rotuloDoBotaoIniciar(PREVIA_INICIAL, false), "Iniciar operação");
    assert.equal(rotuloDoBotaoIniciar(PREVIA_INICIAL, true), "Retomar operação");
  });

  test("falha numa releitura com prévia válida: o botão não muda", () => {
    const completaOk = comDados(completa());
    const falhou = aplicarConsulta(completaOk, { erro: "rede" }, MANTER);
    assert.equal(rotuloDoBotaoIniciar(falhou, false), rotuloDoBotaoIniciar(completaOk, false));
    const incompleta = comDados(semDoca());
    assert.equal(rotuloDoBotaoIniciar(aplicarConsulta(incompleta, { erro: "rede" }, MANTER), false), "Aguardar recursos");
  });

  test("falha numa releitura nunca troca o botão por 'Aguardar recursos' nem por 'Tentar iniciar'", () => {
    const falhou = aplicarConsulta(comDados(completa()), { erro: "rede" }, MANTER);
    assert.equal(falhou.status, "pronto");
    assert.notEqual(rotuloDoBotaoIniciar(falhou, false), "Aguardar recursos");
    assert.notEqual(rotuloDoBotaoIniciar(falhou, false), "Tentar iniciar");
  });
});
