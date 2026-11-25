import { Suspense } from "react";
import { EsqueletoPagina } from "@/components/layout/esqueleto";
import { RelatorioView } from "@/components/views/relatorio-view";

export const metadata = { title: "Relatórios · Terminal Portuário" };

export default function Page() {
  return (
    <Suspense fallback={<EsqueletoPagina />}>
      <RelatorioView />
    </Suspense>
  );
}
