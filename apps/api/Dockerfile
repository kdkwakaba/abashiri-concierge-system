ARG API_BASE_IMAGE=abashiri-shared-images.azurecr.io/base/python:3.11-slim
FROM ${API_BASE_IMAGE} AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    ABASHIRI_LIVE_CATALOG_ENABLED=false \
    ABASHIRI_CATALOG_PATH=/app/data/seed/spots.json

RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl openssl \
    && curl --fail --silent --show-error --location \
        http://secure.globalsign.com/cacert/gsgccr6alphasslca2025.crt \
        --output /tmp/globalsign-gcc-r6-alphassl-ca-2025.der \
    && echo "A883559231F8388DAF35CE41C8101040AE8FD9B656434247B9475AF592CC08CA  /tmp/globalsign-gcc-r6-alphassl-ca-2025.der" | sha256sum --check \
    && openssl x509 -inform der -in /tmp/globalsign-gcc-r6-alphassl-ca-2025.der \
        -out /usr/local/share/ca-certificates/globalsign-gcc-r6-alphassl-ca-2025.crt \
    && update-ca-certificates \
    && rm -rf /var/lib/apt/lists/* /tmp/globalsign-gcc-r6-alphassl-ca-2025.der

WORKDIR /app
COPY requirements.txt ./
COPY pyproject.toml ./
COPY src ./src
COPY data ./data
RUN pip install --no-cache-dir --requirement requirements.txt \
    && pip install --no-cache-dir --no-deps . \
    && useradd --create-home appuser

USER appuser
EXPOSE 8000
CMD ["sh", "-c", "uvicorn abashiri.main:app --host 0.0.0.0 --port ${PORT}"]
