"""Hash de senha com Argon2id (``argon2-cffi``).

O hash gravado já leva algoritmo, parâmetros e sal; ``verificar`` e ``precisa_de_novo_hash`` leem
tudo dele. Os parâmetros padrão da biblioteca seguem a recomendação do RFC 9106 (perfil de baixa
memória). Os testes passam parâmetros mínimos só para a suíte rodar rápido: em produção, o padrão.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


class ServicoDeSenhaArgon2:
    def __init__(self, hasher: PasswordHasher | None = None) -> None:
        self._hasher = hasher or PasswordHasher()

    def gerar_hash(self, senha: str) -> str:
        return self._hasher.hash(senha)

    def verificar(self, senha_hash: str, senha: str) -> bool:
        try:
            return self._hasher.verify(senha_hash, senha)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def precisa_de_novo_hash(self, senha_hash: str) -> bool:
        try:
            return self._hasher.check_needs_rehash(senha_hash)
        except InvalidHashError:
            return True
