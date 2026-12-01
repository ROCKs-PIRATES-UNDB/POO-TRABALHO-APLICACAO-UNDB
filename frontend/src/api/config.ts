/**
 * Endereço da API v1, definido por `NEXT_PUBLIC_API_URL` (ex.: `https://terminal.exemplo/api/v1`).
 *
 * Variáveis `NEXT_PUBLIC_*` são **incorporadas ao bundle no `next build`**: o valor vigente na hora
 * do build é o que o navegador usa, e mudá-la depois exige novo build. Por isso:
 *  - em **desenvolvimento e testes** (`next dev`, `npm test`), sem a variável vale o servidor local
 *    padrão, para não atrapalhar quem só clonou o projeto;
 *  - em **build de produção** a variável é obrigatória: sem ela o build falha, em vez de gerar um
 *    site que aponta em silêncio para `localhost`.
 * O valor não é segredo (fica visível no navegador). Veja `.env.example`.
 */
export const URL_PADRAO_DE_DESENVOLVIMENTO = "http://localhost:8000/api/v1";

export function resolverUrlDaApi(valor: string | undefined, producao: boolean): string {
  const texto = valor?.trim() ?? "";
  if (!texto) {
    if (producao) {
      throw new Error(
        "NEXT_PUBLIC_API_URL não está definida. Ela precisa existir no momento do `next build` " +
          "(ex.: https://api.seu-dominio/api/v1). Veja frontend/.env.example.",
      );
    }
    return URL_PADRAO_DE_DESENVOLVIMENTO;
  }
  let url: URL;
  try {
    url = new URL(texto);
  } catch {
    throw new Error(`NEXT_PUBLIC_API_URL inválida (esperava uma URL absoluta http/https): "${texto}"`);
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(`NEXT_PUBLIC_API_URL deve usar http ou https: "${texto}"`);
  }
  return texto.replace(/\/+$/, "");
}

// Acessos literais a `process.env.*`: o Next só substitui o valor no bundle assim.
export const API_URL = resolverUrlDaApi(
  process.env.NEXT_PUBLIC_API_URL,
  process.env.NODE_ENV === "production",
);
