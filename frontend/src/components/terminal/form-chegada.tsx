"use client";

import { useRouter } from "next/navigation";
import { Info } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { motoristasApi } from "@/api";
import { useAuth } from "@/auth/auth-provider";
import { ROTULO_FUNCAO } from "@/auth/permissoes";
import { ContextPanel } from "@/components/layout/context-panel";
import { sugestoesDeDescricao } from "@/lib/descricoes-de-carga";
import { CARACTERISTICAS, etapaInicialEsperada } from "@/lib/etapas";
import {
  BuscaDeMotorista,
  TEXTO_DO_AVISO,
  avisoVigente,
  comNomeDoCadastro,
  nomeAposMudarDocumento,
  nomeConformeCadastro,
  chaveDoDocumento,
  type NomeDoCadastro,
  type ResultadoDaBusca,
} from "@/lib/motorista-por-documento";
import { erroDaChegada, mensagemVigenteDaChegada, type ErroDaChegada } from "@/lib/erro-da-chegada";
import { etapaLonga, rotuloCaracteristica } from "@/lib/terminal";
import { motoristaIdDaPlaca } from "@/lib/transportadoras-do-motorista";
import { montarHref } from "@/lib/terminal-contexto";
import { avisoDoDocumento, formatarDocumento } from "@/lib/documento";
import {
  LIMITES_TEXTO,
  ORDEM_CAMPOS,
  dicaDaPlaca,
  normalizarPlaca,
  normalizarPlacaEstrita,
  validarNovaOperacao,
  type CampoNovaOperacao,
} from "@/lib/validacao";
import type { NovaOperacao } from "@/store/acoes";
import { avisar } from "@/store/avisos";
import { useAcoes, useTerminal } from "@/store/use-terminal";
import type { CaracteristicaCarga, TipoOperacao } from "@/types/terminal";
import { BotaoAcao } from "./actions";
import { CampoComSugestoes } from "./campo-com-sugestoes";
import { CampoTexto, Erro, Escolha, GrupoEscolha } from "./campos";
import { useDescricoesDeCarga } from "./use-descricoes-de-carga";
import { useTransportadorasDoMotorista } from "./use-transportadoras-do-motorista";

interface Rascunho {
  placa: string;
  nome_motorista: string;
  documento_motorista: string;
  transportadora: string;
  tipo: TipoOperacao | "";
  descricao_carga: string;
  caracteristicas: CaracteristicaCarga[];
  documentacao_regular: boolean;
  exige_inspecao: boolean;
}

const VAZIO: Rascunho = {
  placa: "",
  nome_motorista: "",
  documento_motorista: "",
  transportadora: "",
  tipo: "",
  descricao_carga: "",
  caracteristicas: [],
  documentacao_regular: false,
  exige_inspecao: false,
};

const FECHAR = "/dashboard";

/**
 * Painel lateral "Registrar chegada" (Painel). As regras (estado inicial, reaproveitamento do
 * caminhão pela placa, do motorista pelo documento, responsável) são do servidor; aqui só se
 * coletam os dados e se mostra o resultado.
 * O layout do formulário é HIPÓTESE de design: o Figma aprovado não tem a tela.
 *
 * Ao sair do campo Documento, o motorista já cadastrado com esse documento (busca exata) preenche o
 * nome; o nome do cadastro prevalece sobre o digitado. É só apoio: a regra de cadastro (D4-M) é do
 * servidor, que continua decidindo no registro da chegada.
 *
 * Com o motorista identificado (pelo documento, ou pela placa de um caminhão já conhecido), as
 * transportadoras do histórico dele aparecem como SUGESTÃO no campo Transportadora, que segue livre.
 */
export function FormChegada() {
  const router = useRouter();
  const dados = useTerminal();
  const { usuario, pode } = useAuth();
  const { executar } = useAcoes();
  const formId = useId();
  const [d, setD] = useState<Rascunho>(VAZIO);
  const [tocados, setTocados] = useState<Set<CampoNovaOperacao>>(new Set());
  const [tentou, setTentou] = useState(false);
  const [erroEnvio, setErroEnvio] = useState<ErroDaChegada | null>(null);
  const [enviando, setEnviando] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  // Nome que veio do cadastro (autopreenchimento) e o rascunho vigente para a resposta assíncrona.
  const [origemDoNome, setOrigemDoNome] = useState<NomeDoCadastro | null>(null);
  // Motorista identificado (id do cadastro): origem das sugestões de transportadora.
  const [motoristaId, setMotoristaId] = useState<string | null>(null);
  const rascunhoAtual = useRef(d);
  useEffect(() => {
    rascunhoAtual.current = d;
  }, [d]);
  // Uma consulta por vez; ao sair do formulário nada do que está a caminho vale (ver o controlador).
  const busca = useRef<BuscaDeMotorista | null>(null);
  useEffect(() => {
    const controlador = new BuscaDeMotorista(
      motoristasApi.buscarMotoristaPorDocumento,
      () => rascunhoAtual.current.documento_motorista,
      ({ motorista }: ResultadoDaBusca) => {
        setMotoristaId(motorista?.id ?? null);
        if (!motorista) {
          setOrigemDoNome(null);
          return;
        }
        const aplicado = nomeConformeCadastro(rascunhoAtual.current.nome_motorista, motorista.nome);
        setD((a) => comNomeDoCadastro(a, aplicado.nome));
        setOrigemDoNome(aplicado);
      },
    );
    busca.current = controlador;
    return () => {
      controlador.invalidar();
      busca.current = null;
    };
  }, []);

  const sujo = JSON.stringify(d) !== JSON.stringify(VAZIO);
  const erros = useMemo(() => validarNovaOperacao(d), [d]);
  // Um conflito de placa (já há operação ativa) deixa de valer assim que a placa digitada muda.
  const erroGeral = mensagemVigenteDaChegada(erroEnvio, d.placa);
  const erroDe = (c: CampoNovaOperacao) => (tentou || tocados.has(c) ? erros[c] : undefined);

  // Atalho de preenchimento: caminhão com operação ativa na mesma placa (o servidor reaproveita o cadastro).
  const conhecido = useMemo(() => {
    const alvo = normalizarPlaca(d.placa);
    return alvo ? (dados?.terminal.operacoes.find((o) => o.caminhao.placa === alvo)?.caminhao ?? null) : null;
  }, [dados, d.placa]);

  const set = <K extends keyof Rascunho>(campo: K, valor: Rascunho[K]) => setD((a) => ({ ...a, [campo]: valor }));
  const tocar = (c: CampoNovaOperacao) => setTocados((t) => new Set(t).add(c));
  const campoTexto = (c: Exclude<CampoNovaOperacao, "tipo" | "caracteristicas">) => ({
    value: d[c],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => set(c, e.target.value),
    onBlur: () => tocar(c),
    erro: erroDe(c),
    "data-campo": c,
    maxLength: LIMITES_TEXTO[c],
  });

  /**
   * Ao sair do campo, a placa volta na forma canônica do servidor (maiúsculas, sem separadores; símbolos inválidos ficam para a validação recusar).
   * Com caminhão já conhecido, completa o que ainda estiver vazio.
   */
  const aoSairDaPlaca = () => {
    tocar("placa");
    if (!d.placa.trim()) return;
    setD((a) => ({
      ...a,
      placa: normalizarPlacaEstrita(a.placa),
      ...(conhecido && {
        nome_motorista: a.nome_motorista || conhecido.motorista.nome,
        documento_motorista: a.documento_motorista || conhecido.motorista.documento,
        transportadora: a.transportadora || conhecido.transportadora.nome,
      }),
    }));
    // O caminhão conhecido traz o id do motorista: dispensa nova consulta. Só vale se o documento do
    // formulário é o dele (a transportadora preenchida pela placa não é tocada; as sugestões só ajudam a trocá-la).
    const idDaPlaca = motoristaIdDaPlaca(conhecido, d.documento_motorista || conhecido?.motorista.documento || "");
    if (idDaPlaca) setMotoristaId(idDaPlaca);
  };

  /** Documento alterado: o resultado anterior não vale mais e o nome escrito por ele sai. */
  const aoMudarDocumento = (e: React.ChangeEvent<HTMLInputElement>) => {
    const valor = formatarDocumento(e.target.value);
    busca.current?.invalidar();
    setMotoristaId(null);
    setD((a) => ({
      ...a,
      documento_motorista: valor,
      nome_motorista: nomeAposMudarDocumento(a.nome_motorista, origemDoNome),
    }));
    setOrigemDoNome(null);
  };

  /** Ao sair do campo (não a cada tecla): procura o motorista pelo documento, se puder registrar. */
  const aoSairDoDocumento = () => {
    tocar("documento_motorista");
    if (pode("registrar_chegada")) busca.current?.consultar(d.documento_motorista);
  };

  const aviso = avisoVigente(d.nome_motorista, origemDoNome);
  const transportadorasSugeridas = useTransportadorasDoMotorista(motoristaId, pode("registrar_chegada"));
  const descricoesSugeridas = sugestoesDeDescricao(
    useDescricoesDeCarga(pode("registrar_chegada")),
    d.descricao_carga,
  );

  const alternarCaracteristica = (c: CaracteristicaCarga) =>
    setD((a) => {
      const tem = a.caracteristicas.includes(c);
      // "comum" exclui as demais: regra do back-end (`Carga.__post_init__`); o formulário a aplica na escolha.
      const proximas = tem
        ? a.caracteristicas.filter((x) => x !== c)
        : c === "comum"
          ? ["comum" as const]
          : [...a.caracteristicas.filter((x) => x !== "comum"), c];
      return { ...a, caracteristicas: proximas };
    });

  const etapaPendente = etapaLonga(etapaInicialEsperada(false, false));
  const etapaRegular = etapaLonga(etapaInicialEsperada(true, d.exige_inspecao));
  const etapaInicial = d.documentacao_regular ? etapaRegular : etapaPendente;

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    if (enviando) return;
    setTentou(true);
    setErroEnvio(null);
    if (Object.keys(erros).length) {
      const primeiro = ORDEM_CAMPOS.find((c) => erros[c]);
      formRef.current?.querySelector<HTMLElement>(`[data-campo="${primeiro}"]`)?.focus();
      return;
    }
    setEnviando(true);
    try {
      const nova: NovaOperacao = {
        nome_motorista: d.nome_motorista,
        documento_motorista: chaveDoDocumento(d.documento_motorista),
        placa: d.placa,
        transportadora: d.transportadora,
        descricao_carga: d.descricao_carga,
        caracteristicas: d.caracteristicas,
        tipo: d.tipo as TipoOperacao,
        documentacao_regular: d.documentacao_regular,
        exige_inspecao: d.documentacao_regular && d.exige_inspecao,
      };
      const r = await executar({ tipo: "criar-operacao", dados: nova });
      const placa = normalizarPlaca(d.placa);
      avisar("sucesso", r.mensagem, {
        rotulo: "Abrir caminhão",
        href: montarHref("/fila", { caminhao: placa }),
      });
      router.push(FECHAR, { scroll: false });
    } catch (x) {
      setEnviando(false);
      setErroEnvio(erroDaChegada(x, d.placa, "Não foi possível registrar a chegada. Tente novamente."));
    }
  }

  return (
    <ContextPanel rotulo="Registrar chegada" fecharHref={FECHAR} fecharComEsc={!sujo}>
      <header className="flex flex-col gap-1">
        <h2 className="text-xl font-semibold text-t1">Registrar chegada</h2>
        <p className="text-sm text-t2">
          Informe os dados do caminhão. A data e a hora da chegada são registradas automaticamente.
        </p>
      </header>

      {erroGeral && (
        <div role="alert">
          <Erro>{erroGeral}</Erro>
        </div>
      )}

      <form ref={formRef} id={formId} noValidate onSubmit={enviar} className="flex flex-1 flex-col gap-4">
        <CampoTexto
          rotulo="Placa"
          placeholder="AAA-1A23"
          autoFocus
          autoCapitalize="characters"
          autoComplete="off"
          spellCheck={false}
          className="font-mono uppercase"
          dica={dicaDaPlaca(d.placa)}
          {...campoTexto("placa")}
          onBlur={aoSairDaPlaca}
        />
        {conhecido && (
          <p className="-mt-2 flex items-start gap-1.5 rounded-ds-lg bg-selected px-3 py-2 text-xs text-t1">
            <Info className="mt-px size-3.5 shrink-0 text-brand" aria-hidden="true" />
            <span>
              Caminhão com operação em andamento ({conhecido.motorista.nome}, {conhecido.transportadora.nome}).
              O servidor reaproveita o cadastro do caminhão e do motorista (pelo documento).
            </span>
          </p>
        )}
        <CampoTexto
          rotulo="Motorista"
          autoComplete="off"
          dica={
            aviso && (
              <span className="inline-flex items-start gap-1">
                <Info className="mt-px size-3.5 shrink-0 text-brand" aria-hidden="true" />
                <span>{TEXTO_DO_AVISO[aviso]}</span>
              </span>
            )
          }
          {...campoTexto("nome_motorista")}
        />
        <CampoTexto
          rotulo="Documento do motorista"
          placeholder="CPF ou CNH"
          autoComplete="off"
          dica={avisoDoDocumento(d.documento_motorista)}
          {...campoTexto("documento_motorista")}
          onChange={aoMudarDocumento}
          onBlur={aoSairDoDocumento}
        />
        <CampoComSugestoes
          rotulo="Transportadora"
          autoComplete="off"
          sugestoes={transportadorasSugeridas}
          aoEscolher={(nome) => set("transportadora", nome)}
          {...campoTexto("transportadora")}
        />

        <GrupoEscolha legenda="Operação" erro={erroDe("tipo")} className="sm:flex-row sm:[&>*]:flex-1">
          {(["descarga", "carga"] as const).map((t, i) => (
            <Escolha
              key={t}
              tipo="radio"
              name={`${formId}-tipo`}
              rotulo={t === "carga" ? "Carga" : "Descarga"}
              checked={d.tipo === t}
              onChange={() => set("tipo", t)}
              onBlur={() => tocar("tipo")}
              data-campo={i === 0 ? "tipo" : undefined}
            />
          ))}
        </GrupoEscolha>

        <CampoComSugestoes
          rotulo="Descrição da carga"
          placeholder="Ex.: Paletes de bebidas"
          autoComplete="off"
          sugestoes={descricoesSugeridas}
          aoEscolher={(texto) => set("descricao_carga", texto)}
          {...campoTexto("descricao_carga")}
        />

        <GrupoEscolha legenda="Características da carga" erro={erroDe("caracteristicas")}>
          {CARACTERISTICAS.map((c, i) => {
            return (
              <Escolha
                key={c}
                tipo="checkbox"
                rotulo={rotuloCaracteristica(c)}
                checked={d.caracteristicas.includes(c)}
                onChange={() => alternarCaracteristica(c)}
                onBlur={() => tocar("caracteristicas")}
                data-campo={i === 0 ? "caracteristicas" : undefined}
              />
            );
          })}
        </GrupoEscolha>

        <GrupoEscolha legenda="Documentação">
          <Escolha
            tipo="radio"
            name={`${formId}-doc`}
            rotulo="A conferir na recepção"
            descricao={`Segue para ${etapaPendente.toLowerCase()}.`}
            checked={!d.documentacao_regular}
            onChange={() => setD((a) => ({ ...a, documentacao_regular: false, exige_inspecao: false }))}
          />
          <Escolha
            tipo="radio"
            name={`${formId}-doc`}
            rotulo="Já conferida e regular"
            descricao={`Segue para ${etapaRegular.toLowerCase()}.`}
            checked={d.documentacao_regular}
            onChange={() => set("documentacao_regular", true)}
          />
          {d.documentacao_regular && (
            <Escolha
              tipo="checkbox"
              rotulo="Exige inspeção"
              descricao="O caminhão passa pela inspeção antes de entrar."
              checked={d.exige_inspecao}
              onChange={(e) => set("exige_inspecao", e.target.checked)}
            />
          )}
        </GrupoEscolha>

        <div className="mt-auto flex flex-col gap-3 border-t border-line pt-3">
          <dl className="flex flex-col gap-0.5 text-xs text-t2">
            <div className="flex justify-between gap-3">
              <dt>Etapa inicial</dt>
              <dd className="font-medium text-t1">{etapaInicial}</dd>
            </div>
            {usuario && (
              <div className="flex justify-between gap-3">
                <dt>Registrado por</dt>
                <dd className="font-medium text-t1">
                  {usuario.nome} · {ROTULO_FUNCAO[usuario.funcao]}
                </dd>
              </div>
            )}
          </dl>
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <BotaoAcao variante="ghost" tamanho="lg" onClick={() => router.push(FECHAR, { scroll: false })}>
              Cancelar
            </BotaoAcao>
            <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={enviando || !pode("registrar_chegada")}>
              {enviando ? "Registrando…" : "Registrar chegada"}
            </BotaoAcao>
          </div>
        </div>
      </form>
    </ContextPanel>
  );
}
