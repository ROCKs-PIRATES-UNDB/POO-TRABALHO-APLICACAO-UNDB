import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { CampoBuscaPlaca } from "./top-bar";

/*
 * Limites: o projeto não tem DOM de teste (jsdom/testing-library). Aqui se verifica a
 * marcação gerada no servidor, a árvore de elementos e o código-fonte. Nada disso prova a
 * interação real no navegador (digitar, Enter, recarregar, "Limpar busca") nem que o build
 * do Next aceita o layout; isso depende de conferência no navegador e de `npm run build`.
 */

const render = (termo: string) =>
  renderToStaticMarkup(CampoBuscaPlaca({ termoAplicado: termo }));

/** Percorre a árvore de elementos (o componente não usa hooks) e devolve os que casam. */
function achar(no: ReactNode, tipo: string, achados: ReactElement<Record<string, unknown>>[] = []) {
  if (Array.isArray(no)) no.forEach((n) => achar(n, tipo, achados));
  else if (isValidElement<Record<string, unknown>>(no)) {
    if (no.type === tipo) achados.push(no);
    achar(no.props.children as ReactNode, tipo, achados);
  }
  return achados;
}
const arvore = (termo: string) => CampoBuscaPlaca({ termoAplicado: termo });

describe("campo de busca por placa (marcação e estrutura)", () => {
  it("renderiza o termo aplicado como valor do campo", () => {
    assert.match(render("ABC1D23"), /<input[^>]*name="q"[^>]*value="ABC1D23"/);
  });

  it("sem termo aplicado o campo fica vazio e mostra o placeholder", () => {
    const out = render("");
    assert.doesNotMatch(out, /value="[^"]+"/);
    assert.match(out, /placeholder="Buscar placa do caminhão"/);
  });

  it("o campo não é controlado nem travado (defaultValue, sem readOnly/disabled)", () => {
    const [input] = achar(arvore("ABC1D23"), "input");
    assert.equal(input.props.defaultValue, "ABC1D23");
    assert.equal(input.props.value, undefined);
    assert.equal(input.props.readOnly, undefined);
    assert.equal(input.props.disabled, undefined);
  });

  it("o formulário é GET para /fila e envia só `q`", () => {
    const [form] = achar(arvore("ABC1D23"), "form");
    assert.equal(form.props.action, "/fila");
    assert.equal(form.props.method, undefined); // GET: a pesquisa vai para a URL
    assert.deepEqual(
      achar(form, "input").map((c) => c.props.name),
      ["q"],
    );
    assert.doesNotMatch(render("ABC1D23"), /type="hidden"/);
  });

  it("a key do campo acompanha o termo (o React remonta quando a key muda)", () => {
    const chave = (t: string) => achar(arvore(t), "input")[0].key;
    assert.equal(chave("ABC1D23"), "ABC1D23");
    assert.notEqual(chave("ABC1D23"), chave(""));
  });
});

describe("fronteira Suspense da busca na barra superior (verificação de código-fonte)", () => {
  const fonte = readFileSync(new URL("./top-bar.tsx", import.meta.url), "utf8");
  const inicioLeitura = fonte.indexOf("function BuscaPlacaDaUrl()");
  const inicioBarra = fonte.indexOf("export function TopBar()");
  const leitura = fonte.slice(inicioLeitura, inicioBarra);
  const barra = fonte.slice(inicioBarra);

  it("useSearchParams é chamado uma única vez, no componente isolado, e não na TopBar", () => {
    assert.ok(inicioLeitura > 0 && inicioBarra > inicioLeitura);
    assert.equal(fonte.match(/useSearchParams\(\)\.get\(/g)?.length, 1); // só chamadas, não o comentário
    assert.match(leitura, /useSearchParams\(\)\.get\("q"\) \?\? ""/);
    assert.match(leitura, /<CampoBuscaPlaca termoAplicado=\{termoAplicado\} \/>/);
    assert.doesNotMatch(barra, /useSearchParams/);
  });

  it("a TopBar envolve o componente isolado em Suspense com o campo vazio de fallback", () => {
    assert.match(
      barra,
      /<Suspense fallback=\{<CampoBuscaPlaca termoAplicado="" \/>\}>\s*<BuscaPlacaDaUrl \/>\s*<\/Suspense>/,
    );
  });

  it("md+: margem direita de 24 px (alinha o último item à do conteúdo) e logo da M11 preservado", () => {
    assert.match(barra, /<header className="[^"]*\bpx-4\b[^"]*\bmd:pr-6\b/);
    assert.match(barra, /md:ml-\[17px\]/);
  });
});
