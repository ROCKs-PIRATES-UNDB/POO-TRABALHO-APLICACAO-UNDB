"use client";

import { KeyRound, Pencil, Plus, UserPlus } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { funcionariosApi, type FuncaoFuncionario, type FuncionarioResposta, type TipoOperacao } from "@/api";
import { mensagemDeErro } from "@/api/erros";
import { useAuth } from "@/auth/auth-provider";
import { ROTULO_FUNCAO } from "@/auth/permissoes";
import { Cartao, CabecalhoCartao, PageHeader } from "@/components/layout/page-header";
import { BotaoAcao } from "@/components/terminal/actions";
import { CampoSelecao, CampoTexto, Erro, Escolha, GrupoEscolha } from "@/components/terminal/campos";
import { Dialogo } from "@/components/terminal/dialogo";
import { Badge } from "@/components/ui/badge";
import { FILTROS_VAZIOS, filtrarFuncionarios, temFiltroAtivo, type FiltrosFuncionarios } from "@/lib/filtrar-funcionarios";
import { MAXIMO_SENHA, MINIMO_SENHA, errosDeAcesso, primeiroCampoComErro, type CamposExigidos } from "@/lib/validacao-de-acesso";
import { avisar } from "@/store/avisos";

const FUNCOES = Object.keys(ROTULO_FUNCAO) as FuncaoFuncionario[];
const TIPOS: TipoOperacao[] = ["carga", "descarga"];

const OPCOES_FUNCAO = [
  { valor: "todas", rotulo: "Todas" },
  ...FUNCOES.map((f) => ({ valor: f, rotulo: ROTULO_FUNCAO[f] })),
];
const OPCOES_HABILITACAO = [
  { valor: "todas", rotulo: "Todas" },
  { valor: "carga", rotulo: "Carga" },
  { valor: "descarga", rotulo: "Descarga" },
  { valor: "nenhuma", rotulo: "Sem habilitação" },
];
const OPCOES_SITUACAO = [
  { valor: "todos", rotulo: "Todos" },
  { valor: "ativos", rotulo: "Ativos" },
  { valor: "inativos", rotulo: "Inativos" },
];

type Modo =
  | { tipo: "criar" }
  | { tipo: "editar"; f: FuncionarioResposta }
  | { tipo: "senha"; f: FuncionarioResposta }
  | { tipo: "acesso"; f: FuncionarioResposta };

function Habilitacoes({ valor, aoMudar }: { valor: TipoOperacao[]; aoMudar: (v: TipoOperacao[]) => void }) {
  return (
    <GrupoEscolha legenda="Habilitações" className="sm:flex-row sm:[&>*]:flex-1">
      {TIPOS.map((t) => (
        <Escolha
          key={t}
          tipo="checkbox"
          rotulo={t === "carga" ? "Carga" : "Descarga"}
          checked={valor.includes(t)}
          onChange={(e) => aoMudar(e.target.checked ? [...valor, t] : valor.filter((x) => x !== t))}
        />
      ))}
    </GrupoEscolha>
  );
}

/** Leva o foco ao primeiro campo recusado do formulário (os campos têm `data-campo`). */
function focarPrimeiroInvalido(form: HTMLFormElement | null, campo: string | null) {
  if (campo) form?.querySelector<HTMLElement>(`[data-campo="${campo}"]`)?.focus();
}

function FormFuncionario({ modo, fechar, aoSalvar }: { modo: Extract<Modo, { tipo: "criar" | "editar" }>; fechar: () => void; aoSalvar: () => void }) {
  const editando = modo.tipo === "editar" ? modo.f : null;
  const [nome, setNome] = useState(editando?.nome ?? "");
  const [funcao, setFuncao] = useState<FuncaoFuncionario>(editando?.funcao ?? "OPERADOR");
  const [habilitacoes, setHabilitacoes] = useState<TipoOperacao[]>(editando?.habilitacoes ?? []);
  const [ativo, setAtivo] = useState(editando?.ativo ?? true);
  const [login, setLogin] = useState("");
  const [senha, setSenha] = useState("");
  const [tentou, setTentou] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const exigidos: CamposExigidos = { nome: true, login: !editando, senha: !editando };
  const erros = errosDeAcesso({ nome, login, senha }, exigidos);

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    if (enviando) return;
    setTentou(true);
    setErro(null);
    const invalido = primeiroCampoComErro(erros);
    if (invalido) {
      focarPrimeiroInvalido(formRef.current, invalido);
      return;
    }
    setEnviando(true);
    try {
      if (editando) {
        await funcionariosApi.atualizarFuncionario(editando.id, { nome: nome.trim(), funcao, habilitacoes, ativo });
        avisar("sucesso", `${nome.trim()} atualizado.`);
      } else {
        await funcionariosApi.criarFuncionario({ nome: nome.trim(), funcao, habilitacoes, login: login.trim(), senha_inicial: senha });
        avisar("sucesso", `${nome.trim()} cadastrado.`);
      }
      aoSalvar();
      fechar();
    } catch (x) {
      setErro(mensagemDeErro(x, "Não foi possível salvar o funcionário. Tente novamente."));
      setEnviando(false);
    }
  }

  return (
    <form ref={formRef} noValidate onSubmit={enviar} className="flex flex-col gap-4">
      {erro && (
        <div role="alert">
          <Erro>{erro}</Erro>
        </div>
      )}
      <CampoTexto rotulo="Nome" data-campo="nome" autoFocus value={nome} onChange={(e) => setNome(e.target.value)} erro={tentou ? erros.nome : undefined} />
      <CampoSelecao
        rotulo="Função"
        value={funcao}
        onChange={(e) => setFuncao(e.target.value as FuncaoFuncionario)}
        opcoes={FUNCOES.map((f) => ({ valor: f, rotulo: ROTULO_FUNCAO[f] }))}
      />
      <Habilitacoes valor={habilitacoes} aoMudar={setHabilitacoes} />
      {editando ? (
        <GrupoEscolha legenda="Situação">
          <Escolha tipo="checkbox" rotulo="Ativo" descricao="Funcionário inativo não entra no sistema nem executa ações." checked={ativo} onChange={(e) => setAtivo(e.target.checked)} />
        </GrupoEscolha>
      ) : (
        <>
          <CampoTexto rotulo="Login" data-campo="login" autoComplete="off" autoCapitalize="none" value={login} onChange={(e) => setLogin(e.target.value)} erro={tentou ? erros.login : undefined} />
          <CampoTexto
            rotulo="Senha inicial"
            data-campo="senha"
            type="password"
            autoComplete="new-password"
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
            erro={tentou ? erros.senha : undefined}
            dica={`De ${MINIMO_SENHA} a ${MAXIMO_SENHA} caracteres.`}
          />
        </>
      )}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <BotaoAcao variante="ghost" tamanho="lg" onClick={fechar}>Cancelar</BotaoAcao>
        <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={enviando}>
          {enviando ? "Salvando…" : editando ? "Salvar" : "Cadastrar"}
        </BotaoAcao>
      </div>
    </form>
  );
}

/** Redefinir senha (`/reset-password`) ou criar acesso (`/access`) de um funcionário existente. */
function FormCredencial({ modo, fechar }: { modo: Extract<Modo, { tipo: "senha" | "acesso" }>; fechar: () => void }) {
  const acesso = modo.tipo === "acesso";
  const [login, setLogin] = useState("");
  const [senha, setSenha] = useState("");
  const [tentou, setTentou] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const erros = errosDeAcesso({ login, senha }, { login: acesso, senha: true });

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    if (enviando) return;
    setTentou(true);
    setErro(null);
    const invalido = primeiroCampoComErro(erros);
    if (invalido) {
      focarPrimeiroInvalido(formRef.current, invalido);
      return;
    }
    setEnviando(true);
    try {
      if (acesso) await funcionariosApi.criarAcesso(modo.f.id, { login: login.trim(), senha });
      else await funcionariosApi.redefinirSenha(modo.f.id, { nova_senha: senha });
      avisar("sucesso", acesso ? `Acesso criado para ${modo.f.nome}.` : `Senha de ${modo.f.nome} redefinida.`);
      fechar();
    } catch (x) {
      setErro(mensagemDeErro(x, "Não foi possível concluir. Tente novamente."));
      setEnviando(false);
    }
  }

  return (
    <form ref={formRef} noValidate onSubmit={enviar} className="flex flex-col gap-4">
      {erro && (
        <div role="alert">
          <Erro>{erro}</Erro>
        </div>
      )}
      {acesso && <CampoTexto rotulo="Login" data-campo="login" autoFocus autoComplete="off" autoCapitalize="none" value={login} onChange={(e) => setLogin(e.target.value)} erro={tentou ? erros.login : undefined} />}
      <CampoTexto
        rotulo={acesso ? "Senha" : "Nova senha"}
        data-campo="senha"
        type="password"
        autoFocus={!acesso}
        autoComplete="new-password"
        value={senha}
        onChange={(e) => setSenha(e.target.value)}
        erro={tentou ? erros.senha : undefined}
        dica={`De ${MINIMO_SENHA} a ${MAXIMO_SENHA} caracteres.${acesso ? "" : " Os acessos abertos desta conta deixam de valer."}`}
      />
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <BotaoAcao variante="ghost" tamanho="lg" onClick={fechar}>Cancelar</BotaoAcao>
        <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={enviando}>
          {enviando ? "Salvando…" : acesso ? "Criar acesso" : "Redefinir senha"}
        </BotaoAcao>
      </div>
    </form>
  );
}

const TITULO: Record<Modo["tipo"], string> = {
  criar: "Novo funcionário",
  editar: "Editar funcionário",
  senha: "Redefinir senha",
  acesso: "Criar acesso",
};

/** Gestão de funcionários (só ADMINISTRADOR): lista, cadastro, edição, acesso e senha. */
export function FuncionariosView() {
  const { pode } = useAuth();
  const permitido = pode("gerenciar_funcionarios");
  const [lista, setLista] = useState<FuncionarioResposta[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [modo, setModo] = useState<Modo | null>(null);
  const [filtros, setFiltros] = useState<FiltrosFuncionarios>(FILTROS_VAZIOS);
  const mudar = (parcial: Partial<FiltrosFuncionarios>) => setFiltros((atual) => ({ ...atual, ...parcial }));

  const carregar = useCallback(async () => {
    try {
      setLista(await funcionariosApi.listarFuncionarios());
      setErro(null);
    } catch (x) {
      setErro(mensagemDeErro(x, "Não foi possível carregar os funcionários."));
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (permitido) void carregar();
  }, [permitido, carregar]);

  if (!permitido) {
    return (
      <main className="flex flex-col gap-4 p-6">
        <PageHeader titulo="Funcionários" />
        <div role="alert"><Erro>Somente a administração gerencia funcionários.</Erro></div>
      </main>
    );
  }

  const visiveis = lista ? filtrarFuncionarios(lista, filtros) : [];
  const filtrando = temFiltroAtivo(filtros);

  return (
    <main className="flex flex-col gap-6 p-6">
      <PageHeader
        titulo="Funcionários"
        descricao="Cadastro, função, habilitações e acesso."
        lateral={
          <BotaoAcao variante="primary" tamanho="md" onClick={() => setModo({ tipo: "criar" })}>
            <Plus className="size-4" aria-hidden="true" />
            Novo funcionário
          </BotaoAcao>
        }
      />
      {erro && (
        <div role="alert" className="flex flex-col items-start gap-2">
          <Erro>{erro}</Erro>
          <BotaoAcao variante="outline" tamanho="sm" onClick={() => void carregar()}>Tentar novamente</BotaoAcao>
        </div>
      )}
      <Cartao>
        <CabecalhoCartao
          titulo="Equipe"
          contagem={lista ? (filtrando ? `${visiveis.length} de ${lista.length} funcionários` : `${lista.length} cadastrados`) : undefined}
        />
        {lista && lista.length > 0 && (
          <div role="search" aria-label="Filtrar funcionários" className="grid gap-3 border-b border-line px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">
            <CampoTexto
              rotulo="Buscar por nome"
              type="search"
              autoComplete="off"
              placeholder="Nome do funcionário"
              value={filtros.nome}
              onChange={(e) => mudar({ nome: e.target.value })}
            />
            <CampoSelecao
              rotulo="Função"
              value={filtros.funcao}
              onChange={(e) => mudar({ funcao: e.target.value as FiltrosFuncionarios["funcao"] })}
              opcoes={OPCOES_FUNCAO}
            />
            <CampoSelecao
              rotulo="Habilitação"
              value={filtros.habilitacao}
              onChange={(e) => mudar({ habilitacao: e.target.value as FiltrosFuncionarios["habilitacao"] })}
              opcoes={OPCOES_HABILITACAO}
            />
            <CampoSelecao
              rotulo="Situação"
              value={filtros.situacao}
              onChange={(e) => mudar({ situacao: e.target.value as FiltrosFuncionarios["situacao"] })}
              opcoes={OPCOES_SITUACAO}
            />
            {filtrando && (
              <div className="flex sm:col-span-2 lg:col-span-4 sm:justify-end">
                <BotaoAcao variante="outline" tamanho="sm" onClick={() => setFiltros(FILTROS_VAZIOS)} className="w-full sm:w-auto">
                  Limpar filtros
                </BotaoAcao>
              </div>
            )}
          </div>
        )}
        {!lista && !erro && <p className="px-5 py-4 text-sm text-t2" role="status">Carregando…</p>}
        {lista && lista.length === 0 && <p className="px-5 py-4 text-sm text-t2">Nenhum funcionário cadastrado.</p>}
        {lista && lista.length > 0 && visiveis.length === 0 && (
          <p role="status" className="px-5 py-4 text-sm text-t2">Nenhum funcionário encontrado com esses filtros.</p>
        )}
        {lista && visiveis.length > 0 && (
          <ul className="divide-y divide-line">
            {visiveis.map((f) => (
              <li key={f.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                <div className="flex min-w-0 flex-col">
                  <span className="truncate text-sm font-medium text-t1">{f.nome}</span>
                  <span className="text-xs text-t2">
                    {ROTULO_FUNCAO[f.funcao]}
                    {f.habilitacoes.length ? ` · ${f.habilitacoes.join(", ")}` : ""}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={f.ativo ? "neutral" : "attention"}>{f.ativo ? "Ativo" : "Inativo"}</Badge>
                  <BotaoAcao variante="ghost" tamanho="sm" onClick={() => setModo({ tipo: "editar", f })} aria-label={`Editar ${f.nome}`}>
                    <Pencil className="size-4" aria-hidden="true" />
                  </BotaoAcao>
                  <BotaoAcao variante="ghost" tamanho="sm" onClick={() => setModo({ tipo: "senha", f })} aria-label={`Redefinir senha de ${f.nome}`}>
                    <KeyRound className="size-4" aria-hidden="true" />
                  </BotaoAcao>
                  <BotaoAcao variante="ghost" tamanho="sm" onClick={() => setModo({ tipo: "acesso", f })} aria-label={`Criar acesso para ${f.nome}`}>
                    <UserPlus className="size-4" aria-hidden="true" />
                  </BotaoAcao>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Cartao>

      <Dialogo aberto={modo !== null} aoMudar={(v) => !v && setModo(null)} titulo={modo ? TITULO[modo.tipo] : ""} descricao={modo && "f" in modo ? modo.f.nome : undefined}>
        {modo && (modo.tipo === "criar" || modo.tipo === "editar") && <FormFuncionario modo={modo} fechar={() => setModo(null)} aoSalvar={() => void carregar()} />}
        {modo && (modo.tipo === "senha" || modo.tipo === "acesso") && <FormCredencial modo={modo} fechar={() => setModo(null)} />}
      </Dialogo>
    </main>
  );
}
