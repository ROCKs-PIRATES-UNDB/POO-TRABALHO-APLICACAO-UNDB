#!/usr/bin/env node
/**
 * Gera `src/api/contrato.ts` a partir de `server/docs/openapi-v1.json`.
 * Uso: `npm run contrato` (grava) ou `npm run contrato -- --verificar` (falha se estiver defasado).
 * Os tipos do contrato nunca são digitados à mão: mudou o OpenAPI, rode o gerador.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const aqui = dirname(fileURLToPath(import.meta.url));
const origem = resolve(aqui, process.env.OPENAPI_JSON ?? "../../server/docs/openapi-v1.json");
const destino = resolve(aqui, "../src/api/contrato.ts");
const spec = JSON.parse(readFileSync(origem, "utf8"));
const esquemas = spec.components.schemas;

const ignorados = new Set(["HTTPValidationError", "ValidationError"]);

function tipo(s) {
  if (s.$ref) return s.$ref.split("/").pop();
  if (s.enum) return s.enum.map((v) => JSON.stringify(v)).join(" | ");
  if (s.anyOf) return s.anyOf.map(tipo).join(" | ");
  if (s.type === "null") return "null";
  if (s.type === "array") {
    const t = tipo(s.items);
    return t.includes(" | ") ? `Array<${t}>` : `${t}[]`;
  }
  if (s.type === "object") {
    return s.additionalProperties && typeof s.additionalProperties === "object"
      ? `Record<string, ${tipo(s.additionalProperties)}>`
      : "Record<string, unknown>";
  }
  if (s.type === "integer" || s.type === "number") return "number";
  if (s.type === "boolean") return "boolean";
  if (s.type === "string") return "string";
  throw new Error(`Tipo não suportado: ${JSON.stringify(s)}`);
}

const linhas = [
  "/**",
  " * CONTRATO DA API v1 — GERADO. NÃO EDITE.",
  " * Fonte: server/docs/openapi-v1.json. Para atualizar: `npm run contrato`.",
  " * Instantes (`*_em`, `de`, `ate`) são strings ISO 8601; ids são UUID em string.",
  " */",
  "",
];
for (const nome of Object.keys(esquemas).sort()) {
  if (ignorados.has(nome)) continue;
  const s = esquemas[nome];
  if (s.enum) {
    linhas.push(`export type ${nome} = ${tipo(s)};`, "");
    continue;
  }
  const obrigatorios = new Set(s.required ?? []);
  linhas.push(`export interface ${nome} {`);
  for (const campo of Object.keys(s.properties ?? {}).sort()) {
    linhas.push(`  ${campo}${obrigatorios.has(campo) ? "" : "?"}: ${tipo(s.properties[campo])};`);
  }
  linhas.push("}", "");
}
const saida = linhas.join("\n");

if (process.argv.includes("--verificar")) {
  let atual = "";
  try { atual = readFileSync(destino, "utf8"); } catch {}
  if (atual.replace(/\r\n/g, "\n") !== saida) {
    console.error("src/api/contrato.ts está defasado em relação ao OpenAPI. Rode `npm run contrato`.");
    process.exit(1);
  }
  console.log("Contrato em dia.");
} else {
  writeFileSync(destino, saida);
  console.log(`Gerado ${destino}`);
}
