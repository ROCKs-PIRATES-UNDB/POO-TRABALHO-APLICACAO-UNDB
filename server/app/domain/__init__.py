"""Domínio: regras de negócio em Python puro (etapa B2).

Não importa FastAPI, Starlette, Pydantic, SQLAlchemy nem as camadas ``api``,
``application`` e ``infrastructure`` (verificado em ``tests/unit/test_arquitetura.py``). Também
não lê relógio nem sorteia ids: tudo chega por ``Contexto`` (instante com fuso + gerador de ids).

Mapa dos módulos
----------------
``tipos``          enums (estados, tipos de operação, características da carga, funções...)
``erros``          ``ErroDeDominio`` e subclasses (a API traduz para HTTP na B5)
``contexto``       ``Contexto``: instante e gerador de ids de cada ação
``cadastro``       motorista, transportadora, caminhão, carga, funcionário
``recursos``       área, vaga, doca, equipamento e o conjunto ``Recursos``
``compatibilidade``  única definição de "este recurso serve a esta carga" (ponto das D5/D6)
``fluxo``          máquina de estados (State, por tabela) e ações permitidas por etapa
``registros``      evento, inspeção, ocorrência, interrupção
``operacao``       ``Operacao`` (ciclo de vida) e ``FabricaOperacao`` (Factory)
``alocacao``       escolha e reserva atômica de vaga, doca e equipamento
``fila``           ``PoliticaFila`` (Strategy) e ``FilaAtendimento``
``servico``        ``ServicoDominioTerminal`` (Facade): ponto de entrada das ações
``triagem``        ``ServicoDeTriagem``: chegada, documentação e inspeção (sem recursos)
``permissoes``     ``ServicoComControleDeFuncao`` (Proxy) e ``PoliticaDeFuncoes``
``invariantes``    ``verificar_invariantes`` (testes e conferência de dados lidos do banco)

Persistência, repositórios e API NÃO estão aqui (B3 a B5).
"""
