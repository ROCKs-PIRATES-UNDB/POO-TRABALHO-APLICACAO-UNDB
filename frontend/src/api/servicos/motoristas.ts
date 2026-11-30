import { api } from "../cliente";
import type { BuscaDeMotoristaResposta } from "../contrato";

/**
 * Motorista já cadastrado com o documento (`GET /drivers/lookup`), só leitura. Busca EXATA (a API
 * normaliza o documento; não há busca parcial). Documento sem cadastro volta como
 * `{ motorista: null }` com HTTP 200, não como erro. Exige a permissão de registrar chegada.
 */
export const buscarMotoristaPorDocumento = (documento: string, signal?: AbortSignal) =>
  api.get<BuscaDeMotoristaResposta>("/drivers/lookup", { signal, consulta: { documento } });
