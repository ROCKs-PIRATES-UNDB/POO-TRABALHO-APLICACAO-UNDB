/**
 * Teste de integração REAL: usa a camada de API do Front-end (cliente, serviços, ações, adaptadores)
 * contra o servidor FastAPI + PostgreSQL. Nada é simulado.
 *
 * Pré-requisitos (ver docs/integracao-api.md, "Como rodar a integração"):
 *   - servidor no ar em NEXT_PUBLIC_API_URL (padrão http://localhost:8000/api/v1);
 *   - banco migrado, recursos de demonstração carregados (`carregar-recursos-demonstracao`);
 *   - um administrador: TESTE_ADMIN_LOGIN / TESTE_ADMIN_SENHA.
 * O teste cria os próprios funcionários (logins únicos por execução) e as próprias operações.
 */
import assert from "node:assert/strict";
import { after, before, describe, test } from "node:test";
import { authApi, funcionariosApi, gestaoApi, motoristasApi, operacoesApi, recursosApi } from "@/api";
import type { FuncaoFuncionario, OperacaoResposta, UsuarioResposta } from "@/api";
import { adaptarOpcoesDeEntrada } from "@/api/adaptadores";
import { ErroApi } from "@/api/erros";
import { lerPendenciasFinalizadas } from "@/lib/pendencias-finalizadas";
import { guardarSessao, lerSessao, limparSessao, reiniciarSessaoParaTestes } from "@/api/sessao";
import { PERMISSAO_DA_ACAO, PERMISSOES, acoesDisponiveis, type Permissao } from "@/auth/permissoes";
import { executar } from "@/store/acoes";
import { carregarRespostas } from "@/store/carregar-terminal";
import { montarTerminal } from "@/store/terminal-modelo";
import { instalarJanela } from "../src/testes/ambiente";

const ADMIN_LOGIN = process.env.TESTE_ADMIN_LOGIN ?? "admin";
const ADMIN_SENHA = process.env.TESTE_ADMIN_SENHA ?? "SenhaAdmin#2026!";
const SENHA = "Senha-Integracao-2026!";
const sufixo = Date.now().toString(36);

const usuarios = new Map<string, { token: string; expiraEm: string; usuario: UsuarioResposta }>();

async function entrarComo(chave: string, login: string, senha: string) {
  limparSessao();
  const s = await authApi.entrar({ login, senha });
  const sessao = { token: s.access_token, expiraEm: s.expires_at };
  usuarios.set(chave, { ...sessao, usuario: s.usuario });
  guardarSessao(sessao);
  return s.usuario;
}

/** Passa a agir como o usuário já autenticado. */
function como(chave: string) {
  const u = usuarios.get(chave);
  assert.ok(u, `usuário ${chave} não autenticado`);
  guardarSessao({ token: u.token, expiraEm: u.expiraEm });
  return u.usuario;
}

const falhaCom = (status: number) => (e: unknown) => {
  assert.ok(e instanceof ErroApi, `esperava ErroApi, veio ${String(e)}`);
  assert.equal(e.status, status, e.message);
  return true;
};

let seq = 0;
const placa = () => `T${sufixo.slice(-3).toUpperCase()}${String(++seq).padStart(3, "0")}`.slice(0, 8).toUpperCase();

const chegada = (extra: Partial<Parameters<typeof operacoesApi.registrarChegada>[0]> = {}) =>
  operacoesApi.registrarChegada({
    placa: placa(),
    transportadora: `Transp ${sufixo}`,
    motorista: { nome: "Motorista Teste", documento: `D${sufixo}${seq}` },
    tipo: "descarga",
    descricao_carga: "Paletes de teste",
    caracteristicas: ["comum"],
    documentacao_regular: true,
    exige_inspecao: false,
    ...extra,
  });

/** Leva uma operação nova até NO_PATIO (recepção → inspeção → entrada). */
async function ateNoPatio(extra: Parameters<typeof chegada>[0] = {}): Promise<OperacaoResposta> {
  como("recepcao");
  let op: OperacaoResposta = await chegada(extra);
  if (op.estado === "AGUARDANDO_INSPECAO") {
    como("inspetor");
    op = await operacoesApi.registrarInspecao(op.id, { resultado: "Sem avarias", aprovado: true });
  }
  como("recepcao");
  const livre = (await recursosApi.listarRecursos()).vagas.find((v) => v.estado === "LIVRE");
  assert.ok(livre, "o ambiente precisa de ao menos uma vaga livre");
  return operacoesApi.autorizarEntrada(op.id, { vaga_id: livre.id });
}

describe("integração Front ↔ API real", () => {
  before(async () => {
    instalarJanela();
    reiniciarSessaoParaTestes();
    await entrarComo("admin", ADMIN_LOGIN, ADMIN_SENHA);
    const criar = async (chave: string, funcao: FuncaoFuncionario, habilitacoes: ("carga" | "descarga")[] = []) => {
      como("admin");
      const login = `${chave}.${sufixo}`;
      await funcionariosApi.criarFuncionario({ nome: `Teste ${chave}`, funcao, habilitacoes, login, senha_inicial: SENHA });
      await entrarComo(chave, login, SENHA);
    };
    await criar("recepcao", "RECEPCAO");
    await criar("inspetor", "INSPETOR");
    await criar("operador", "OPERADOR", ["carga", "descarga"]);
    await criar("sem-habilitacao", "OPERADOR");
    await criar("supervisor", "SUPERVISOR");
  });
  after(() => limparSessao());

  describe("autenticação e sessão", () => {
    test("login inválido: 401 com mensagem única e nenhuma sessão criada", async () => {
      limparSessao();
      await assert.rejects(authApi.entrar({ login: `recepcao.${sufixo}`, senha: "errada-errada-1" }), falhaCom(401));
      await assert.rejects(authApi.entrar({ login: "nao.existe.zzz", senha: "errada-errada-1" }), falhaCom(401));
      assert.equal(lerSessao(), null);
    });

    test("/auth/me devolve só permissões que o Front conhece, e coincide com o login", () => {
      for (const [chave, { usuario }] of usuarios) {
        for (const p of usuario.permissoes) assert.ok((PERMISSOES as readonly string[]).includes(p), `${chave}: permissão desconhecida ${p}`);
      }
    });

    test("restaura a sessão: /auth/me com o token guardado", async () => {
      const u = como("recepcao");
      const me = await authApi.usuarioAtual();
      assert.equal(me.id, u.id);
      assert.deepEqual(me.permissoes, u.permissoes);
    });

    test("token inválido: 401 e a sessão é descartada", async () => {
      guardarSessao({ token: "token.invalido.zzz", expiraEm: new Date(Date.now() + 60_000).toISOString() });
      await assert.rejects(authApi.usuarioAtual(), falhaCom(401));
      assert.equal(lerSessao(), null);
    });

    test("troca de senha devolve sessão nova; o token antigo morre; senha atual errada é 422", async () => {
      como("admin");
      await funcionariosApi.criarFuncionario({ nome: "Trocador", funcao: "RECEPCAO", habilitacoes: [], login: `trocador.${sufixo}`, senha_inicial: SENHA });
      await entrarComo("trocador", `trocador.${sufixo}`, SENHA);
      const antigo = usuarios.get("trocador")!;
      await assert.rejects(authApi.trocarSenha({ senha_atual: "errada-errada-1", nova_senha: "Outra-Senha-2026!!" }), falhaCom(422));
      assert.ok(lerSessao(), "422 não derruba a sessão");
      const nova = await authApi.trocarSenha({ senha_atual: SENHA, nova_senha: "Outra-Senha-2026!!" });
      guardarSessao({ token: nova.access_token, expiraEm: nova.expires_at });
      await authApi.usuarioAtual();
      guardarSessao({ token: antigo.token, expiraEm: antigo.expiraEm });
      await assert.rejects(authApi.usuarioAtual(), falhaCom(401));
      // devolve a senha original para os demais testes
      await entrarComo("trocador", `trocador.${sufixo}`, "Outra-Senha-2026!!");
      await authApi.trocarSenha({ senha_atual: "Outra-Senha-2026!!", nova_senha: SENHA });
      limparSessao();
    });

    test("funcionário desativado perde o acesso (401 no login e na sessão aberta)", async () => {
      como("admin");
      const f = await funcionariosApi.criarFuncionario({ nome: "Temporário", funcao: "RECEPCAO", habilitacoes: [], login: `temp.${sufixo}`, senha_inicial: SENHA });
      await entrarComo("temp", `temp.${sufixo}`, SENHA);
      como("admin");
      await funcionariosApi.atualizarFuncionario(f.id, { ativo: false });
      await assert.rejects(authApi.entrar({ login: `temp.${sufixo}`, senha: SENHA }), falhaCom(401));
      como("temp");
      await assert.rejects(authApi.usuarioAtual(), (e: unknown) => e instanceof ErroApi && (e.status === 401 || e.status === 403));
    });
  });

  describe("permissões por função (o que a UI mostra vs. o que o servidor aceita)", () => {
    const op = { estado: "NO_PATIO", acoes_permitidas: ["start", "interrupt", "cancel"] as OperacaoResposta["acoes_permitidas"] };
    const pode = (chave: string) => {
      const set = new Set(usuarios.get(chave)!.usuario.permissoes);
      return (p: Permissao) => set.has(p);
    };

    test("só o OPERADOR vê 'Iniciar'; supervisão e recepção não", () => {
      assert.equal(acoesDisponiveis(op, pode("operador")).principalPermitida, true);
      for (const chave of ["supervisor", "recepcao", "inspetor", "admin"]) {
        assert.equal(acoesDisponiveis(op, pode(chave)).principalPermitida, false, chave);
      }
    });

    test("cancelar: recepção e supervisão sim, operador não", () => {
      assert.equal(acoesDisponiveis(op, pode("recepcao")).podeCancelar, true);
      assert.equal(acoesDisponiveis(op, pode("supervisor")).podeCancelar, true);
      assert.equal(acoesDisponiveis(op, pode("operador")).podeCancelar, false);
    });

    test("a UI e o servidor concordam: sem permissão → 403 no servidor", async () => {
      const noPatio = await ateNoPatio();
      for (const chave of ["supervisor", "recepcao", "inspetor", "admin"]) {
        como(chave);
        await assert.rejects(operacoesApi.iniciarOperacao(noPatio.id), falhaCom(403));
        await assert.rejects(operacoesApi.preverAlocacao(noPatio.id), falhaCom(403));
      }
      como("operador");
      const depois = await operacoesApi.consultarOperacao(noPatio.id);
      assert.equal(depois.estado, "NO_PATIO", "operação inalterada após os 403");
      await operacoesApi.cancelarOperacao(noPatio.id, { motivo: "limpeza do teste" }).catch(() => undefined);
    });

    test("matriz completa: para cada função e ação, 'a UI oferece' coincide com 'o servidor não responde 403'", async () => {
      // Operação já FINALIZADA: quem tem permissão recebe 409 (estado), quem não tem recebe 403, e nada muda.
      como("recepcao");
      const op0 = await chegada();
      await operacoesApi.cancelarOperacao(op0.id, { motivo: "matriz de permissões" });
      const final = await operacoesApi.liberarCaminhao(op0.id);
      assert.equal(final.estado, "FINALIZADO");
      const chamadas: Record<string, (id: string) => Promise<unknown>> = {
        documentation: (id) => operacoesApi.validarDocumentacao(id, { regular: true }),
        inspection: (id) => operacoesApi.registrarInspecao(id, { resultado: "x", aprovado: true }),
        "yard-entry": (id) => operacoesApi.autorizarEntrada(id, { vaga_id: "00000000-0000-0000-0000-000000000000" }),
        start: (id) => operacoesApi.iniciarOperacao(id),
        interrupt: (id) => operacoesApi.interromperOperacao(id, { descricao: "x" }),
        cancel: (id) => operacoesApi.cancelarOperacao(id, { motivo: "x" }),
        finish: (id) => operacoesApi.finalizarOperacao(id),
        release: (id) => operacoesApi.liberarCaminhao(id),
      };
      const divergencias: string[] = [];
      for (const chave of ["recepcao", "inspetor", "operador", "supervisor", "admin"]) {
        const permitidas = pode(chave);
        for (const [acao, chamar] of Object.entries(chamadas)) {
          como(chave);
          const esperadoPelaUI = permitidas(PERMISSAO_DA_ACAO[acao as keyof typeof PERMISSAO_DA_ACAO]);
          const status = await chamar(final.id).then(() => 200, (e: unknown) => (e instanceof ErroApi ? e.status : -1));
          const servidorNegou = status === 403;
          if (servidorNegou === esperadoPelaUI) divergencias.push(`${chave}/${acao}: UI ${esperadoPelaUI ? "oferece" : "esconde"}, servidor ${status}`);
        }
      }
      assert.deepEqual(divergencias, []);
      como("recepcao");
      assert.equal((await operacoesApi.consultarOperacao(final.id)).estado, "FINALIZADO", "nada mudou");
    });

    test("manutenção e interdição: supervisão sim; recepção 403", async () => {
      como("recepcao");
      const r = await recursosApi.listarRecursos();
      await assert.rejects(recursosApi.alterarManutencao("equipment", r.equipamentos[0].id, true), falhaCom(403));
      await assert.rejects(recursosApi.alterarInterdicao(r.areas[0].id, { interditada: true, motivo: "x" }), falhaCom(403));
      como("recepcao");
      await assert.rejects(funcionariosApi.listarFuncionarios(), falhaCom(403));
    });

    test("operador sem habilitação para o tipo recebe 409 (regra), não 403", async () => {
      const noPatio = await ateNoPatio();
      como("sem-habilitacao");
      await assert.rejects(operacoesApi.iniciarOperacao(noPatio.id), falhaCom(409));
      como("supervisor");
      await operacoesApi.cancelarOperacao(noPatio.id, { motivo: "limpeza do teste" });
    });
  });

  describe("fluxo operacional completo", () => {
    let id = "";

    test("chegada com documentação regular e inspeção obrigatória → aguarda inspeção", async () => {
      como("recepcao");
      const c = await chegada({ placa: "tst-1a23".replace("tst", `x${sufixo.slice(-2)}`).slice(0, 8), exige_inspecao: true });
      assert.equal(c.estado, "AGUARDANDO_INSPECAO");
      assert.equal(c.caminhao.placa, c.caminhao.placa.toUpperCase());
      assert.doesNotMatch(c.caminhao.placa, /[-_. ]/);
      id = c.id;
      assert.ok(c.acoes_permitidas.includes("inspection"));
    });

    test("inspeção reprovada mantém a etapa e fica registrada (D1); aprovada libera a entrada", async () => {
      como("inspetor");
      let op = await operacoesApi.registrarInspecao(id, { resultado: "Lacre rompido", aprovado: false });
      assert.equal(op.estado, "AGUARDANDO_INSPECAO");
      assert.equal(op.inspecoes.length, 1);
      assert.equal(op.inspecoes[0].aprovado, false);
      op = await operacoesApi.registrarInspecao(id, { resultado: "Reinspeção ok", aprovado: true });
      assert.equal(op.estado, "AGUARDANDO_ENTRADA");
      assert.equal(op.inspecoes[0].responsavel_id, usuarios.get("inspetor")!.usuario.id);
    });

    test("recepção não registra inspeção (403)", async () => {
      como("recepcao");
      await assert.rejects(operacoesApi.registrarInspecao(id, { resultado: "x", aprovado: true }), falhaCom(403));
    });

    test("entrada no pátio em vaga inexistente/ocupada é recusada com mensagem; com vaga livre vai a NO_PATIO", async () => {
      como("recepcao");
      await assert.rejects(operacoesApi.autorizarEntrada(id, { vaga_id: "00000000-0000-4000-8000-000000000000" }), (e: unknown) => e instanceof ErroApi && [404, 409, 422].includes(e.status));
      const livre = (await recursosApi.listarRecursos()).vagas.find((v) => v.estado === "LIVRE");
      assert.ok(livre);
      const op = await operacoesApi.autorizarEntrada(id, { vaga_id: livre.id });
      assert.equal(op.estado, "NO_PATIO");
      assert.equal(op.vaga?.id, livre.id);
    });

    test("operador: prévia e início alocam vaga, doca e equipamento (EM_OPERACAO)", async () => {
      como("operador");
      const previa = await operacoesApi.preverAlocacao(id);
      assert.equal(previa.completa, true);
      const r = await executar({ tipo: "start", operacaoId: id });
      assert.equal(r.iniciada, true);
      const op = await operacoesApi.consultarOperacao(id);
      assert.equal(op.estado, "EM_OPERACAO");
      assert.ok(op.doca && op.equipamento && op.vaga);
      assert.ok(op.iniciada_em);
      assert.ok(op.acoes_permitidas.includes("finish"));
      assert.ok(!op.acoes_permitidas.includes("cancel"), "cancelar em execução não é oferecido");
    });

    test("cancelar durante a execução é 409 (interromper antes)", async () => {
      como("supervisor");
      await assert.rejects(operacoesApi.cancelarOperacao(id, { motivo: "x" }), falhaCom(409));
    });

    test("interromper com equipamento quebrado: volta a aguardar recurso e abre ocorrência", async () => {
      como("operador");
      const op = await operacoesApi.interromperOperacao(id, { descricao: "Equipamento parou", equipamento_quebrado: true, severidade: "alta", impacto: "recurso" });
      assert.equal(op.estado, "AGUARDANDO_RECURSO");
      const aberta = op.ocorrencias.find((o) => o.estado === "ABERTA" && o.tipo === "EQUIPAMENTO_QUEBRADO");
      assert.ok(aberta, "ocorrência EQUIPAMENTO_QUEBRADO aberta");
      assert.equal(op.doca, null);
      assert.ok(op.vaga, "a vaga é mantida");
      assert.ok(op.iniciada_em, "iniciada_em permanece (é assim que o Front reconhece retomada)");
    });

    test("resolver ocorrência e tirar o equipamento de manutenção: só supervisão", async () => {
      como("operador");
      const op0 = await operacoesApi.consultarOperacao(id);
      const aberta = op0.ocorrencias.find((o) => o.estado === "ABERTA")!;
      await assert.rejects(operacoesApi.resolverOcorrencia(id, aberta.id), falhaCom(403));
      como("supervisor");
      const op = await operacoesApi.resolverOcorrencia(id, aberta.id);
      assert.equal(op.ocorrencias.find((o) => o.id === aberta.id)?.estado, "RESOLVIDA");
      assert.equal(op.ocorrencias.find((o) => o.id === aberta.id)?.resolvida_por, usuarios.get("supervisor")!.usuario.id);
      if (aberta.recurso_id && aberta.recurso_tipo === "equipment") {
        const rec = await recursosApi.alterarManutencao("equipment", aberta.recurso_id, false);
        assert.equal(rec.equipamentos.find((e) => e.id === aberta.recurso_id)?.estado, "DISPONIVEL");
      }
    });

    test("retomar passa de novo pela alocação (retomada=true)", async () => {
      como("operador");
      const r = await operacoesApi.iniciarOperacao(id);
      assert.equal(r.retomada, true);
      assert.equal(r.iniciada, true);
      assert.equal(r.estado, "EM_OPERACAO");
    });

    test("E6.2 · registra uma ocorrência durante a operação (EM_OPERACAO)", async () => {
      como("recepcao");
      const op = await executar({ tipo: "occurrence", operacaoId: id, ocorrencia: { tipo: "CAMINHAO_COM_PROBLEMA", descricao: `Lacre solto ${sufixo}`, severidade: "media", impacto: "outro" } });
      assert.match(op.mensagem, /Ocorrência registrada/);
      assert.equal((await operacoesApi.consultarOperacao(id)).estado, "EM_OPERACAO");
    });

    test("finalizar leva a AGUARDANDO_LIBERACAO e devolve os recursos; liberar finaliza", async () => {
      como("operador");
      const op = await operacoesApi.finalizarOperacao(id);
      assert.equal(op.estado, "AGUARDANDO_LIBERACAO");
      assert.equal(op.doca, null);
      assert.equal(op.equipamento, null);
      como("operador");
      await assert.rejects(operacoesApi.liberarCaminhao(id), falhaCom(403));
      como("recepcao");
      const final = await operacoesApi.liberarCaminhao(id);
      assert.equal(final.estado, "FINALIZADO");
      assert.ok(final.finalizada_em);
    });

    let pendenciasAntes = 0;

    test("Painel · indicador de pendências finalizadas: conta só ocorrências ABERTAS de operações FINALIZADAS (qualquer perfil)", async () => {
      for (const chave of ["recepcao", "inspetor", "operador", "supervisor"]) {
        como(chave);
        const p = await lerPendenciasFinalizadas((c) => gestaoApi.listarOcorrencias(c));
        assert.equal(p.situacao, "ok", `${chave} consegue ler o indicador`);
        if (p.situacao !== "ok") return;
        assert.ok(p.quantidade >= 1, "a ocorrência da operação finalizada está contada");
        const abertas = await gestaoApi.listarOcorrencias({ estado: "ABERTA", limite: 500 });
        const manual = abertas.itens.filter((i) => i.operacao.estado === "FINALIZADO").length;
        assert.equal(p.quantidade, manual, "conta ocorrências, e só as de operações finalizadas");
        assert.ok(p.quantidade <= abertas.abertas);
        pendenciasAntes = p.quantidade;
      }
    });

    test("E6.2 · gestão global: a ocorrência da operação FINALIZADA é consultada, resolvida e continua registrada", async () => {
      como("supervisor");
      const op = await operacoesApi.consultarOperacao(id);
      assert.equal(op.estado, "FINALIZADO");
      const alvo = op.ocorrencias.find((o) => o.descricao === `Lacre solto ${sufixo}`);
      assert.ok(alvo && alvo.estado === "ABERTA");

      const abertas = await gestaoApi.listarOcorrencias({ estado: "ABERTA", placa: op.caminhao.placa });
      const item = abertas.itens.find((i) => i.ocorrencia.id === alvo.id);
      assert.ok(item, "a ocorrência aparece na consulta global mesmo com a operação finalizada");
      assert.equal(item.operacao.id, id);
      assert.equal(item.operacao.estado, "FINALIZADO");
      assert.equal(item.operacao.placa, op.caminhao.placa);
      const antes = await gestaoApi.listarOcorrencias({});

      // Autorização no servidor: quem não é da supervisão leva 403, e a ocorrência segue aberta.
      for (const chave of ["recepcao", "inspetor", "operador"]) {
        como(chave);
        await assert.rejects(operacoesApi.resolverOcorrencia(id, alvo.id), falhaCom(403));
      }
      como("supervisor");
      await executar({ tipo: "resolve-occurrence", operacaoId: id, ocorrenciaId: alvo.id });
      const depois = await gestaoApi.listarOcorrencias({});
      const resolvida = depois.itens.find((i) => i.ocorrencia.id === alvo.id);
      assert.equal(resolvida?.ocorrencia.estado, "RESOLVIDA");
      assert.ok(resolvida?.ocorrencia.resolvida_em);
      assert.equal(resolvida?.ocorrencia.resolvida_por, usuarios.get("supervisor")!.usuario.id);
      assert.equal(depois.abertas, antes.abertas - 1);
      assert.equal(depois.resolvidas, antes.resolvidas + 1);
      assert.equal((await operacoesApi.consultarOperacao(id)).estado, "FINALIZADO", "resolver não mexe na etapa");
      assert.ok(!(await gestaoApi.listarOcorrencias({ estado: "ABERTA", placa: op.caminhao.placa })).itens.some((i) => i.ocorrencia.id === alvo.id));
      assert.ok((await gestaoApi.listarOcorrencias({ estado: "RESOLVIDA", placa: op.caminhao.placa })).itens.some((i) => i.ocorrencia.id === alvo.id), "continua consultável");
      await assert.rejects(operacoesApi.resolverOcorrencia(id, alvo.id), falhaCom(409));
    });

    test("Painel · indicador de pendências finalizadas: cai em 1 depois de resolver, no ciclo seguinte", async () => {
      como("recepcao");
      const p = await lerPendenciasFinalizadas((c) => gestaoApi.listarOcorrencias(c));
      assert.equal(p.situacao, "ok");
      if (p.situacao === "ok") assert.equal(p.quantidade, pendenciasAntes - 1);
    });

    test("E6.2 · consulta global: sem sessão é 401; filtro inválido é 422", async () => {
      limparSessao();
      await assert.rejects(gestaoApi.listarOcorrencias({}), falhaCom(401));
      como("recepcao");
      await assert.rejects(gestaoApi.listarOcorrencias({ limite: 0 }), falhaCom(422));
      assert.ok((await gestaoApi.listarOcorrencias({ limite: 1 })).itens.length <= 1);
    });

    test("a mesma placa em outra grafia reaproveita o caminhão; a transportadora é da viagem", async () => {
      como("recepcao");
      const base = `X${sufixo.slice(-3).toUpperCase()}9Z`; // única por execução: nada fica ativo para a próxima
      const primeira = await chegada({ placa: `${base.slice(0, 2).toLowerCase()}-${base.slice(2).toLowerCase()}`, transportadora: "Transportadora Um" });
      como("supervisor");
      await operacoesApi.cancelarOperacao(primeira.id, { motivo: "teste" });
      como("recepcao");
      await operacoesApi.liberarCaminhao(primeira.id);
      const segunda = await chegada({ placa: `${base.slice(0, 2)} ${base.slice(2)}`, transportadora: "Transportadora Dois" });
      assert.equal(segunda.caminhao.id, primeira.caminhao.id);
      assert.equal(segunda.caminhao_ja_cadastrado, true);
      assert.equal(segunda.transportadora.nome, "Transportadora Dois");
      assert.equal(segunda.transportadora_difere_do_cadastro, true);
      como("supervisor");
      await operacoesApi.cancelarOperacao(segunda.id, { motivo: "teste" });
      como("recepcao");
      await operacoesApi.liberarCaminhao(segunda.id);
    });

    test("motorista reaproveitado pelo documento; o nome enviado não substitui o gravado", async () => {
      como("recepcao");
      const doc = `DOC${sufixo}77`;
      const a = await chegada({ motorista: { nome: "Nome Original", documento: doc } });
      const b = await chegada({ motorista: { nome: "Outro Nome", documento: doc.toLowerCase() } });
      assert.equal(b.motorista_ja_cadastrado, true);
      assert.equal(b.motorista.id, a.motorista.id);
      assert.equal(b.motorista.nome, "Nome Original");
      como("supervisor");
      await operacoesApi.cancelarOperacao(a.id, { motivo: "teste" });
      await operacoesApi.cancelarOperacao(b.id, { motivo: "teste" });
    });

    test("busca de motorista por documento: exata, 200 com null sem cadastro, só para quem registra chegada", async () => {
      como("recepcao");
      const doc = `LKP${sufixo}88`;
      assert.equal((await motoristasApi.buscarMotoristaPorDocumento(doc)).motorista, null);
      const a = await chegada({ motorista: { nome: "Nome Cadastrado", documento: doc } });
      const achado = await motoristasApi.buscarMotoristaPorDocumento(` ${doc.toLowerCase().slice(0, 3)}-${doc.slice(3)} `);
      assert.equal(achado.motorista?.id, a.motorista.id);
      assert.equal(achado.motorista?.nome, "Nome Cadastrado");
      assert.equal(achado.motorista?.documento, doc.toUpperCase());
      assert.equal((await motoristasApi.buscarMotoristaPorDocumento(doc.slice(0, -1))).motorista, null); // sem parcial
      await assert.rejects(() => motoristasApi.buscarMotoristaPorDocumento(" - . "), falhaCom(422));
      como("operador");
      await assert.rejects(() => motoristasApi.buscarMotoristaPorDocumento(doc), falhaCom(403));
      limparSessao();
      await assert.rejects(() => motoristasApi.buscarMotoristaPorDocumento(doc), falhaCom(401));
      como("supervisor");
      await operacoesApi.cancelarOperacao(a.id, { motivo: "teste" });
    });

    test("transportadoras do motorista: pelo id, só operações não canceladas, mais frequente primeiro, só para quem registra chegada", async () => {
      como("recepcao");
      const doc = `CAR${sufixo}77`;
      const motorista = { nome: "Motorista Sugestoes", documento: doc };
      const transp = (n: string) => `Carrier ${n} ${sufixo}`;
      const a = await chegada({ motorista, transportadora: transp("A") });
      const b1 = await chegada({ motorista, transportadora: transp("B") });
      const b2 = await chegada({ motorista, transportadora: transp("B").toUpperCase() }); // mesma transportadora (D3-T)
      const c = await chegada({ motorista, transportadora: transp("C") });
      como("supervisor");
      await operacoesApi.cancelarOperacao(c.id, { motivo: "teste" }); // cancelada não conta
      como("recepcao");
      // O id vem do lookup da Melhoria 1: a Melhoria 2 não busca o documento de novo.
      const motoristaId = (await motoristasApi.buscarMotoristaPorDocumento(doc)).motorista?.id;
      assert.equal(motoristaId, a.motorista.id);
      const r = await motoristasApi.listarTransportadorasDoMotorista(motoristaId!);
      assert.deepEqual(
        r.transportadoras.map((t) => [t.nome, t.ocorrencias]),
        [
          [transp("B"), 2],
          [transp("A"), 1],
        ],
      );
      assert.deepEqual(Object.keys(r.transportadoras[0]).sort(), ["id", "nome", "ocorrencias"]);
      assert.equal(r.transportadoras[0].id, b1.transportadora.id);
      // sem histórico, ou motorista inexistente: 200 com lista vazia; id malformado: 422
      const vazio = await motoristasApi.listarTransportadorasDoMotorista("00000000-0000-4000-8000-000000000000");
      assert.deepEqual(vazio.transportadoras, []);
      await assert.rejects(() => motoristasApi.listarTransportadorasDoMotorista("nao-e-um-uuid"), falhaCom(422));
      como("operador");
      await assert.rejects(() => motoristasApi.listarTransportadorasDoMotorista(motoristaId!), falhaCom(403));
      limparSessao();
      await assert.rejects(() => motoristasApi.listarTransportadorasDoMotorista(motoristaId!), falhaCom(401));
      como("supervisor");
      for (const op of [a, b1, b2]) await operacoesApi.cancelarOperacao(op.id, { motivo: "teste" });
    });

    test("descrições de carga: só operações não canceladas, grafia original mais recente, mais frequente primeiro, só para quem registra chegada", async () => {
      como("recepcao");
      const base = `Descr ${sufixo}`;
      const frequente = `${base} frequente`;
      const rara = `${base} rara`;
      const so_cancelada = `${base} cancelada`;
      const a = await chegada({ descricao_carga: frequente });
      const b = await chegada({ descricao_carga: `  ${frequente.toUpperCase()}  ` }); // mesmo grupo (caixa/espaços)
      const c = await chegada({ descricao_carga: frequente.toLowerCase() }); // a mais recente: é a que sai
      const d = await chegada({ descricao_carga: rara });
      const e = await chegada({ descricao_carga: so_cancelada });
      como("supervisor");
      await operacoesApi.cancelarOperacao(e.id, { motivo: "teste" }); // cancelada não conta
      como("recepcao");
      const r = await operacoesApi.listarDescricoesDeCarga();
      assert.deepEqual(Object.keys(r), ["descricoes"]);
      assert.ok(r.descricoes.length <= 50);
      assert.ok(r.descricoes.every((t) => typeof t === "string" && t.trim().length > 0 && t.length <= 120));
      const nossas = r.descricoes.filter((t) => t.toLowerCase().includes(base.toLowerCase()));
      assert.deepEqual(nossas, [frequente.toLowerCase(), rara]);
      assert.ok(!r.descricoes.some((t) => t.toLowerCase().includes("cancelada") && t.includes(sufixo)));
      como("operador");
      await assert.rejects(() => operacoesApi.listarDescricoesDeCarga(), falhaCom(403));
      limparSessao();
      await assert.rejects(() => operacoesApi.listarDescricoesDeCarga(), falhaCom(401));
      como("supervisor");
      for (const op of [a, b, c, d]) await operacoesApi.cancelarOperacao(op.id, { motivo: "teste" });
    });

    test("documentação irregular abre ocorrência e mantém a etapa; regular avança", async () => {
      como("recepcao");
      const c = await chegada({ documentacao_regular: false });
      assert.equal(c.estado, "AGUARDANDO_DOCUMENTACAO");
      const irregular = await operacoesApi.validarDocumentacao(c.id, { regular: false, observacao: "Sem CRLV" });
      assert.equal(irregular.estado, "AGUARDANDO_DOCUMENTACAO");
      assert.ok(irregular.ocorrencias.some((o) => o.tipo === "DOCUMENTACAO_IRREGULAR" && o.estado === "ABERTA"));
      const regular = await operacoesApi.validarDocumentacao(c.id, { regular: true });
      assert.equal(regular.estado, "AGUARDANDO_ENTRADA");
      como("supervisor");
      await operacoesApi.cancelarOperacao(c.id, { motivo: "teste" });
    });

    test("qualquer função registra ocorrência avulsa (CAMINHAO_COM_PROBLEMA não muda a etapa)", async () => {
      como("recepcao");
      const c = await chegada();
      for (const chave of ["inspetor", "operador", "recepcao"]) {
        como(chave);
        const op = await executar({ tipo: "occurrence", operacaoId: c.id, ocorrencia: { tipo: "CAMINHAO_COM_PROBLEMA", descricao: `Aviso de ${chave}`, severidade: "baixa", impacto: "outro" } });
        assert.match(op.mensagem, /Ocorrência registrada/);
      }
      const depois = await operacoesApi.consultarOperacao(c.id);
      assert.equal(depois.estado, c.estado);
      assert.equal(depois.ocorrencias.filter((o) => o.tipo === "CAMINHAO_COM_PROBLEMA").length, 3);
      como("supervisor");
      await operacoesApi.cancelarOperacao(c.id, { motivo: "teste" });
    });

    test("interdição de área: supervisão interdita e libera; o motivo volta na resposta", async () => {
      como("supervisor");
      const area = (await recursosApi.listarRecursos()).areas.find((a) => !a.interditada)!;
      const a = await recursosApi.alterarInterdicao(area.id, { interditada: true, motivo: "Piso danificado (teste)" });
      assert.equal(a.interditada, true);
      assert.equal(a.motivo_interdicao, "Piso danificado (teste)");
      const livre = await recursosApi.alterarInterdicao(area.id, { interditada: false });
      assert.equal(livre.interditada, false);
    });
  });

  describe("leitura para as telas (carregarRespostas + montarTerminal)", () => {
    test("monta o terminal com dados reais sem erro, para o administrador", async () => {
      const usuario = como("admin");
      // garante alguma operação ativa com ocorrência
      como("recepcao");
      const c = await chegada({ documentacao_regular: false });
      await operacoesApi.validarDocumentacao(c.id, { regular: false });
      como("admin");
      const r = await carregarRespostas(usuario);
      const t = montarTerminal(r, new Date());
      assert.ok(t.operacoes.length >= 1);
      assert.ok(t.operacoes.every((o) => o.acoes_permitidas.every((a) => a in PERMISSAO_DA_ACAO)), "toda ação do servidor tem permissão mapeada");
      assert.ok(t.ocorrencias.some((o) => o.operacao_id === c.id && o.tipo === "DOCUMENTACAO_IRREGULAR"));
      assert.equal(t.recursos.vagas.length > 0 && t.recursos.docas.length > 0 && t.recursos.equipamentos.length > 0, true);
      assert.ok(t.funcionarios.length >= 5, "o administrador lista todos os funcionários");
      assert.deepEqual(t.fila.map((i) => i.posicao), t.fila.map((_, i) => i + 1));
      const soma = Object.values(t.dashboard.por_estado).reduce((a, b) => a + b, 0);
      assert.equal(t.dashboard.total_operacoes, soma);
      como("supervisor");
      await operacoesApi.cancelarOperacao(c.id, { motivo: "teste" });
    });

    test("detalhe em lote: cada operação ativa é idêntica ao GET /operations/{id}, na ordem e no conjunto de GET /operations", async () => {
      como("recepcao");
      const c = await chegada();
      como("admin");
      const lote = await operacoesApi.listarDetalhesDasOperacoesAtivas();
      const resumo = await operacoesApi.listarOperacoes();
      assert.deepEqual(lote.map((o) => o.id), resumo.map((o) => o.id), "mesmas operações ativas, mesma ordem");
      assert.ok(lote.some((o) => o.id === c.id), "a operação recém-criada está no lote");
      assert.ok(lote.every((o) => o.estado !== "FINALIZADO"), "nenhuma operação finalizada no lote");
      for (const item of lote) {
        assert.deepEqual(item, await operacoesApi.consultarOperacao(item.id), `paridade do detalhe ${item.id}`);
      }
      como("supervisor");
      await operacoesApi.cancelarOperacao(c.id, { motivo: "teste" });
    });

    test("quem não administra enxerga só a si mesmo na lista de funcionários (sem 403 na leitura)", async () => {
      const usuario = como("recepcao");
      const r = await carregarRespostas(usuario);
      assert.deepEqual(r.funcionarios.map((f) => f.id), [usuario.id]);
    });

    test("fila: a ordem e a pontuação vêm do servidor; prioritária passa à frente", async () => {
      como("recepcao");
      const comum = await ateNoPatio({ caracteristicas: ["comum"] });
      const prioritaria = await ateNoPatio({ caracteristicas: ["prioritária"] });
      const fila = await gestaoApi.consultarFila();
      const pos = (id: string) => fila.find((i) => i.operacao.id === id)!.posicao;
      assert.ok(pos(prioritaria.id) < pos(comum.id));
      const item = fila.find((i) => i.operacao.id === prioritaria.id)!;
      assert.ok(item.fatores.some((f) => f.origem === "prioritária" && f.pontos === 100));
      assert.ok(item.fatores.some((f) => f.origem === "espera"));
      como("supervisor");
      await operacoesApi.cancelarOperacao(comum.id, { motivo: "teste" });
      await operacoesApi.cancelarOperacao(prioritaria.id, { motivo: "teste" });
    });

    test("relatório do dia e do período: valores coerentes e limite de 366 dias", async () => {
      como("supervisor");
      const agora = new Date();
      const de = new Date(agora);
      de.setHours(0, 0, 0, 0);
      const r = await gestaoApi.consultarRelatorio(de.toISOString(), new Date(agora.getTime() + 60_000).toISOString());
      assert.ok(r.finalizadas >= 1);
      assert.equal(r.finalizadas, r.concluidas + r.canceladas);
      await assert.rejects(gestaoApi.consultarRelatorio(new Date(agora.getTime() - 400 * 86_400_000).toISOString(), agora.toISOString()), falhaCom(422));
    });
  });

  describe("vagas compatíveis na entrada (o servidor decide, o front só mostra)", () => {
    test("carga refrigerada: a lista traz motivo das que não servem e a recusa (409) repete o mesmo motivo", async () => {
      como("recepcao");
      const op = await chegada({ caracteristicas: ["refrigerada"] });
      assert.equal(op.estado, "AGUARDANDO_ENTRADA");
      const vagas = adaptarOpcoesDeEntrada(await operacoesApi.opcoesDeEntrada(op.id));
      assert.ok(vagas.length > 0);
      assert.ok(vagas.every((v) => v.disponivel === (v.motivo === null)), "disponível ⇔ sem motivo");
      const semRefrigeracao = vagas.find((v) => v.motivo === "Área sem refrigeração");
      assert.ok(semRefrigeracao, "o ambiente precisa de uma vaga em área sem refrigeração");
      await assert.rejects(
        operacoesApi.autorizarEntrada(op.id, { vaga_id: semRefrigeracao.vaga_id }),
        (e: unknown) =>
          e instanceof ErroApi &&
          e.status === 409 &&
          e.message === "Vaga indisponível ou inadequada para a carga. Motivo: Área sem refrigeração.",
      );
      const serve = vagas.find((v) => v.disponivel);
      if (!serve) return; // sem vaga fria livre neste ambiente: a parte do aceite não se aplica
      const entrou = await operacoesApi.autorizarEntrada(op.id, { vaga_id: serve.vaga_id });
      assert.equal(entrou.estado, "NO_PATIO");
      // Já entrou: a consulta deixa de valer (409), em vez de listar vagas para uma operação que não aguarda.
      await assert.rejects(operacoesApi.opcoesDeEntrada(op.id), falhaCom(409));
    });

    test("sem permissão de entrada (inspetor) a consulta é 403; operação inexistente é 404", async () => {
      como("recepcao");
      const op = await chegada();
      como("inspetor");
      await assert.rejects(operacoesApi.opcoesDeEntrada(op.id), falhaCom(403));
      como("recepcao");
      await assert.rejects(operacoesApi.opcoesDeEntrada("00000000-0000-4000-8000-000000000000"), falhaCom(404));
    });
  });

  describe("gestão de funcionários (administrador)", () => {
    test("criar, editar, redefinir senha e criar acesso", async () => {
      como("admin");
      const f = await funcionariosApi.criarFuncionario({ nome: "Novo", funcao: "INSPETOR", habilitacoes: [], login: `novo.${sufixo}`, senha_inicial: SENHA });
      assert.equal(f.ativo, true);
      const editado = await funcionariosApi.atualizarFuncionario(f.id, { nome: "Novo Editado", funcao: "OPERADOR", habilitacoes: ["carga"] });
      assert.deepEqual([editado.nome, editado.funcao, editado.habilitacoes], ["Novo Editado", "OPERADOR", ["carga"]]);
      assert.equal(await funcionariosApi.redefinirSenha(f.id, { nova_senha: "Senha-Nova-2026!!!" }), null);
      await entrarComo("novo", `novo.${sufixo}`, "Senha-Nova-2026!!!");
      como("admin");
      await assert.rejects(funcionariosApi.criarFuncionario({ nome: "Dup", funcao: "INSPETOR", habilitacoes: [], login: `novo.${sufixo}`, senha_inicial: SENHA }), (e: unknown) => e instanceof ErroApi && [409, 422].includes(e.status));
    });

    test("senha curta é rejeitada com mensagem em português (422)", async () => {
      como("admin");
      await assert.rejects(
        funcionariosApi.criarFuncionario({ nome: "Curta", funcao: "INSPETOR", habilitacoes: [], login: `curta.${sufixo}`, senha_inicial: "curta" }),
        (e: unknown) => e instanceof ErroApi && e.status === 422 && e.message.length > 0,
      );
    });
  });
});
