import { api } from "../cliente";
import type { BuscaDeMotoristaResposta, TransportadorasDoMotoristaResposta } from "../contrato";

/**
 * Motorista já cadastrado com o documento (`GET /drivers/lookup`), só leitura. Busca EXATA (a API
 * normaliza o documento; não há busca parcial). Documento sem cadastro volta como
 * `{ motorista: null }` com HTTP 200, não como erro. Exige a permissão de registrar chegada.
 */
export const buscarMotoristaPorDocumento = (documento: string, signal?: AbortSignal) =>
  api.get<BuscaDeMotoristaResposta>("/drivers/lookup", { signal, consulta: { documento } });

/**
 * Até 5 transportadoras do histórico do motorista (`GET /drivers/{id}/carriers`), só leitura, para
 * SUGERIR no campo Transportadora. Pelo `id` do motorista (o de `buscarMotoristaPorDocumento`); o
 * documento não viaja de novo. Só operações não canceladas, mais frequentes primeiro. Sem histórico
 * (ou motorista inexistente) volta `{ transportadoras: [] }` com HTTP 200. Exige a permissão de
 * registrar chegada.
 */
export const listarTransportadorasDoMotorista = (motoristaId: string, signal?: AbortSignal) =>
  api.get<TransportadorasDoMotoristaResposta>(`/drivers/${encodeURIComponent(motoristaId)}/carriers`, { signal });
