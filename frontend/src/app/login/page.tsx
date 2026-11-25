import { Suspense } from "react";
import { FormLogin } from "@/components/auth/form-login";

export const metadata = { title: "Entrar · Terminal Portuário" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <FormLogin />
    </Suspense>
  );
}
