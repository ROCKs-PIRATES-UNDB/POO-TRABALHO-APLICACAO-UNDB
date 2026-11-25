import { RotaProtegida } from "@/auth/rota-protegida";
import { AppShell } from "@/components/layout/app-shell";

export default function TerminalLayout({ children }: { children: React.ReactNode }) {
  return (
    <RotaProtegida>
      <AppShell>{children}</AppShell>
    </RotaProtegida>
  );
}
