import { Suspense } from "react";
import { EsqueletoPagina } from "@/components/layout/esqueleto";
import { CapacidadeView } from "@/components/views/capacidade-view";

export const metadata = { title: "Capacidade · Terminal Portuário" };

export default function Page() {
  return (
    <Suspense fallback={<EsqueletoPagina />}>
      <CapacidadeView />
    </Suspense>
  );
}
