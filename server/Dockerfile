# Back-end do Terminal Portuário (B9). Imagem enxuta, sem root e sem segredo embutido.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv/server

# O pacote é instalado a partir do código (pyproject.toml + app/): qualquer mudança em app/
# refaz esta camada. As migrações Alembic vão dentro do pacote (app/infrastructure/db/migrations).
COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install .

RUN useradd --system --uid 10001 --no-create-home terminal
USER terminal

EXPOSE 8000
# Saúde do contêiner: /health responde sem banco nem token. Só usa a biblioteca padrão.
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2)"
# O banco e a chave de assinatura vêm do ambiente (DATABASE_URL, AUTH_SECRET_KEY): nada embutido.
# Aplica as migrações e sobe a API. ``migrar`` é idempotente.
CMD ["sh", "-c", "python -m app.cli migrar && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000"]
