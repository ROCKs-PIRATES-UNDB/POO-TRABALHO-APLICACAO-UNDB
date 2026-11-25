/**
 * Ambiente mínimo para testar a camada de API fora do navegador (Node): `sessionStorage` falso e
 * `fetch` programável. Sem bibliotecas de teste de interface.
 */
export class ArmazenamentoFalso implements Storage {
  private dados = new Map<string, string>();
  get length() {
    return this.dados.size;
  }
  clear() {
    this.dados.clear();
  }
  getItem(chave: string) {
    return this.dados.get(chave) ?? null;
  }
  key(i: number) {
    return [...this.dados.keys()][i] ?? null;
  }
  removeItem(chave: string) {
    this.dados.delete(chave);
  }
  setItem(chave: string, valor: string) {
    this.dados.set(chave, String(valor));
  }
}

export function instalarJanela(): ArmazenamentoFalso {
  const armazenamento = new ArmazenamentoFalso();
  Object.defineProperty(globalThis, "window", {
    value: { sessionStorage: armazenamento, location: { href: "http://localhost:3000/" } },
    configurable: true,
    writable: true,
  });
  return armazenamento;
}

export interface ChamadaRegistrada {
  url: URL;
  metodo: string;
  cabecalhos: Record<string, string>;
  corpo: unknown;
}

export type Manipulador = (chamada: ChamadaRegistrada) => { status: number; corpo?: unknown } | Promise<{ status: number; corpo?: unknown }>;

/** Substitui `fetch` e devolve as chamadas feitas. `restaurar()` devolve o `fetch` original. */
export function simularFetch(manipulador: Manipulador) {
  const original = globalThis.fetch;
  const chamadas: ChamadaRegistrada[] = [];
  globalThis.fetch = (async (entrada: RequestInfo | URL, init?: RequestInit) => {
    const chamada: ChamadaRegistrada = {
      url: new URL(String(entrada)),
      metodo: init?.method ?? "GET",
      cabecalhos: { ...((init?.headers as Record<string, string> | undefined) ?? {}) },
      corpo: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
    };
    chamadas.push(chamada);
    const r = await manipulador(chamada);
    return new Response(r.corpo === undefined || r.status === 204 ? null : JSON.stringify(r.corpo), {
      status: r.status,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;
  return {
    chamadas,
    restaurar: () => {
      globalThis.fetch = original;
    },
  };
}

export function falharRede() {
  const original = globalThis.fetch;
  globalThis.fetch = (async () => {
    throw new TypeError("fetch failed");
  }) as typeof fetch;
  return () => {
    globalThis.fetch = original;
  };
}
