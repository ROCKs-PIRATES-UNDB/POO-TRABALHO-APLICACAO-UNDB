/**
 * Endereço da API v1. Configurável por `NEXT_PUBLIC_API_URL` (ex.: `https://terminal.exemplo/api/v1`);
 * sem a variável, usa o servidor local de desenvolvimento. O valor não é segredo.
 */
const PADRAO = "http://localhost:8000/api/v1";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL?.trim() || PADRAO).replace(/\/+$/, "");
