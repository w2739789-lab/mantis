FROM python:3.10-slim

# timelock wheels are linux/amd64 + cp310 only — build with:
#   docker build --platform linux/amd64 .
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MANTIS_LOG_CONSOLE=false

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts

RUN pip install --upgrade pip && pip install -e '.[live,linux]'

ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd -g "${APP_GID}" mantis \
    && useradd -u "${APP_UID}" -g mantis -d /app -s /usr/sbin/nologin mantis \
    && mkdir -p /app/artifacts /app/logs \
    && chown -R mantis:mantis /app

USER mantis

ENTRYPOINT ["python", "-m", "sn123_mantis_miner.main", "--loop", "--live", "--data-models"]
