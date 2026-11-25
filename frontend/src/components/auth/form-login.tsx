"use client";

import { LogIn } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import { mensagemDeErro } from "@/api/erros";
import { BotaoAcao } from "@/components/terminal/actions";
import { CampoTexto, Erro } from "@/components/terminal/campos";

/** Só aceita retorno para rotas internas (evita redirecionamento para outro site). */
const destinoSeguro = (proximo: string | null) => (proximo && /^\/(?!\/)/.test(proximo) ? proximo : "/dashboard");

export function FormLogin() {
  const { status, entrar, erroRestauracao, tentarRestaurar } = useAuth();
  const router = useRouter();
  const destino = destinoSeguro(useSearchParams().get("proximo"));
  const [login, setLogin] = useState("");
  const [senha, setSenha] = useState("");
  const [tentou, setTentou] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    if (status === "autenticado") router.replace(destino);
  }, [status, destino, router]);

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    if (enviando) return;
    setTentou(true);
    setErro(null);
    if (!login.trim() || !senha) return;
    setEnviando(true);
    try {
      await entrar(login, senha);
      setSenha(""); // a senha não fica no estado depois do login
      router.replace(destino);
    } catch (x) {
      setSenha("");
      setErro(mensagemDeErro(x, "Não foi possível entrar. Tente novamente."));
      setEnviando(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas p-4">
      <div className="flex w-full max-w-sm flex-col gap-6 rounded-ds-lg border border-line bg-surface p-6">
        <header className="flex items-center gap-3">
          <span
            aria-hidden="true"
            className="flex size-9 items-center justify-center rounded-ds-md bg-line-brand text-xs font-semibold text-on-brand"
          >
            TP
          </span>
          <div className="flex flex-col">
            <h1 className="text-lg font-semibold text-t1">Terminal Portuário</h1>
            <p className="text-sm text-t2">Entre com seu acesso para continuar.</p>
          </div>
        </header>

        {(erro || erroRestauracao) && (
          <div role="alert" className="flex flex-col gap-2">
            <Erro>{erro ?? erroRestauracao}</Erro>
            {!erro && erroRestauracao && (
              <BotaoAcao variante="ghost" tamanho="sm" onClick={tentarRestaurar}>
                Tentar novamente
              </BotaoAcao>
            )}
          </div>
        )}

        <form noValidate onSubmit={enviar} className="flex flex-col gap-4">
          <CampoTexto
            rotulo="Login"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
            value={login}
            onChange={(e) => setLogin(e.target.value)}
            erro={tentou && !login.trim() ? "Informe o login." : undefined}
          />
          <CampoTexto
            rotulo="Senha"
            type="password"
            autoComplete="current-password"
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
            erro={tentou && !senha ? "Informe a senha." : undefined}
          />
          <BotaoAcao type="submit" variante="primary" tamanho="lg" disabled={enviando}>
            <LogIn className="size-4" aria-hidden="true" />
            {enviando ? "Entrando…" : "Entrar"}
          </BotaoAcao>
        </form>
      </div>
    </main>
  );
}
