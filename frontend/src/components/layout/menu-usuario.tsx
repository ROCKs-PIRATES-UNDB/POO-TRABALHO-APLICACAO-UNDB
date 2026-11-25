"use client";

import { DropdownMenu } from "radix-ui";
import { Ellipsis, KeyRound, LogOut, RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { mensagemDeErro } from "@/api/erros";
import { useAuth } from "@/auth/auth-provider";
import { ROTULO_FUNCAO } from "@/auth/permissoes";
import { BotaoAcao } from "@/components/terminal/actions";
import { CampoTexto, Erro } from "@/components/terminal/campos";
import { Dialogo } from "@/components/terminal/dialogo";
import { avisar } from "@/store/avisos";
import { atualizar } from "@/store/terminal-dados";

const MINIMO_SENHA = 12;
const MAXIMO_SENHA = 128;

function FormTrocaDeSenha({ fechar }: { fechar: () => void }) {
  const { trocarSenha } = useAuth();
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [confirmacao, setConfirmacao] = useState("");
  const [tentou, setTentou] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const erroAtual = tentou && !atual ? "Informe a senha atual." : undefined;
  const erroNova =
    tentou && (nova.length < MINIMO_SENHA || nova.length > MAXIMO_SENHA)
      ? `A nova senha deve ter de ${MINIMO_SENHA} a ${MAXIMO_SENHA} caracteres.`
      : tentou && nova === atual
        ? "A nova senha deve ser diferente da atual."
        : undefined;
  const erroConfirmacao = tentou && confirmacao !== nova ? "A confirmação não confere com a nova senha." : undefined;

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    if (enviando) return;
    setTentou(true);
    setErro(null);
    if (!atual || nova.length < MINIMO_SENHA || nova.length > MAXIMO_SENHA || nova === atual || confirmacao !== nova) return;
    setEnviando(true);
    try {
      await trocarSenha(atual, nova);
      avisar("sucesso", "Senha alterada. Os outros acessos foram encerrados.");
      fechar();
    } catch (x) {
      setErro(mensagemDeErro(x, "Não foi possível alterar a senha. Tente novamente."));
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
      <CampoTexto rotulo="Senha atual" type="password" autoComplete="current-password" autoFocus value={atual} onChange={(e) => setAtual(e.target.value)} erro={erroAtual} />
      <CampoTexto
        rotulo="Nova senha"
        type="password"
        autoComplete="new-password"
        value={nova}
        onChange={(e) => setNova(e.target.value)}
        erro={erroNova}
        dica={`De ${MINIMO_SENHA} a ${MAXIMO_SENHA} caracteres, diferente da atual.`}
      />
      <CampoTexto rotulo="Confirmar nova senha" type="password" autoComplete="new-password" value={confirmacao} onChange={(e) => setConfirmacao(e.target.value)} erro={erroConfirmacao} />
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <BotaoAcao variante="ghost" tamanho="lg" onClick={fechar}>
          Cancelar
        </BotaoAcao>
        <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={enviando}>
          {enviando ? "Alterando…" : "Alterar senha"}
        </BotaoAcao>
      </div>
    </form>
  );
}

/** Menu discreto da barra superior: quem está logado, atualizar dados, trocar senha e sair. */
export function MenuUsuario() {
  const { usuario, sair } = useAuth();
  const router = useRouter();
  const [trocando, setTrocando] = useState(false);
  if (!usuario) return null;

  const item =
    "flex cursor-default items-center gap-2.5 rounded-ds-md px-3 py-2 text-sm text-t1 outline-none data-[highlighted]:bg-selected";

  return (
    <>
      <DropdownMenu.Root>
        <DropdownMenu.Trigger asChild>
          <button
            type="button"
            aria-label="Menu do usuário"
            className="flex h-9 items-center gap-2 rounded-ds-lg border border-transparent px-2 text-t2 hover:border-line hover:bg-canvas active:bg-selected data-[state=open]:border-line data-[state=open]:bg-canvas"
          >
            <span className="hidden max-w-40 truncate text-sm text-t1 sm:inline">{usuario.nome}</span>
            <Ellipsis className="size-5" aria-hidden="true" />
          </button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content align="end" sideOffset={6} className="z-50 min-w-64 rounded-ds-lg border border-line bg-surface p-1 shadow-md">
            <DropdownMenu.Label className="flex flex-col px-3 pt-2 pb-2">
              <span className="text-sm font-medium text-t1">{usuario.nome}</span>
              <span className="text-xs text-t3">{ROTULO_FUNCAO[usuario.funcao]}</span>
            </DropdownMenu.Label>
            <DropdownMenu.Separator className="my-1 h-px bg-line" />
            <DropdownMenu.Item className={item} onSelect={() => void atualizar(true)}>
              <RefreshCw className="size-4 text-t2" aria-hidden="true" />
              Atualizar dados
            </DropdownMenu.Item>
            <DropdownMenu.Item className={item} onSelect={() => setTrocando(true)}>
              <KeyRound className="size-4 text-t2" aria-hidden="true" />
              Trocar senha
            </DropdownMenu.Item>
            <DropdownMenu.Item
              className={item}
              onSelect={() => {
                sair();
                router.replace("/login");
              }}
            >
              <LogOut className="size-4 text-t2" aria-hidden="true" />
              Sair
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>

      <Dialogo aberto={trocando} aoMudar={setTrocando} titulo="Trocar senha" descricao="Ao trocar a senha, os outros acessos desta conta são encerrados.">
        <FormTrocaDeSenha fechar={() => setTrocando(false)} />
      </Dialogo>
    </>
  );
}
