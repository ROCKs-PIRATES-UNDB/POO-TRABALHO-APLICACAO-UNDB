"""Casos de uso da B5 e da B6: triagem, entrada no pátio, execução (e a consulta).

Cada caso de uso é uma classe com ``executar(comando)``: abre UMA unidade de trabalho, lê o que
precisa, decide no domínio (pela porta única), grava e termina com ``confirmar_se_consistente``
(nunca ``commit()`` direto: um teste de arquitetura confere). Não importam FastAPI nem
SQLAlchemy; recebem a fábrica de unidades de trabalho e o relógio.

A B6 (``execucao.py``) acrescenta alocação, início/retomada, interrupção, cancelamento, finalização
e liberação.
"""

from app.application.casos_de_uso.autorizar_entrada import (
    AutorizarEntrada,
    ComandoAutorizarEntrada,
    ListarOpcoesDeEntrada,
    OpcaoDeVaga,
)
from app.application.casos_de_uso.capacidade import (
    AdicionarDocas,
    AdicionarEquipamentos,
    AdicionarVagas,
    ComandoAdicionarDocas,
    ComandoAdicionarEquipamentos,
    ComandoAdicionarVagas,
    ComandoDesativarRecurso,
    DesativarRecurso,
    ResultadoDaCapacidade,
)
from app.application.casos_de_uso.consultar_operacao import (
    ConsultarOperacao,
    ListarDetalhesDasOperacoesAtivas,
)
from app.application.casos_de_uso.consultas import (
    ConsultarMotoristaPorDocumento,
    FinalizadasNoPeriodo,
    ListarDescricoesDeCarga,
    ListarOcorrencias,
    ListarOperacoes,
    ListarOperacoesAnteriores,
    ListarRecursos,
    ListarTransportadorasDoMotorista,
    ObterCapacidade,
    ObterFila,
    ObterFinalizadasNoPeriodo,
    ObterPainel,
    ObterRelatorio,
    Painel,
    ProdutividadePorTipo,
    Relatorio,
    ResumoDeRecursos,
)
from app.application.casos_de_uso.execucao import (
    CancelarOperacao,
    ComandoCancelar,
    ComandoDaOperacao,
    ComandoInterromper,
    FinalizarOperacao,
    IniciarOperacao,
    InterromperOperacao,
    LiberarCaminhao,
    PrevisaoDeAlocacao,
    ResultadoDoInicio,
)
from app.application.casos_de_uso.ocorrencias import (
    ComandoRegistrarOcorrencia,
    ComandoResolverOcorrencia,
    RegistrarOcorrencia,
    ResolverOcorrencia,
)
from app.application.casos_de_uso.recursos_admin import (
    AlterarInterdicao,
    AlterarManutencao,
    ComandoInterdicao,
    ComandoManutencao,
)
from app.application.casos_de_uso.registrar_chegada import (
    ComandoRegistrarChegada,
    DadosDoMotorista,
    RegistrarChegada,
    ResultadoDaChegada,
)
from app.application.casos_de_uso.registrar_inspecao import (
    ComandoRegistrarInspecao,
    RegistrarInspecao,
)
from app.application.casos_de_uso.validar_documentacao import (
    ComandoValidarDocumentacao,
    ValidarDocumentacao,
)
from app.application.casos_de_uso.visao import VisaoDaOperacao

__all__ = [
    "AdicionarDocas",
    "AdicionarEquipamentos",
    "AdicionarVagas",
    "ComandoAdicionarDocas",
    "ComandoAdicionarEquipamentos",
    "ComandoAdicionarVagas",
    "ComandoDesativarRecurso",
    "DesativarRecurso",
    "ObterCapacidade",
    "ResultadoDaCapacidade",
    "AlterarInterdicao",
    "ConsultarMotoristaPorDocumento",
    "ListarTransportadorasDoMotorista",
    "AlterarManutencao",
    "ComandoInterdicao",
    "ComandoManutencao",
    "ComandoRegistrarOcorrencia",
    "ComandoResolverOcorrencia",
    "FinalizadasNoPeriodo",
    "ListarOcorrencias",
    "ListarOperacoes",
    "ListarOperacoesAnteriores",
    "ListarRecursos",
    "ObterFila",
    "ObterFinalizadasNoPeriodo",
    "ObterPainel",
    "ObterRelatorio",
    "ProdutividadePorTipo",
    "Painel",
    "RegistrarOcorrencia",
    "Relatorio",
    "ResolverOcorrencia",
    "ResumoDeRecursos",
    "AutorizarEntrada",
    "CancelarOperacao",
    "ComandoAutorizarEntrada",
    "ListarOpcoesDeEntrada",
    "OpcaoDeVaga",
    "ComandoCancelar",
    "ComandoDaOperacao",
    "ComandoInterromper",
    "FinalizarOperacao",
    "IniciarOperacao",
    "InterromperOperacao",
    "LiberarCaminhao",
    "PrevisaoDeAlocacao",
    "ResultadoDoInicio",
    "ComandoRegistrarChegada",
    "ComandoRegistrarInspecao",
    "ComandoValidarDocumentacao",
    "ConsultarOperacao",
    "ListarDescricoesDeCarga",
    "ListarDetalhesDasOperacoesAtivas",
    "DadosDoMotorista",
    "RegistrarChegada",
    "RegistrarInspecao",
    "ResultadoDaChegada",
    "ValidarDocumentacao",
    "VisaoDaOperacao",
]
