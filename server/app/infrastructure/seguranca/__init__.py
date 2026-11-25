"""Implementações das portas de segurança da aplicação: hash de senha (Argon2) e token (JWT).

Nada de criptografia feita à mão: Argon2id pela biblioteca ``argon2-cffi`` e assinatura HMAC-SHA256
pela ``PyJWT``. A aplicação só enxerga as portas de ``app.application.autenticacao``.
"""
