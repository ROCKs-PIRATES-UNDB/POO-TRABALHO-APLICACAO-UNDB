import { Suspense } from "react";
import { EsqueletoPagina } from "@/components/layout/esqueleto";
import { FuncionariosView } from "@/components/views/funcionarios-view";

export const metadata = { title: "Funcionários · Terminal Portuário" };

export default function Page() {
  return (
    <Suspense fallback={<EsqueletoPagina />}>
      <FuncionariosView />
    </Suspense>
  );
}
