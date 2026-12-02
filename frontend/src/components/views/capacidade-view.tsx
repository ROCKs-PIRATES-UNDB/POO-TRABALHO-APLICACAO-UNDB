"use client";

import { Minus, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  capacidadeApi,
  recursosApi,
  type CapacidadeResposta,
  type RecursosResposta,
  type TipoOperacao,
} from "@/api";
import { mensagemDeErro } from "@/api/erros";
import { useAuth } from "@/auth/auth-provider";
import type { Permissao } from "@/auth/permissoes";
import { Cartao, CabecalhoCartao, PageHeader } from "@/components/layout/page-header";
import { useResponsavel } from "@/components/terminal/acao-form";
import { BotaoAcao } from "@/components/terminal/actions";
import { CampoSelecao, CampoTexto, Erro, Escolha, GrupoEscolha } from "@/components/terminal/campos";
import { Dialogo } from "@/components/terminal/dialogo";
import {
  CATEGORIA_DO_GRUPO,
  ROTULO_DO_GRUPO,
  candidatosDoGrupo,
  contagemDoGrupo,
  descreverContagem,
  escolhaVigente,
  grupoFeminino,
  validarQuantidade,
  type GrupoDeCapacidade,
} from "@/lib/capacidade";
import { avisar } from "@/store/avisos";
import { atualizar as atualizarTerminal } from "@/store/terminal-dados";

/** Ordem e agrupamento da tela: espaço (vagas, docas) e equipamentos, com a categoria distinguida. */
const GRUPOS: GrupoDeCapacidade[] = ["vagas", "docas", "empilhadeiras", "guindastes", "outros"];

const PERMISSAO_DE_ACRESCENTAR: Partial<Record<GrupoDeCapacidade, Permissao>> = {
  vagas: "adicionar_vagas",
  docas: "adicionar_docas",
  empilhadeiras: "adicionar_equipamentos",
  guindastes: "adicionar_equipamentos",
};

type Dialogo = { tipo: "acrescentar" | "reduzir"; grupo: GrupoDeCapacidade };

interface Dados {
  capacidade: CapacidadeResposta;
  recursos: RecursosResposta;
}

/* ---------- Acrescentar ---------- */

function FormAcrescentar({
  grupo,
  dados,
  fechar,
  aoConcluir,
}: {
  grupo: GrupoDeCapacidade;
  dados: Dados;
  fechar: () => void;
  aoConcluir: () => Promise<void>;
}) {
  const { capacidade, recursos } = dados;
  const responsavel = useResponsavel();
  const rotulo = ROTULO_DO_GRUPO[grupo];
  const comArea = grupo === "vagas" || grupo === "docas";
  const [quantidade, setQuantidade] = useState("1");
  const [areaId, setAreaId] = useState(recursos.areas[0]?.id ?? "");
  const [tipoDoca, setTipoDoca] = useState<"" | TipoOperacao>("");
  const [tipos, setTipos] = useState<TipoOperacao[]>(["carga", "descarga"]);
  const [fragil, setFragil] = useState(false);
  const [tentou, setTentou] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const maximo = capacidade.limites.maximo_por_pedido;
  const qtd = validarQuantidade(quantidade, maximo);
  const atual = contagemDoGrupo(capacidade, grupo).total;
  const erroTipos = !comArea && tipos.length === 0 ? "Escolha carga, descarga ou ambas." : undefined;

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    if (enviando) return;
    setTentou(true);
    setErro(null);
    if ("erro" in qtd || erroTipos || (comArea && !areaId)) return;
    setEnviando(true);
    try {
      const n = qtd.valor;
      const r =
        grupo === "vagas"
          ? await capacidadeApi.acrescentarVagas({ area_id: areaId, quantidade: n })
          : grupo === "docas"
            ? await capacidadeApi.acrescentarDocas({ area_id: areaId, quantidade: n, tipo: tipoDoca || null })
            : await capacidadeApi.acrescentarEquipamentos({
                categoria: CATEGORIA_DO_GRUPO[grupo]!,
                quantidade: n,
                tipos_compativeis: tipos,
                aceita_carga_fragil: fragil,
              });
      avisar("sucesso", `${r.afetados.length} ${r.afetados.length === 1 ? rotulo.singular : rotulo.plural.toLowerCase()} acrescentad${grupoFeminino(grupo) ? "a" : "o"}${r.afetados.length === 1 ? "" : "s"}: ${r.afetados.join(", ")}.`);
      await aoConcluir();
      fechar();
    } catch (x) {
      setErro(mensagemDeErro(x, "Não foi possível acrescentar. Tente novamente."));
      setEnviando(false);
    }
  }

  return (
    <form noValidate onSubmit={enviar} className="flex flex-col gap-4">
      {erro && (
        <div role="alert">
          <Erro>{erro}</Erro>
        </div>
      )}
      <CampoTexto
        rotulo="Quantidade a acrescentar"
        autoFocus
        inputMode="numeric"
        autoComplete="off"
        value={quantidade}
        onChange={(e) => setQuantidade(e.target.value)}
        erro={tentou && "erro" in qtd ? qtd.erro : undefined}
        dica={`Até ${maximo} por vez; o terminal comporta até ${capacidade.limites.maximo_ativos_por_tipo} ${grupo === "vagas" || grupo === "docas" ? rotulo.plural.toLowerCase() : "equipamentos"} ativos.`}
      />
      {comArea && (
        <CampoSelecao
          rotulo="Área"
          value={areaId}
          onChange={(e) => setAreaId(e.target.value)}
          opcoes={recursos.areas.map((a) => ({ valor: a.id, rotulo: a.nome + (a.interditada ? " (interditada)" : "") }))}
          erro={tentou && !areaId ? "Escolha a área." : undefined}
        />
      )}
      {grupo === "docas" && (
        <CampoSelecao
          rotulo="Operação atendida"
          value={tipoDoca}
          onChange={(e) => setTipoDoca(e.target.value as "" | TipoOperacao)}
          opcoes={[
            { valor: "", rotulo: "Carga e descarga" },
            { valor: "carga", rotulo: "Somente carga" },
            { valor: "descarga", rotulo: "Somente descarga" },
          ]}
        />
      )}
      {!comArea && (
        <>
          <GrupoEscolha legenda="Operações atendidas" erro={tentou ? erroTipos : undefined} className="sm:flex-row sm:[&>*]:flex-1">
            {(["carga", "descarga"] as const).map((t) => (
              <Escolha
                key={t}
                tipo="checkbox"
                rotulo={t === "carga" ? "Carga" : "Descarga"}
                checked={tipos.includes(t)}
                onChange={(e) => setTipos(e.target.checked ? [...tipos, t] : tipos.filter((x) => x !== t))}
              />
            ))}
          </GrupoEscolha>
          <GrupoEscolha legenda="Carga frágil">
            <Escolha
              tipo="checkbox"
              rotulo="Aceita carga frágil"
              checked={fragil}
              onChange={(e) => setFragil(e.target.checked)}
            />
          </GrupoEscolha>
        </>
      )}
      <div className="rounded-ds-lg border border-line bg-canvas p-3 text-sm text-t2" role="status">
        <p>
          O sistema gera {grupo === "vagas" || grupo === "docas" ? "os códigos" : "os nomes"} em sequência; os de recursos
          desativados nunca são reaproveitados.
        </p>
        {!("erro" in qtd) && (
          <p className="mt-1 font-medium text-t1">
            {rotulo.plural}: {atual} → {atual + qtd.valor}
          </p>
        )}
      </div>
      <div className="flex flex-col gap-3 border-t border-line pt-3">
        {responsavel && (
          <p className="flex justify-between gap-3 text-xs text-t2">
            <span>Registrado por</span>
            <span className="font-medium text-t1">{responsavel}</span>
          </p>
        )}
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <BotaoAcao variante="ghost" tamanho="lg" onClick={fechar}>Cancelar</BotaoAcao>
          <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={enviando}>
            {enviando ? "Salvando…" : "Acrescentar"}
          </BotaoAcao>
        </div>
      </div>
    </form>
  );
}

/* ---------- Reduzir (desativar um recurso escolhido) ---------- */

function FormReduzir({
  grupo,
  dados,
  fechar,
  aoConcluir,
}: {
  grupo: GrupoDeCapacidade;
  dados: Dados;
  fechar: () => void;
  aoConcluir: () => Promise<void>;
}) {
  const responsavel = useResponsavel();
  const candidatos = candidatosDoGrupo(dados.recursos, grupo);
  const [escolhidoId, setEscolhidoId] = useState<string | null>(null);
  // Só vale o recurso que continua livre na lista mais recente (ver ``escolhaVigente``).
  const escolhido = escolhaVigente(candidatos, escolhidoId);
  const [confirmando, setConfirmando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const livres = candidatos.filter((c) => !c.bloqueio).length;

  async function desativar() {
    if (!escolhido || enviando) return;
    setEnviando(true);
    setErro(null);
    try {
      await capacidadeApi.desativarRecurso(escolhido.tipo, escolhido.id);
      avisar("atencao", `${escolhido.rotulo} desativad${escolhido.tipo === "equipment" ? "o" : "a"}. O histórico foi preservado.`);
      await aoConcluir();
      fechar();
    } catch (x) {
      // 409: ficou ocupado/em manutenção desde que a lista foi lida. Descarta a escolha, volta à
      // seleção e relê: o recurso desatualizado não pode ser reenviado.
      setErro(mensagemDeErro(x, "Não foi possível desativar. Tente novamente."));
      setEscolhidoId(null);
      setConfirmando(false);
      setEnviando(false);
      void aoConcluir();
    }
  }

  if (confirmando && escolhido) {
    return (
      <div className="flex flex-col gap-4">
        {erro && (
          <div role="alert">
            <Erro>{erro}</Erro>
          </div>
        )}
        <div role="alert" className="rounded-ds-lg border-[1.5px] border-critical bg-surface p-3 text-sm text-t1">
          <p className="font-medium">Desativar {escolhido.rotulo}?</p>
          <p className="mt-1 text-t2">
            {escolhido.rotulo} deixa de receber operações e sai da capacidade do terminal. Alocações, ocorrências e
            histórico que o citam são mantidos. Esta tela não reativa recursos.
          </p>
        </div>
        {responsavel && (
          <p className="flex justify-between gap-3 text-xs text-t2">
            <span>Registrado por</span>
            <span className="font-medium text-t1">{responsavel}</span>
          </p>
        )}
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <BotaoAcao variante="ghost" tamanho="lg" onClick={() => setConfirmando(false)} disabled={enviando}>Voltar</BotaoAcao>
          <BotaoAcao variante="danger" tamanho="lg" onClick={() => void desativar()} disabled={enviando}>
            {enviando ? "Desativando…" : `Desativar ${escolhido.rotulo}`}
          </BotaoAcao>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {erro && (
        <div role="alert">
          <Erro>{erro}</Erro>
        </div>
      )}
      {candidatos.length === 0 ? (
        <p className="text-sm text-t2">Não há {ROTULO_DO_GRUPO[grupo].plural.toLowerCase()} ativ{grupoFeminino(grupo) ? "as" : "os"}.</p>
      ) : (
        <>
          <p className="text-sm text-t2">
            Escolha o recurso que sai de operação. Só os livres e em serviço podem ser desativados.
            {livres === 0 && " Nenhum está livre agora."}
          </p>
          <GrupoEscolha legenda={`${ROTULO_DO_GRUPO[grupo].plural} ativ${grupoFeminino(grupo) ? "as" : "os"}`} className="max-h-72 overflow-y-auto">
            {candidatos.map((c) => (
              <Escolha
                key={`${c.tipo}-${c.id}`}
                tipo="radio"
                name="recurso"
                rotulo={c.rotulo}
                descricao={c.bloqueio ?? [c.area, c.situacao].filter(Boolean).join(" · ")}
                lateral={c.bloqueio ? c.situacao : undefined}
                disabled={Boolean(c.bloqueio)}
                checked={escolhido?.id === c.id}
                onChange={() => setEscolhidoId(c.id)}
              />
            ))}
          </GrupoEscolha>
        </>
      )}
      <div className="flex flex-col-reverse gap-2 border-t border-line pt-3 sm:flex-row sm:justify-end">
        <BotaoAcao variante="ghost" tamanho="lg" onClick={fechar}>Cancelar</BotaoAcao>
        <BotaoAcao variante="primary" tamanho="lg" disabled={!escolhido} onClick={() => setConfirmando(true)}>
          Continuar
        </BotaoAcao>
      </div>
    </div>
  );
}

/* ---------- Tela ---------- */

/** Capacidade do terminal (RF10): quantas vagas, docas e equipamentos estão em operação, e como mudar isso. */
export function CapacidadeView() {
  const { pode } = useAuth();
  const permitido = pode("adicionar_vagas") || pode("adicionar_docas") || pode("adicionar_equipamentos") || pode("desativar_recurso");
  const [dados, setDados] = useState<Dados | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [dialogo, setDialogo] = useState<Dialogo | null>(null);

  const carregar = useCallback(async () => {
    try {
      const [capacidade, recursos] = await Promise.all([capacidadeApi.obterCapacidade(), recursosApi.listarRecursos()]);
      setDados({ capacidade, recursos });
      setErro(null);
    } catch (x) {
      setErro(mensagemDeErro(x, "Não foi possível carregar a capacidade do terminal."));
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (permitido) void carregar();
  }, [permitido, carregar]);

  /** Relê esta tela e pede ao painel global que releia (Pátio, Painel e Fila mostram os mesmos recursos). */
  const aoConcluir = useCallback(async () => {
    await carregar();
    void atualizarTerminal(true);
  }, [carregar]);

  if (!permitido) {
    return (
      <main className="flex flex-col gap-4 p-6">
        <PageHeader titulo="Capacidade do terminal" />
        <div role="alert"><Erro>Somente a administração configura a capacidade do terminal.</Erro></div>
      </main>
    );
  }

  const grupos = dados ? GRUPOS.filter((g) => g !== "outros" || contagemDoGrupo(dados.capacidade, g).total > 0) : [];
  const total = dados ? grupos.reduce((soma, g) => soma + contagemDoGrupo(dados.capacidade, g).total, 0) : 0;

  return (
    <main className="flex flex-col gap-6 p-6">
      <PageHeader
        titulo="Capacidade do terminal"
        descricao="Vagas, docas e equipamentos em operação. Reduzir desativa o recurso escolhido; nada é apagado."
      />
      {erro && (
        <div role="alert" className="flex flex-col items-start gap-2">
          <Erro>{erro}</Erro>
          <BotaoAcao variante="outline" tamanho="sm" onClick={() => void carregar()}>Tentar novamente</BotaoAcao>
        </div>
      )}
      {!dados && !erro && <p className="text-sm text-t2" role="status">Carregando…</p>}
      {dados && (
        <Cartao>
          <CabecalhoCartao titulo="Capacidade ativa" contagem={`${total} recursos`} />
          <ul className="divide-y divide-line">
            {grupos.map((g) => {
              const c = contagemDoGrupo(dados.capacidade, g);
              const permAcrescentar = PERMISSAO_DE_ACRESCENTAR[g];
              const nome = ROTULO_DO_GRUPO[g].plural;
              return (
                <li key={g} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                  <div className="flex min-w-0 items-baseline gap-4">
                    <span className="w-10 text-right font-mono text-2xl font-semibold text-t1" aria-label={`${c.total} ${nome.toLowerCase()}`}>
                      {c.total}
                    </span>
                    <div className="flex min-w-0 flex-col">
                      <span className="text-sm font-medium text-t1">{nome}</span>
                      <span className="text-xs text-t2">{descreverContagem(c, grupoFeminino(g))}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {permAcrescentar && pode(permAcrescentar) && (
                      <BotaoAcao variante="outline" tamanho="sm" onClick={() => setDialogo({ tipo: "acrescentar", grupo: g })} aria-label={`Acrescentar ${nome.toLowerCase()}`}>
                        <Plus className="size-4" aria-hidden="true" />
                        Acrescentar
                      </BotaoAcao>
                    )}
                    {pode("desativar_recurso") && (
                      <BotaoAcao variante="ghost" tamanho="sm" onClick={() => setDialogo({ tipo: "reduzir", grupo: g })} disabled={c.total === 0} aria-label={`Reduzir ${nome.toLowerCase()}`}>
                        <Minus className="size-4" aria-hidden="true" />
                        Reduzir
                      </BotaoAcao>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </Cartao>
      )}

      <Dialogo
        aberto={dialogo !== null}
        aoMudar={(v) => !v && setDialogo(null)}
        titulo={dialogo ? `${dialogo.tipo === "acrescentar" ? "Acrescentar" : "Reduzir"} · ${ROTULO_DO_GRUPO[dialogo.grupo].plural.toLowerCase()}` : ""}
        descricao={dialogo?.tipo === "reduzir" ? "O recurso escolhido é desativado, não apagado." : "Os novos recursos nascem livres e em serviço."}
      >
        {dados && dialogo?.tipo === "acrescentar" && (
          <FormAcrescentar grupo={dialogo.grupo} dados={dados} fechar={() => setDialogo(null)} aoConcluir={aoConcluir} />
        )}
        {dados && dialogo?.tipo === "reduzir" && (
          <FormReduzir grupo={dialogo.grupo} dados={dados} fechar={() => setDialogo(null)} aoConcluir={aoConcluir} />
        )}
      </Dialogo>
    </main>
  );
}
