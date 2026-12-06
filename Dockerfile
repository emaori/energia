FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3 AS build
WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python -m pip wheel --no-cache-dir --wheel-dir /wheels .

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
ARG VERSION=0.1.0.dev0
ARG REVISION=unknown
LABEL org.opencontainers.image.title="Energia" \
      org.opencontainers.image.description="Archivio personale di bollette luce e gas" \
      org.opencontainers.image.source="https://github.com/emaori/energia" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version=$VERSION \
      org.opencontainers.image.revision=$REVISION
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ENERGIA_DATA_DIR=/data
COPY --from=build /wheels /wheels
RUN python -m pip install --no-cache-dir --no-index --find-links=/wheels energia-bollette \
    && rm -rf /wheels \
    && groupadd --gid 10001 energia \
    && useradd --uid 10001 --gid energia --no-create-home --home-dir /data energia \
    && mkdir /data && chown energia:energia /data && chmod 700 /data
USER 10001:10001
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-m", "energia.healthcheck"]
CMD ["energia", "--host", "0.0.0.0", "--port", "8080"]
