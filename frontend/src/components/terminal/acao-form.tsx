"use client";

import { Dialog } from "radix-ui";
import { useAuth } from "@/auth/auth-provider";
import { ROTULO_FUNCAO } from "@/auth/permissoes";
import { useExecutando } from "@/store/acoes";
import { BotaoAcao, estiloAcao } from "./actions";

/** "Registrado por Marina Costa · Recepção": o responsável é sempre a pessoa autenticada. */
export function useResponsavel(): string | null {
  const { usuario } = useAuth();
  return usuario ? `${usuario.nome} · ${ROTULO_FUNCAO[usuario.funcao]}` : null;
}

/** Rodapé padrão dos diálogos de ação: responsável, fechar e confirmar. */
export function Rodape({
  responsavel,
  confirmar,
  desabilitado,
  fechar = "Cancelar",
}: {
  responsavel: string | null;
  confirmar: string;
  desabilitado?: boolean;
  /** Rótulo do botão que fecha sem executar ("Voltar" quando "Cancelar" seria ambíguo). */
  fechar?: string;
}) {
  const executando = useExecutando();
  return (
    <div className="flex flex-col gap-3 border-t border-line pt-3">
      {responsavel && (
        <p className="flex justify-between gap-3 text-xs text-t2">
          <span>Registrado por</span>
          <span className="font-medium text-t1">{responsavel}</span>
        </p>
      )}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Dialog.Close className={estiloAcao("ghost", "lg")}>{fechar}</Dialog.Close>
        <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={desabilitado || executando}>
          {executando ? "Enviando…" : confirmar}
        </BotaoAcao>
      </div>
    </div>
  );
}

/** Bloco de informação do diálogo (resultado esperado, recursos alocados, avisos). */
export function Nota({
  children,
  tom = "neutro",
}: {
  children: React.ReactNode;
  tom?: "neutro" | "atencao";
}) {
  return (
    <div
      className={
        tom === "atencao"
          ? "rounded-ds-lg border-[1.5px] border-attention bg-surface p-3 text-sm text-t1"
          : "rounded-ds-lg border border-line bg-canvas p-3 text-sm text-t2"
      }
    >
      {children}
    </div>
  );
}
