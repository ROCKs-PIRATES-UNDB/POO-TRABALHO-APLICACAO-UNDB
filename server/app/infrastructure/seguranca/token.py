"""Token de acesso: JWT assinado com HMAC-SHA256 (``PyJWT``).

- O algoritmo é FIXO na leitura (``algorithms=["HS256"]``): um token ``alg: none`` ou assinado com
  outro algoritmo é recusado.
- Emissor (``iss``) e audiência (``aud``) são conferidos; ``sub``, ``iat``, ``exp``, ``jti`` e
  ``sv`` (versão da senha) são obrigatórios.
- A validade NÃO é conferida aqui: ``exp`` volta nas reivindicações e quem chama compara com o
  relógio injetado do sistema (testável e consistente com o resto da aplicação).
- Nenhuma falha vaza detalhe: qualquer problema vira ``ErroDeAutenticacao`` genérico.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt

from app.application.autenticacao import ReivindicacoesDoToken, TokenEmitido
from app.application.erros import ErroDeAutenticacao

ALGORITMO = "HS256"
EMISSOR = "terminal-portuario"
AUDIENCIA = "terminal-portuario-api"


class EmissorDeTokenJwt:
    def __init__(self, segredo: str, validade: timedelta) -> None:
        if len(segredo.strip()) < 32:
            raise ValueError("A chave de assinatura deve ter ao menos 32 caracteres.")
        self._segredo = segredo
        self._validade = validade

    def emitir(
        self, funcionario_id: UUID, versao_da_senha: int, emitido_em: datetime
    ) -> TokenEmitido:
        expira_em = emitido_em + self._validade
        reivindicacoes = {
            "iss": EMISSOR,
            "aud": AUDIENCIA,
            "sub": str(funcionario_id),
            "iat": int(emitido_em.timestamp()),
            "exp": int(expira_em.timestamp()),
            "jti": uuid.uuid4().hex,
            "sv": versao_da_senha,
        }
        token = jwt.encode(reivindicacoes, self._segredo, algorithm=ALGORITMO)
        return TokenEmitido(token=token, expira_em=expira_em)

    def ler(self, token: str) -> ReivindicacoesDoToken:
        try:
            dados = jwt.decode(
                token,
                self._segredo,
                algorithms=[ALGORITMO],
                audience=AUDIENCIA,
                issuer=EMISSOR,
                options={
                    "require": ["sub", "iat", "exp", "jti", "sv", "iss", "aud"],
                    "verify_exp": False,
                    "verify_iat": False,
                    "verify_nbf": False,
                },
            )
            versao = dados["sv"]
            if isinstance(versao, bool) or not isinstance(versao, int):
                raise ValueError("versão da senha inválida")
            return ReivindicacoesDoToken(
                funcionario_id=UUID(dados["sub"]),
                emitido_em=datetime.fromtimestamp(int(dados["iat"]), tz=timezone.utc),
                expira_em=datetime.fromtimestamp(int(dados["exp"]), tz=timezone.utc),
                versao_da_senha=versao,
            )
        except (jwt.PyJWTError, ValueError, KeyError, TypeError, OverflowError) as erro:
            raise ErroDeAutenticacao() from erro
