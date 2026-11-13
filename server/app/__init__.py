"""Back-end do Terminal Portuário.

Camadas (a seta indica quem pode importar quem):

    api  ->  application  ->  domain
    infrastructure  ->  application, domain

- ``domain``: regras de negócio em Python puro (sem FastAPI, Pydantic nem SQLAlchemy).
- ``application``: casos de uso (uma transação cada) e contratos (portas) da infraestrutura.
- ``infrastructure``: banco de dados, repositórios e Unit of Work.
- ``api``: rotas HTTP, esquemas de entrada e saída e tradução de erros.
- ``core``: configuração, log e tempo, usados por qualquer camada.

A regra de dependência é verificada por ``tests/unit/test_arquitetura.py``.
"""

__version__ = "0.1.0"
