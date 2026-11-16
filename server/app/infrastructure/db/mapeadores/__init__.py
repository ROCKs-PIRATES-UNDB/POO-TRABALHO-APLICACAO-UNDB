"""Mapeamento entre o domínio (dataclasses puras) e os modelos ORM.

Funções simples, sem estado e sem acesso ao banco: recebem um objeto e devolvem o outro. Ficam
aqui, e não nos repositórios, para que cada regra de tradução (ex.: recurso afetado da ocorrência
vs. quatro colunas) exista em um só lugar e seja testável sozinha.
"""
