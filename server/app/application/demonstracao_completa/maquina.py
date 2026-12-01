"""A "máquina" da carga: os casos de uso reais ligados ao relógio simulado.

Nenhuma regra de operação é repetida aqui. Cada passo da carga chama o mesmo caso de uso que a API
chama, com o funcionário certo como responsável, de modo que permissões, transições, alocação,
histórico imutável e invariantes valem como em produção. Este módulo só guarda as ligações e dois
auxiliares de consulta (identificar recursos pelo código e escolher a vaga de uma entrada).
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from app.application.casos_de_uso import (
    AlterarInterdicao,
    AlterarManutencao,
    AutorizarEntrada,
    CancelarOperacao,
    ConsultarOperacao,
    FinalizarOperacao,
    IniciarOperacao,
    InterromperOperacao,
    LiberarCaminhao,
    ListarOpcoesDeEntrada,
    ListarRecursos,
    RegistrarChegada,
    RegistrarInspecao,
    RegistrarOcorrencia,
    ResolverOcorrencia,
    ValidarDocumentacao,
)
from app.application.demonstracao_completa.catalogo import CargaDeDemonstracao
from app.application.demonstracao_completa.linha_do_tempo import ErroDaDemonstracao, LinhaDoTempo
from app.application.unidade_de_trabalho import FabricaDeUnidadeDeTrabalho
from app.domain.recursos import Recursos
from app.domain.tipos import CaracteristicaCarga as C

AREAS_COMUNS = ("Pátio A", "Pátio B")


class Maquina:
    def __init__(
        self,
        fabrica: FabricaDeUnidadeDeTrabalho,
        linha: LinhaDoTempo,
        funcionarios: Mapping[str, UUID],
    ) -> None:
        relogio = linha.relogio
        self._fabrica = fabrica
        self._funcionarios = dict(funcionarios)
        self.chegada = RegistrarChegada(fabrica, relogio)
        self.documentacao = ValidarDocumentacao(fabrica, relogio)
        self.inspecao = RegistrarInspecao(fabrica, relogio)
        self.opcoes_de_entrada = ListarOpcoesDeEntrada(fabrica)
        self.entrada = AutorizarEntrada(fabrica, relogio)
        self.iniciar = IniciarOperacao(fabrica, relogio)
        self.interromper = InterromperOperacao(fabrica, relogio)
        self.cancelar = CancelarOperacao(fabrica, relogio)
        self.finalizar = FinalizarOperacao(fabrica, relogio)
        self.liberar = LiberarCaminhao(fabrica, relogio)
        self.ocorrencia = RegistrarOcorrencia(fabrica, relogio)
        self.resolver = ResolverOcorrencia(fabrica, relogio)
        self.manutencao = AlterarManutencao(fabrica, relogio)
        self.interdicao = AlterarInterdicao(fabrica, relogio)
        self.consultar = ConsultarOperacao(fabrica)
        self._listar_recursos = ListarRecursos(fabrica)

    # --- quem ----------------------------------------------------------------------------------
    def quem(self, chave: str) -> UUID:
        try:
            return self._funcionarios[chave]
        except KeyError as erro:  # defeito do roteiro, nunca de dados do usuário
            raise ErroDaDemonstracao(
                f"Funcionário de demonstração desconhecido: {chave}."
            ) from erro

    # --- recursos pelo código ------------------------------------------------------------------
    def recursos(self) -> Recursos:
        return self._listar_recursos.executar()

    def id_da_vaga(self, codigo: str) -> UUID:
        return next(v.id for v in self.recursos().vagas if v.codigo == codigo)

    def id_da_doca(self, codigo: str) -> UUID:
        return next(d.id for d in self.recursos().docas if d.codigo == codigo)

    def id_do_equipamento(self, nome: str) -> UUID:
        return next(e.id for e in self.recursos().equipamentos if e.nome == nome)

    def id_da_area(self, nome: str) -> UUID:
        return next(a.id for a in self.recursos().areas if a.nome == nome)

    # --- entrada no pátio ----------------------------------------------------------------------
    def escolher_vaga(
        self,
        operacao_id: UUID,
        responsavel: str,
        carga: CargaDeDemonstracao,
        *,
        preferida: str | None = None,
        indice: int = 0,
    ) -> UUID:
        """A vaga da entrada: a pedida (se estiver disponível) ou uma entre as adequadas.

        A disponibilidade e o motivo de cada recusa são os do próprio terminal
        (``ListarOpcoesDeEntrada``). Sem preferência, carga refrigerada fica na área refrigerada,
        perigosa na área autorizada e as demais nos pátios comuns, alternando entre as livres.
        """
        opcoes = self.opcoes_de_entrada.executar(operacao_id, self.quem(responsavel))
        if preferida is not None:
            escolhida = next((o for o in opcoes if o.codigo == preferida), None)
            if escolhida is None or not escolhida.disponivel:
                motivo = "inexistente" if escolhida is None else escolhida.motivo
                raise ErroDaDemonstracao(f"Vaga {preferida} indisponível para a entrada: {motivo}.")
            return escolhida.vaga_id
        if C.REFRIGERADA in carga.caracteristicas:
            areas: tuple[str, ...] = ("Câmara fria",)
        elif C.PERIGOSA in carga.caracteristicas:
            areas = ("Área de perigosos",)
        else:
            areas = AREAS_COMUNS
        livres = [o for o in opcoes if o.disponivel and o.area in areas]
        if not livres:
            raise ErroDaDemonstracao("Nenhuma vaga adequada livre para a entrada de demonstração.")
        return livres[indice % len(livres)].vaga_id
