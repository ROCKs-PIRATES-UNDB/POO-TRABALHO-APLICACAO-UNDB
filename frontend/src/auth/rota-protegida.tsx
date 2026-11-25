"use client";

/**
 * Protege o conjunto autenticado: sem sessão redireciona ao login (guardando para onde voltar),
 * durante a verificação mostra o estado de carregamento e, com sessão, associa os dados do
 * terminal ao usuário. Proteção de UX: o servidor exige o token em toda rota da API.
 */
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { encerrarDados, iniciarDados } from "@/store/terminal-dados";
import { useAtualizacaoPeriodica } from "@/store/use-terminal";
import { useAuth } from "./auth-provider";

export function RotaProtegida({ children }: { children: React.ReactNode }) {
  const { status, usuario } = useAuth();
  const router = useRouter();
  const caminho = usePathname();

  useEffect(() => {
    if (status === "anonimo") {
      const destino = caminho && caminho !== "/login" ? `?proximo=${encodeURIComponent(caminho)}` : "";
      router.replace(`/login${destino}`);
    }
  }, [status, caminho, router]);

  useEffect(() => {
    if (status === "autenticado" && usuario) iniciarDados(usuario);
    if (status !== "autenticado") encerrarDados();
  }, [status, usuario]);

  useAtualizacaoPeriodica();

  if (status !== "autenticado") {
    return (
      <div
        role="status"
        aria-live="polite"
        aria-busy="true"
        className="flex min-h-screen items-center justify-center bg-canvas text-sm text-t2"
      >
        {status === "carregando" ? "Verificando sessão…" : "Redirecionando para o login…"}
      </div>
    );
  }
  return <>{children}</>;
}
