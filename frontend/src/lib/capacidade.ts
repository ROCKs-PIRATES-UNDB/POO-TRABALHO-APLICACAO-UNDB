/**
 * Apoio da tela de capacidade (RF10). Nada aqui decide regra de negócio: as regras (recurso ocupado,
 * em manutenção, em área interditada, limites) são do servidor, que responde 409/422. Estas funções
 * só explicam, ANTES do clique, por que um recurso provavelmente será recusado, e preparam o que a
 * tela exibe.
 */
import type {
  AreaResposta,
  CapacidadeResposta,
  CategoriaEquipamento,
  ContagemResposta,
  DocaStatus,
  EquipamentoStatus,
  RecursosResposta,
  VagaStatus,
} from "@/api/contrato";

/** Grupos de capacidade exibidos, na ordem da tela. `outros` = equipamento sem categoria. */
export type GrupoDeCapacidade = "vagas" | "docas" | "empilhadeiras" | "guindastes" | "outros";

export const ROTULO_DO_GRUPO: Record<GrupoDeCapacidade, { plural: string; singular: string }> = {
  vagas: { plural: "Vagas", singular: "vaga" },
  docas: { plural: "Docas", singular: "doca" },
  empilhadeiras: { plural: "Empilhadeiras", singular: "empilhadeira" },
  guindastes: { plural: "Guindastes", singular: "guindaste" },
  outros: { plural: "Outros equipamentos", singular: "equipamento" },
};

export const CATEGORIA_DO_GRUPO: Partial<Record<GrupoDeCapacidade, CategoriaEquipamento>> = {
  empilhadeiras: "empilhadeira",
  guindastes: "guindaste",
};

export const contagemDoGrupo = (c: CapacidadeResposta, grupo: GrupoDeCapacidade): ContagemResposta =>
  grupo === "outros" ? c.outros_equipamentos : c[grupo];

/** Um candidato à desativação, já com o motivo (se houver) de não poder ser escolhido agora. */
export interface Candidato {
  tipo: "vaga" | "doca" | "equipment";
  id: string;
  rotulo: string;
  /** Área (vaga e doca); equipamento não tem. */
  area: string | null;
  situacao: string;
  /** Preenchido quando o servidor tende a recusar. Vazio = pode escolher. */
  bloqueio: string | null;
}

const SITUACAO: Record<string, string> = {
  LIVRE: "Livre",
  DISPONIVEL: "Disponível",
  OCUPADO: "Ocupado",
  EM_MANUTENCAO: "Em manutenção",
};

function bloqueioDe(estado: string, areaInterditada: boolean): string | null {
  if (estado === "OCUPADO") return "Em uso por uma operação: conclua ou interrompa a operação antes.";
  if (estado === "EM_MANUTENCAO") return "Em manutenção: conclua a manutenção antes.";
  if (areaInterditada) return "Área interditada: reabra a área antes.";
  return null;
}

const vaga = (v: VagaStatus, areas: Map<string, AreaResposta>): Candidato => ({
  tipo: "vaga",
  id: v.id,
  rotulo: `Vaga ${v.codigo}`,
  area: v.area_nome,
  situacao: SITUACAO[v.estado] ?? v.estado,
  bloqueio: bloqueioDe(v.estado, areas.get(v.area_id)?.interditada ?? false),
});

const doca = (d: DocaStatus, areas: Map<string, AreaResposta>): Candidato => ({
  tipo: "doca",
  id: d.id,
  rotulo: `Doca ${d.codigo}`,
  area: d.area_nome,
  situacao: SITUACAO[d.estado] ?? d.estado,
  bloqueio: bloqueioDe(d.estado, areas.get(d.area_id)?.interditada ?? false),
});

const equipamento = (e: EquipamentoStatus): Candidato => ({
  tipo: "equipment",
  id: e.id,
  rotulo: e.nome,
  area: null,
  situacao: SITUACAO[e.estado] ?? e.estado,
  bloqueio: bloqueioDe(e.estado, false),
});

/** Recursos ativos do grupo, os que podem ser desativados primeiro (ordem do servidor dentro de cada bloco). */
export function candidatosDoGrupo(r: RecursosResposta, grupo: GrupoDeCapacidade): Candidato[] {
  const areas = new Map(r.areas.map((a) => [a.id, a]));
  const lista =
    grupo === "vagas"
      ? r.vagas.map((v) => vaga(v, areas))
      : grupo === "docas"
        ? r.docas.map((d) => doca(d, areas))
        : r.equipamentos
            .filter((e) => (grupo === "outros" ? e.categoria === null : e.categoria === CATEGORIA_DO_GRUPO[grupo]))
            .map(equipamento);
  return [...lista.filter((c) => !c.bloqueio), ...lista.filter((c) => c.bloqueio)];
}

/**
 * O candidato escolhido, conferido contra a lista MAIS RECENTE: se o recurso ficou ocupado, entrou
 * em manutenção, saiu da área liberada ou já foi desativado desde a escolha, a escolha deixa de
 * valer (``null``). Guardar só o id e rederivar a cada leitura impede agir sobre um recurso
 * desatualizado, por exemplo repetir uma desativação que o servidor acabou de recusar (409).
 */
export function escolhaVigente(candidatos: Candidato[], escolhidoId: string | null): Candidato | null {
  if (escolhidoId === null) return null;
  return candidatos.find((c) => c.id === escolhidoId && !c.bloqueio) ?? null;
}

/**
 * "3 livres · 1 ocupada · 0 em manutenção", com o gênero do grupo. "Livres" são os que o terminal
 * pode alocar agora; vagas e docas de área interditada aparecem à parte ("2 interditadas"), só
 * quando existem, para a soma fechar com o total.
 */
export function descreverContagem(c: ContagemResposta, feminino: boolean): string {
  const livres = c.livres === 1 ? "livre" : "livres";
  const ocupados = feminino ? (c.ocupados === 1 ? "ocupada" : "ocupadas") : c.ocupados === 1 ? "ocupado" : "ocupados";
  const partes = [`${c.livres} ${livres}`, `${c.ocupados} ${ocupados}`, `${c.em_manutencao} em manutenção`];
  if (c.interditados > 0) {
    const interditados = feminino ? (c.interditados === 1 ? "interditada" : "interditadas") : c.interditados === 1 ? "interditado" : "interditados";
    partes.push(`${c.interditados} ${interditados}`);
  }
  return partes.join(" · ");
}

export const grupoFeminino = (g: GrupoDeCapacidade): boolean => g !== "guindastes" && g !== "outros";

/** Quantidade digitada → número inteiro válido, ou a mensagem do que corrigir. Os limites vêm do servidor. */
export function validarQuantidade(texto: string, maximo: number): { valor: number } | { erro: string } {
  const limpo = texto.trim();
  if (!/^\d+$/.test(limpo)) return { erro: `Informe um número inteiro de 1 a ${maximo}.` };
  const valor = Number(limpo);
  if (valor < 1 || valor > maximo) return { erro: `Informe um número inteiro de 1 a ${maximo}.` };
  return { valor };
}
