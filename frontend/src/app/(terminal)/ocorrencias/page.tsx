import { Suspense } from "react";
import { EsqueletoPagina } from "@/components/layout/esqueleto";
import { OcorrenciasView } from "@/components/views/ocorrencias-view";

export const metadata = { title: "Ocorrências · Terminal Portuário" };

export default function Page() {
  return (
    <Suspense fallback={<EsqueletoPagina />}>
      <OcorrenciasView />
    </Suspense>
  );
}
